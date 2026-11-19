"""Read-only exposed-state diagnostics, never confirmatory performance.

Reference solves precede v2 implementation. Only the wall cap is enlarged;
the original THR graph, forecast, objective and 3000-state cap are retained.
Writes go exclusively to a new Phase 7.5 diagnostic directory.
"""
import argparse
from dataclasses import asdict, replace
import gzip
import json
import pickle
from pathlib import Path
import statistics
import time
from unittest.mock import patch

from .benchmark_generator import generate
from .benchmark_registry import Split, registry
from .logging import PROJECT_ROOT, canonical
from .phase7_profiling import THRObserver
from .phase7_runner import cell_path
from .phase7_sets import items
from .planning_budget import PlanningTimeout, planning_budget
from planners.thr.planner import HybridPlanner

ROOT = PROJECT_ROOT / "results/phase7_5-compute-20261002"
REFERENCE_CAP_S = 120.0


def events(path):
    return [json.loads(line) for line in (path / "events.jsonl").read_text().splitlines()]


def phase6_initial(entry, path):
    # Trusted reconstruction: only t=0 current truth used to issue the same public
    # forecast. No robot actions, private snapshots or future truth are replayed.
    from ._runtime.backend import FastBackend
    g = generate(entry)
    with patch.object(FastBackend, "execute_segment", side_effect=AssertionError("No reference action")):
        o = FastBackend(g.scenario, "phase6-formal-episode").observe()
    logged = events(path)
    issued = next(e for e in logged if e["event_type"] == "forecast_issued")
    if issued["sim_time"] != 0 or issued["payload"]["forecast_id"] != o.forecast.forecast_id:
        raise ValueError("Reference is not the original issued t=0 forecast")
    return o, g.graph, "macro-0"


def known_cap_inputs():
    result = []
    for entry in registry(Split.FORMAL):
        path = PROJECT_ROOT / "results/phase6-formal-20261002" / entry.family / entry.instance_id.rsplit("/", 1)[1] / "thr"
        summary = json.loads((path / "summary.json").read_text())
        if summary["termination_reason"] == "planning_wall_time_cap":
            if summary["sim_time"] != 0:
                raise ValueError("Expected Phase 6 initial cap state")
            result.append(("phase6", entry.instance_id, *phase6_initial(entry, path)))
    for suite, entry in items():
        path = cell_path(PROJECT_ROOT / "results/phase7-evaluation-20261002", suite, entry, "thr")
        summary = json.loads((path / "summary.json").read_text())
        if summary["termination_reason"] == "planning_wall_time_cap":
            with gzip.open(path / "public_profile_inputs.pkl.gz", "rb") as stream:
                inputs = pickle.load(stream)  # only our trusted local public artifact
            decisions = [e for e in events(path) if e["event_type"] == "planner_decision"]
            for call, decision in zip(inputs, decisions):
                if decision["payload"]["reason"] == "planning_wall_time_cap":
                    result.append(("phase7", entry.instance_id, *call))
    if sum(x[0] == "phase6" for x in result) != 2 or sum(x[0] == "phase7" for x in result) != 7:
        raise ValueError("Expected all 2 Phase 6 + 7 Phase 7 exposed compute caps")
    return tuple(result)


def semantic(plan, observation, segment_id):
    result = asdict(plan)
    result.pop("latency_ms")
    result.pop("planner")
    result["first_macro"] = asdict(plan.first_macro(observation, segment_id)) if plan.first_macro(observation, segment_id) else None
    return result


