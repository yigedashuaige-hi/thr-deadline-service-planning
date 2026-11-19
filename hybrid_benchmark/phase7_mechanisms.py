"""Post-hoc read-only Phase 6 explanation; no planner or action re-execution."""
import argparse
from dataclasses import fields, is_dataclass, replace
from enum import Enum
import heapq
import itertools
import json
import math
import time
import types
from typing import get_args, get_origin, get_type_hints, Union

from .benchmark_generator import generate
from .benchmark_registry import Split, registry
from .contracts import ExecutionResult, HazardEstimate, Mode
from .forecast import issue_forecast, observe_current
from .geometry import static_feasible, transition_site_feasible
from .logging import output_path
from .phase6_runner import FORMAL_ROOT, _save
from .phase7_sets import ROOT
from .planning_budget import PlanningTimeout, planning_budget
from planners.thr.model import EPS, ExecutionEstimate, ForecastOccupancy, nanoseconds


def decode(cls, value):
    if value is None:
        return None
    origin, args = get_origin(cls), get_args(cls)
    if origin in (Union, types.UnionType):
        return decode(next(t for t in args if t is not type(None)), value)
    if origin is tuple:
        return tuple(decode(args[0], v) for v in value)
    if isinstance(cls, type) and issubclass(cls, Enum):
        return cls(value)
    if is_dataclass(cls):
        hints = get_type_hints(cls)
        return cls(**{f.name: decode(hints[f.name], value[f.name]) for f in fields(cls)})
    return value


def reconstruct_not_viable(entry, events):
    from ._runtime.backend import FastBackend
    from ._runtime.hazard import CurrentHazard
    g = generate(entry)
    o = FastBackend(g.scenario, "phase6-formal-episode").observe()
    history = []
    issue_time, issue_id = 0.0, o.forecast.forecast_id
    for event in events:
        payload = event["payload"]
        if event["event_type"] == "forecast_issued":
            issue_time, issue_id = event["sim_time"], payload["forecast_id"]
        elif event["event_type"] == "execution_result":
            result = decode(ExecutionResult, payload)
            history.append(result)
            o = replace(o, robot=result.actual_mode_trace[-1], sim_time=result.end_time,
                        history=tuple(history), mission_status=result.mission_status,
                        delivery_time=result.delivery_time)
        elif event["event_type"] == "planner_decision" and payload["status"] == "NOT_VIABLE":
            scenario = g.scenario
            owner = CurrentHazard(scenario.layout, scenario.hazard, scenario.seeds.hazard)
            owner.advance(issue_time)  # only current-at-issuance values for offline explanation
            current = observe_current(owner.current_cells(), issue_time, scenario.seeds.forecast_perception,
                                      scenario.forecast.perception_noise)
            forecast = issue_forecast(current, scenario.layout, scenario.hazard, scenario.forecast,
                                      scenario.seeds.forecast_perception)
            if forecast.forecast_id != issue_id:
                raise ValueError("Post-hoc forecast reconstruction does not match original issued ID")
            return replace(o, sim_time=event["sim_time"], forecast=forecast), g.graph
    return None


