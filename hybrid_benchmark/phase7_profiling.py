"""Diagnostic-only transparent THR observers; original source/logic untouched."""
import argparse
from collections import Counter
import gzip
import inspect
import json
import pickle
import sys
import time
from unittest.mock import patch

from .benchmark_runner import DecisionStatus, PlannerDecision, PlanningDiagnostics
from .logging import canonical, output_path
from .phase6_runner import _save
from .phase7_runner import cell_path
from .phase7_sets import DRY_ROOT, ROOT, validate_setup
from .planning_budget import PlanningTimeout, planning_budget
from planners.baselines import make_planner
from planners.thr.model import ExecutionEstimate, ForecastOccupancy
from planners.thr.planner import HybridPlanner


class CacheCounts(dict):
    def __init__(self, values, counts):
        super().__init__(values)
        self.counts = counts

    def __contains__(self, key):
        found = super().__contains__(key)
        self.counts["forecast_cache_hits" if found else "forecast_cache_misses"] += 1
        return found


class THRObserver:
    def __init__(self, *, record_order=False):
        self.counts = Counter()
        self.times_ms = Counter()
        self.keys = set()
        self.order = [] if record_order else None
        self.depth = 0
        self.phase = "plan_setup_or_result"
        self.timeout_phase = None
        # Observe existing lines; never transform/recompile/reorder search code.
        source, start = inspect.getsourcelines(HybridPlanner._backward)
        self.lines = {}
        markers = {"memo[key] = _Solution()": "lower_time_prunes",
                   "arrival_tick = tick +": "branches",
                   "uncertain = True": "forecast_uncovered_prunes"}
        for index, line in enumerate(source):
            for text, counter in markers.items():
                if text in line:
                    self.lines[start + index] = counter
            if line.strip() == "continue":
                previous = source[index - 1].strip()
                if previous == "if arrival > deadline + EPS:":
                    self.lines[start + index] = "edge_deadline_prunes"
                elif previous == "if not feasible:":
                    self.lines[start + index] = "hazard_or_geometry_prunes"
                elif previous == "if not math.isfinite(tail.energy):":
                    self.lines[start + index] = "infeasible_tail_prunes"

    def trace(self, frame, event, arg):
        if frame.f_code.co_name != "solve" or frame.f_code.co_filename != HybridPlanner._backward.__code__.co_filename:
            return None
        values = frame.f_locals
        if event == "call":
            key = (values["vertex"], values["mode"], values["tick"])
            self.counts["solve_calls"] += 1
            self.counts["memo_hits" if key in values["memo"] else "memo_misses"] += 1
            self.keys.add(key)
            self.depth += 1
            self.counts["max_recursion_depth"] = max(self.counts["max_recursion_depth"], self.depth)
        elif event == "line" and frame.f_lineno in self.lines:
            self.counts[self.lines[frame.f_lineno]] += 1
        elif event == "return":
            self.counts["completed_memo_labels"] = max(self.counts["completed_memo_labels"], len(values["memo"]))
            self.depth -= 1
        return self.trace

    def wrapper(self, original, label, *, edges=False, feasible=False):
        def wrapped(obj, *args, **kwargs):
            self.counts[label + "_calls"] += 1
            previous, self.phase = self.phase, label
            before = len(obj._edges) if edges else 0
            if feasible and self.order is not None:
                edge, departure = args
                self.order.append((edge.name, edge.kind, edge.from_mode, edge.to_mode, departure))
            started = time.perf_counter()
            try:
                result = original(obj, *args, **kwargs)
                if edges:
                    self.counts["generated_cached_edges"] += len(obj._edges) - before
                    self.counts["returned_edges"] += len(result)
                if feasible:
                    self.counts["feasibility_true" if result is True else "feasibility_false" if result is False else "feasibility_uncovered"] += 1
                return result
            except PlanningTimeout:
                if self.timeout_phase is None:
                    self.timeout_phase = label
                raise
            finally:
                self.times_ms[label] += (time.perf_counter() - started) * 1000
                self.phase = previous
        return wrapped

    def __enter__(self):
        from .contracts import ForecastSnapshot
        self.old_trace = sys.gettrace()
        self.patches = []
        original_init = ForecastOccupancy.__init__
        def initialize(obj, *args, **kwargs):
            original_init(obj, *args, **kwargs)
            obj._cache = CacheCounts(obj._cache, self.counts)
        replacements = [(ForecastOccupancy, "__init__", initialize),
                        (ExecutionEstimate, "edges", self.wrapper(ExecutionEstimate.edges, "edge_generation", edges=True)),
                        (ForecastOccupancy, "feasible", self.wrapper(ForecastOccupancy.feasible, "occupancy_feasibility", feasible=True)),
                        (ForecastOccupancy, "_point", self.wrapper(ForecastOccupancy._point, "occupancy_point")),
                        (ForecastSnapshot, "query", self.wrapper(ForecastSnapshot.query, "forecast_query"))]
        for owner, name, replacement in replacements:
            manager = patch.object(owner, name, replacement)
            manager.start()
            self.patches.append(manager)
        sys.settrace(self.trace)
        return self

    def __exit__(self, exc_type, exc, traceback):
        if isinstance(exc, PlanningTimeout) and self.timeout_phase is None:
            self.timeout_phase = "backward_search_or_setup"
        sys.settrace(self.old_trace)
        for manager in reversed(self.patches):
            manager.stop()
        self.counts["unique_vertex_mode_arrival_states"] = len(self.keys)