def exposed_inputs():
    """All original THR decisions, not an outcome-selected performance subset."""
    from ._runtime.backend import FastBackend
    from ._runtime.hazard import CurrentHazard
    from .contracts import ExecutionResult
    from .forecast import issue_forecast, observe_current
    from .phase7_mechanisms import decode
    result = []
    for entry in registry(Split.FORMAL):
        path = PROJECT_ROOT / "results/phase6-formal-20261002" / entry.family / entry.instance_id.rsplit("/", 1)[1] / "thr"
        g = generate(entry)
        initial = o = FastBackend(g.scenario, "phase6-formal-episode").observe()
        owner = CurrentHazard(g.scenario.layout, g.scenario.hazard, g.scenario.seeds.hazard)
        summary = json.loads((path / "summary.json").read_text())
        index = 0
        for event in events(path):
            payload = event["payload"]
            if event["event_type"] == "forecast_issued":
                t = event["sim_time"]
                if t == 0:
                    forecast = initial.forecast
                else:
                    owner.advance(t)  # current-at-issuance only, no trajectory/action
                    current = observe_current(owner.current_cells(), t, entry.seeds.forecast_perception,
                                              g.scenario.forecast.perception_noise)
                    forecast = issue_forecast(current, g.scenario.layout, g.scenario.hazard,
                                              g.scenario.forecast, entry.seeds.forecast_perception)
                if forecast.forecast_id != payload["forecast_id"]:
                    raise ValueError("Exposed forecast ID reconstruction mismatch")
                o = replace(o, forecast=forecast)
            elif event["event_type"] == "execution_result":
                execution = decode(ExecutionResult, payload)
                o = replace(o, robot=execution.actual_mode_trace[-1], sim_time=execution.end_time,
                            history=o.history + (execution,), mission_status=execution.mission_status,
                            delivery_time=execution.delivery_time)
            elif event["event_type"] == "planner_decision":
                if o.sim_time != event["sim_time"]:
                    raise ValueError("Recorded observation time mismatch")
                result.append(("phase6", entry.instance_id, index, o, g.graph, f"macro-{index}", payload,
                               summary["planning_latency_ms"][index]))
                index += 1
    for suite, entry in items():
        path = cell_path(PROJECT_ROOT / "results/phase7-evaluation-20261002", suite, entry, "thr")
        with gzip.open(path / "public_profile_inputs.pkl.gz", "rb") as stream:
            calls = pickle.load(stream)
        decisions = [e["payload"] for e in events(path) if e["event_type"] == "planner_decision"]
        summary = json.loads((path / "summary.json").read_text())
        if len(calls) != len(decisions):
            raise ValueError("Incomplete exposed public inputs")
        for index, ((o, graph, segment_id), expected) in enumerate(zip(calls, decisions)):
            result.append(("phase7", entry.instance_id, index, o, graph, segment_id, expected,
                           summary["planning_latency_ms"][index]))
    return tuple(result)


def reference_decision(plan, observation, graph, segment_id):
    from .benchmark_runner import DecisionStatus, PlannerDecision, PlanningDiagnostics
    from planners.thr import PlanStatus
    status = {PlanStatus.VIABLE: DecisionStatus.ACTION, PlanStatus.NOT_VIABLE: DecisionStatus.NOT_VIABLE,
              PlanStatus.UNKNOWN: DecisionStatus.UNKNOWN}[plan.status]
    macro = plan.first_macro(observation, segment_id)
    if status == DecisionStatus.ACTION and macro is None:
        status = DecisionStatus.STOP
    return PlannerDecision(status, macro, plan.reason, PlanningDiagnostics(
        expanded_states=plan.expanded_states, budget_exhausted=plan.reason == "state_limit_reached",
        estimated_delivery_time=plan.delivery_time, estimated_energy_j=plan.required_energy_j))