def boolean_feasibility(observation, graph, relaxation="none"):
    """Independent boolean reachability in the public finite time/resource graph.

    Does not call HybridPlanner; no witness or executable policy is returned.
    Same-state min-energy dominance only, no earliest-time hazard dominance.
    """
    model = ExecutionEstimate(observation, graph)
    evaluator = ForecastOccupancy(observation)
    clear_frame = tuple(HazardEstimate(0, 0, 0, 0) for _ in observation.forecast.frames[0])
    clear = replace(observation.forecast, frames=(clear_frame,) * len(observation.forecast.frames))
    static_evaluator = ForecastOccupancy(replace(observation, forecast=clear))
    graph, root = graph.anchor(observation.robot.pose)
    if root is None:
        return dict(status="DIAGNOSTIC_UNKNOWN", reason="no_anchor")
    model = ExecutionEstimate(observation, graph)
    deadline = observation.forecast.valid_times[-1] if relaxation == "deadline" else observation.mission.deadline_s
    budget = observation.robot.energy_remaining_j - model.cap.energy_reserve_j
    first = (root, observation.robot.mode, nanoseconds(observation.sim_time))
    serial = itertools.count()
    queue = [(first[2], 0.0, next(serial), first)]
    best = {first: 0.0}
    expanded = 0
    uncertain = False
    checks = {}

    def feasible(edge, departure):
        relax = (relaxation == "all_hazards" or
                 (edge.site_check and relaxation in ("transition_windows", "transition_and_air")) or
                 (edge.kind == "MOVE" and edge.to_mode == Mode.AIR and relaxation in ("airspace_windows", "transition_and_air")))
        if not relax:
            key = (edge.name, edge.from_mode, nanoseconds(departure))
            if key not in checks:
                checks[key] = evaluator.feasible(edge, departure)
            return checks[key]
        # Offline bound: retain all static occupancy/site geometry, ignore only stated hazards.
        if departure + edge.duration_s > observation.forecast.valid_times[-1] + EPS:
            return None
        return static_evaluator.feasible(edge, departure)

    try:
        with planning_budget(10):
            while queue:
                tick, energy, _, key = heapq.heappop(queue)
                if energy > best[key] + EPS:
                    continue
                expanded += 1
                if expanded > 20000:
                    return dict(status="DIAGNOSTIC_UNKNOWN", reason="analyzer_state_cap", expanded=expanded)
                vertex, mode, _ = key
                departure = tick / 1e9
                distance = max(0, graph.point(vertex).distance(observation.mission.delivery_target) - observation.mission.delivery_radius_m)
                hold_done = observation.delivery_hold_s if key == first else 0.0
                lower = distance / max(model.cap.ground_speed_mps, model.cap.air_speed_mps) + max(0, observation.mission.delivery_hold_s - hold_done)
                if departure + lower > deadline + EPS:
                    continue
                for edge in model.edges(vertex, mode, hold_done):
                    arrival = tick + nanoseconds(edge.duration_s)
                    spent = energy + edge.energy_j
                    if arrival / 1e9 > deadline + EPS or spent > budget + EPS:
                        continue
                    allowed = feasible(edge, departure)
                    if allowed is None:
                        uncertain = True
                        continue
                    if not allowed:
                        continue
                    if edge.kind == "SERVICE":
                        return dict(status="REACHABLE", expanded=expanded)
                    next_key = (edge.target, edge.to_mode, arrival)
                    if spent >= best.get(next_key, math.inf) - EPS:
                        continue
                    best[next_key] = spent
                    heapq.heappush(queue, (arrival, spent, next(serial), next_key))
    except PlanningTimeout:
        return dict(status="DIAGNOSTIC_UNKNOWN", reason="analyzer_wall_cap", expanded=expanded)
    return dict(status="DIAGNOSTIC_UNKNOWN" if uncertain else "CERTIFIED_INFEASIBLE_IN_MODEL", expanded=expanded)


def analyze_phase6():
    source = output_path(FORMAL_ROOT)
    cases = []
    for entry in registry(Split.FORMAL):
        if entry.family != "transition_constrained":
            continue
        base = source / entry.family / entry.instance_id.rsplit("/", 1)[1]
        summaries = {m: json.loads((base / m / "summary.json").read_text()) for m in
                     ("static", "forward", "hybrid_astar", "bm_mcts", "thr", "thr_ground")}
        events = [json.loads(line) for line in (base / "thr/events.jsonl").read_text().splitlines()]
        summary = summaries["thr"]
        item = dict(instance_id=entry.instance_id, classification="post_hoc_exploratory_read_only",
                    methods={m: dict(termination=s["termination"], reason=s["termination_reason"]) for m, s in summaries.items()},
                    thr_hidden_compute_failure=any(w is None or w["budget_exhausted"] or w["expanded_states"] is None
                                                  for w in summary["planning_work"]))
        reconstructed = reconstruct_not_viable(entry, events)
        if reconstructed:
            o, graph = reconstructed
            item.update(observation_time=o.sim_time, issued_forecast_id=o.forecast.forecast_id,
                        issued_forecast_time=o.forecast.issue_time,
                        feasibility={relax: boolean_feasibility(o, graph, relax) for relax in
                                     ("none", "deadline", "transition_windows", "airspace_windows", "transition_and_air", "all_hazards")})
        cases.append(item)
        print(entry.instance_id, flush=True)
    result = dict(label="post_hoc_exploratory", source="original Phase 6 logs; no planner/action replay",
                  thr_failures=sum(c["methods"]["thr"]["termination"] != "DELIVERY_SUCCESS" for c in cases),
                  hidden_compute_failures=sum(c["thr_hidden_compute_failure"] for c in cases), cases=cases)
    _save(output_path(ROOT) / "phase6-transition-posthoc.json", result)
    return result


if __name__ == "__main__":
    analyze_phase6()