def profile_decide(observation, graph, segment_id, *, record_order=False):
    observer = THRObserver(record_order=record_order)
    started = time.perf_counter()
    try:
        with observer, planning_budget():
            decision = make_planner("thr").decide(observation, graph, segment_id)
    except PlanningTimeout:
        decision = PlannerDecision(DecisionStatus.UNKNOWN, None, "planning_wall_time_cap",
                                   PlanningDiagnostics(expanded_states=None, budget_exhausted=True))
    profile = dict(counts=dict(observer.counts), inclusive_times_ms=dict(observer.times_ms),
                   timeout_phase=observer.timeout_phase,
                   root_energy_rejection=decision.reason == "energy_insufficient",
                   graph_vertices=len(graph.vertices), graph_arcs=len(graph.arcs),
                   wall_latency_ms=(time.perf_counter() - started) * 1000,
                   observer_affected=True, partial=observer.timeout_phase is not None)
    return decision, profile, observer.order


def profile_cell(path):
    # Only load our trusted local public-input artifacts, never external pickle.
    with gzip.open(path / "public_profile_inputs.pkl.gz", "rb") as stream:
        calls = pickle.load(stream)
    events = [json.loads(line) for line in (path / "events.jsonl").read_text().splitlines()]
    original = [e["payload"] for e in events if e["event_type"] == "planner_decision"]
    if len(calls) != len(original):
        raise ValueError("Missing profiling input/call")
    result = []
    for index, ((observation, graph, segment_id), expected) in enumerate(zip(calls, original)):
        decision, profile, _ = profile_decide(observation, graph, segment_id)
        actual = json.loads(canonical(decision))
        wall_sensitive = expected["reason"] == "planning_wall_time_cap" or actual["reason"] == "planning_wall_time_cap"
        equal = expected == actual
        profile.update(call_index=index, sim_time=observation.sim_time, forecast_id=observation.forecast.forecast_id,
                       primary_reason=expected["reason"], profile_reason=actual["reason"],
                       decision_equal=equal, wall_boundary_sensitive=wall_sensitive)
        result.append(profile)
        if not equal and not wall_sensitive:
            _save(path / "profile-invalid.json", dict(status="invalid_semantic_mismatch", partial_profiles=result))
            raise ValueError("Non-wall-interrupted THR decision mismatch: STOP profiling")
    _save(path / "thr_profiles.json", result)
    return len(result)


def main(argv=None):
    from .benchmark_registry import registry
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("dry-check", "evaluate"))
    args = parser.parse_args(argv)
    dry = args.mode == "dry-check"
    root = output_path(DRY_ROOT if dry else ROOT)
    selected = tuple(("development", e) for e in registry() if e.family == "control" and e.instance_id.endswith("/0002")) if dry else validate_setup()
    if json.loads((root / "status.json").read_text())["status"] != "complete":
        raise ValueError("Primary batch incomplete: STOP")
    total = 0
    try:
        for suite, entry in selected:
            count = profile_cell(cell_path(root, suite, entry, "thr"))
            total += count
            print(canonical(dict(suite=suite, instance_id=entry.instance_id, diagnostic_calls=count, total=total)), flush=True)
        _save(root / "profiling-status.json", dict(status="complete", diagnostic_decide_replays=total, primary_performance_runs_added=0))
    except BaseException as exc:
        _save(root / "profiling-status.json", dict(status="invalid_incomplete", diagnostic_decide_replays=total,
              error=f"{type(exc).__name__}: {exc}", instruction="STOP related diagnosis; preserve primary results"))
        raise


if __name__ == "__main__":
    main()