def evaluate():
    """Fixed-input replays; all preprocessing inside the measured v2 plan/cap."""
    from planners.thr_v2 import THRV2Planner
    reference_path = ROOT / "reference.jsonl"
    references = [json.loads(line) for line in reference_path.read_text().splitlines()]
    if len(references) != 9:
        raise ValueError("Finish every pre-implementation reference solve first")
    reference_by_id = {r["instance_id"]: r for r in references}
    calls = exposed_inputs()
    with (ROOT / "equivalence-latency.jsonl").open("x") as file:
        for source, name, index, o, graph, segment_id, expected, primary_latency in calls:
            started = time.perf_counter()
            with planning_budget(REFERENCE_CAP_S):
                original = HybridPlanner("thr").plan(o, graph)
            v1_ms = (time.perf_counter() - started) * 1000
            baseline_decision = json.loads(canonical(reference_decision(original, o, graph, segment_id)))
            original_cap = expected["reason"] == "planning_wall_time_cap"
            if not original_cap and baseline_decision != expected:
                raise ValueError(f"Reconstructed exposed v1 decision mismatch: {name}/{index}")
            p = THRV2Planner()
            started = time.perf_counter()
            try:
                with planning_budget(5.0):
                    accelerated = p.plan(o, graph)
                v2_ms = (time.perf_counter() - started) * 1000
                equal = semantic(original, o, segment_id) == semantic(accelerated, o, segment_id)
                status, reason = accelerated.status.value, accelerated.reason
                if not equal:
                    raise ValueError(f"NON-TIMEOUT SEMANTIC MISMATCH: {name}/{index}")
                if original_cap:
                    ref = reference_by_id[name]["reference_semantic"]
                    if ref is not None and ref != json.loads(canonical(semantic(accelerated, o, segment_id))):
                        raise ValueError("Pre-implementation reference witness/certificate mismatch")
            except PlanningTimeout:
                v2_ms = (time.perf_counter() - started) * 1000
                status, reason, equal = "UNKNOWN", "planning_wall_time_cap", None
            record = dict(source=source, instance_id=name, call_index=index, sim_time=o.sim_time,
                          forecast_id=o.forecast.forecast_id, original_primary_latency_ms=primary_latency,
                          original_primary_cap=original_cap, v1_full_solve_ms=v1_ms,
                          v2_full_solve_ms=v2_ms, v2_status=status, v2_reason=reason, equivalent=equal,
                          unique_states=original.expanded_states, v2_work=asdict(p.evaluator.work) if p.evaluator else {},
                          retained_cache_bytes=p.evaluator.retained_cache_bytes() if p.evaluator else 0,
                          action_executions=0, evidence="exposed_regression_latency_only")
            file.write(canonical(record) + "\n")
            file.flush()
            if index == 0 or original_cap:
                print(canonical({k: v for k, v in record.items() if k != "v2_work"}), flush=True)
    print(canonical(dict(comparable_calls=len(calls), evaluation="complete", fresh_confirmatory_runs=0)), flush=True)


def summarize():
    from collections import Counter, defaultdict
    references = [json.loads(line) for line in (ROOT / "reference.jsonl").read_text().splitlines()]
    rows = [json.loads(line) for line in (ROOT / "equivalence-latency.jsonl").read_text().splitlines()]
    def distribution(values):
        values = sorted(values)
        def percentile(p):
            position = (len(values) - 1) * p
            low = int(position)
            return values[low] + (values[min(low + 1, len(values) - 1)] - values[low]) * (position - low)
        return dict(n=len(values), p50=statistics.median(values), p90=percentile(.9), max=max(values), mean=statistics.mean(values))
    print(canonical(dict(reference_status=dict(Counter(r["status"] for r in references)),
                         equivalent_calls=sum(r["equivalent"] is True for r in rows), total_calls=len(rows),
                         noncap_equivalent_calls=sum(r["equivalent"] is True and not r["original_primary_cap"] for r in rows),
                         v2_compute_unknown=sum(r["v2_status"] == "UNKNOWN" for r in rows),
                         v2_cap=sum(r["v2_reason"] == "planning_wall_time_cap" for r in rows),
                         cache_bytes=distribution([r["retained_cache_bytes"] for r in rows]),
                         unique_states=distribution([r["unique_states"] for r in rows]),
                         v2_work={key: sum(r["v2_work"].get(key, 0) for r in rows) for key in rows[0]["v2_work"]})))
    for source in ("phase6", "phase7", "known_caps", "noncap"):
        selected = [r for r in rows if (r["original_primary_cap"] if source == "known_caps" else
                                       not r["original_primary_cap"] if source == "noncap" else r["source"] == source)]
        totals = defaultdict(lambda: [0.0, 0.0, 0.0])
        for row in selected:
            data = totals[row["instance_id"]]
            for i, key in enumerate(("original_primary_latency_ms", "v1_full_solve_ms", "v2_full_solve_ms")):
                data[i] += row[key]
        print(canonical(dict(set=source,
             original_primary_decide_ms=distribution([r["original_primary_latency_ms"] for r in selected]),
             v1_diagnostic_plan_ms=distribution([r["v1_full_solve_ms"] for r in selected]),
             v2_diagnostic_plan_ms=distribution([r["v2_full_solve_ms"] for r in selected]),
             recorded_callset_episode_total_ms={key: distribution([v[i] for v in totals.values()]) for i, key in
                 enumerate(("original_primary", "v1_diagnostic", "v2_diagnostic"))})))
    for ref in references:
        row = next(r for r in rows if r["instance_id"] == ref["instance_id"] and r["original_primary_cap"])
        print(canonical(dict(known_cap=ref["instance_id"], reference=ref["status"],
              states=row["unique_states"], v1_bare_ms=row["v1_full_solve_ms"], v2_ms=row["v2_full_solve_ms"],
              v1_point_calls=ref["counts"]["occupancy_point_calls"],
              v1_forecast_queries=ref["counts"]["forecast_query_calls"],
              v1_feasibility_calls=ref["counts"]["occupancy_feasibility_calls"], v2_work=row["v2_work"],
              cache_bytes=row["retained_cache_bytes"])))


def memory():
    """Separate allocation profiling; its observer timings are NOT gate latency."""
    import tracemalloc
    from planners.thr_v2 import THRV2Planner
    cases = known_cap_inputs()
    with (ROOT / "allocation-profiles.jsonl").open("x") as file:
        # Fixed exposed cases: first cap and last scale cap. No action execution.
        for source, name, o, graph, segment_id in (cases[0], cases[-1]):
            for version, factory in (("thr", HybridPlanner), ("thr_v2", THRV2Planner)):
                tracemalloc.start()
                p = factory()
                try:
                    with planning_budget(REFERENCE_CAP_S):
                        plan = p.plan(o, graph)
                    current, peak = tracemalloc.get_traced_memory()
                    data = dict(instance_id=name, version=version, status=plan.status.value,
                                traced_current_bytes=current, traced_peak_bytes=peak,
                                observer="tracemalloc; timings excluded from latency gate", action_executions=0)
                    file.write(canonical(data) + "\n")
                    file.flush()
                    print(canonical(data), flush=True)
                finally:
                    tracemalloc.stop()


def decide_latency():
    """Actual common-adapter decide/cap accounting, no action execution.

    Every 150 Phase 7 saved call plus the two Phase 6 initial cap states. All
    exposed inputs are retained; no new world execution or outcome selection.
    """
    from planners.thr_v2 import make_thr_v2
    calls = []
    for source, name, o, graph, segment_id in known_cap_inputs():
        if source == "phase6":
            calls.append((source, name, 0, o, graph, segment_id, None))
    for suite, entry in items():
        path = cell_path(PROJECT_ROOT / "results/phase7-evaluation-20261002", suite, entry, "thr")
        with gzip.open(path / "public_profile_inputs.pkl.gz", "rb") as stream:
            inputs = pickle.load(stream)
        decisions = [e["payload"] for e in events(path) if e["event_type"] == "planner_decision"]
        calls.extend(("phase7", entry.instance_id, i, *values, expected)
                     for i, (values, expected) in enumerate(zip(inputs, decisions)))
    references = {r["instance_id"]: r for r in (
        json.loads(line) for line in (ROOT / "reference.jsonl").read_text().splitlines())}
    with (ROOT / "decide-latency.jsonl").open("x") as file:
        for source, name, index, o, graph, segment_id, expected in calls:
            adapter = make_thr_v2()
            started = time.perf_counter()
            with planning_budget(5):
                decision = adapter.decide(o, graph, segment_id)
            elapsed = (time.perf_counter() - started) * 1000
            actual = json.loads(canonical(decision))
            if expected is not None and expected["reason"] != "planning_wall_time_cap":
                if actual != expected:
                    raise ValueError("Actual adapter non-timeout decision mismatch")
            else:
                ref = references[name]["reference_semantic"]
                if actual["macro"] != ref["first_macro"] or decision.reason != ref["reason"]:
                    raise ValueError("Actual adapter does not preserve certified reference")
            record = dict(source=source, instance_id=name, call_index=index, decide_ms=elapsed,
                          status=decision.status.value, reason=decision.reason,
                          work=asdict(adapter._planner.evaluator.work), action_executions=0,
                          evidence="actual_decide_exposed_diagnostic_only")
            file.write(canonical(record) + "\n")
    from collections import defaultdict
    rows = [json.loads(line) for line in (ROOT / "decide-latency.jsonl").read_text().splitlines()]
    times = sorted(r["decide_ms"] for r in rows)
    totals = defaultdict(float)
    for row in rows:
        if row["source"] == "phase7":
            totals[row["instance_id"]] += row["decide_ms"]
    position = (len(times) - 1) * .9
    low = int(position)
    print(canonical(dict(decide_calls=len(rows), p50_ms=statistics.median(times),
          p90_ms=times[low] + (times[min(low + 1, len(times) - 1)] - times[low]) * (position - low),
          max_ms=max(times), unknown=sum(r["status"] == "UNKNOWN" for r in rows),
          recorded_phase7_episode_totals_n=len(totals),
          recorded_phase7_episode_total_mean_ms=statistics.mean(totals.values()),
          recorded_phase7_episode_total_max_ms=max(totals.values()), fresh_runs=0)), flush=True)


def reference():
    if (ROOT / "reference.jsonl").exists():
        raise ValueError("Reference already exists; do not replace diagnostics")
    cases = known_cap_inputs()
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / "reference.jsonl").open("x") as file:
        for source, name, observation, graph, segment_id in cases:
            observer = THRObserver()
            started = time.perf_counter()
            try:
                with observer, planning_budget(REFERENCE_CAP_S):
                    plan = HybridPlanner("thr", state_limit=3000).plan(observation, graph)
                record = dict(status=plan.status.value, reason=plan.reason,
                              reference_semantic=semantic(plan, observation, segment_id),
                              witness_sequence=[(s.edge.kind, s.edge.name, s.edge.from_mode, s.edge.to_mode) for s in plan.steps])
            except PlanningTimeout:
                record = dict(status="DIAGNOSTIC_TIMEOUT", reason="diagnostic_wall_cap", reference_semantic=None,
                              witness_sequence=[])
            record.update(source=source, instance_id=name, sim_time=observation.sim_time,
                          forecast_id=observation.forecast.forecast_id, wall_cap_s=REFERENCE_CAP_S,
                          solve_wall_ms=(time.perf_counter() - started) * 1000,
                          observer_affected=True, counts=dict(observer.counts),
                          inclusive_work_ms=dict(observer.times_ms), action_executions=0,
                          evidence="exposed_diagnostic_only")
            file.write(canonical(record) + "\n")
            file.flush()
            print(canonical({k: v for k, v in record.items() if k not in ("reference_semantic", "inclusive_work_ms")}), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("reference", "evaluate", "summarize", "memory", "decide-latency"))
    args = parser.parse_args(argv)
    if args.mode == "reference":
        reference()
    elif args.mode == "evaluate":
        evaluate()
    elif args.mode == "summarize":
        summarize()
    elif args.mode == "memory":
        memory()
    else:
        decide_latency()


if __name__ == "__main__":
    main()
