"""Small Phase 3 development diagnostic, never a dataset or planner input."""
import argparse
from collections import Counter
from dataclasses import asdict
import math
import os
import statistics
from ._runtime.backend import FastBackend
from ._runtime.paired import paired_rollout
from .contracts import MacroSegment, Mode, Point, Status
from .geometry import motion_duration
from .logging import canonical, output_path
from .scenario import development_scenario
from .thr_scenarios import mechanism_scenario
from planners.thr.graph import RouteArc, RouteGraph, RouteVertex
from planners.thr.model import ExecutionEstimate, ForecastOccupancy


def development_boundaries():
    """Fixed probes chosen by geometry/process regime, before replicate outcomes.

    No changed hazards, deadlines, noise amplitudes, failure probabilities or
    seed search. Prefixes are real macros; every family has one frozen history.
    """
    specs = (
        ("short", "short_ground", Mode.GROUND, Point(2, 5), Point(3.5, 5)),
        ("closing", "closing_corridor", Mode.GROUND, Point(2, 5), Point(18, 5)),
        ("fire", "fire_airspace", Mode.GROUND, Point(6, 5), Point(12, 5)),
        ("landing_approach", "landing_closes", Mode.GROUND, Point(6, 5), Point(16, 5)),
        ("air_staging", "landing_closes", Mode.AIR, Point(16, 5), Point(18, 5)),
        ("landing_rejection", "landing_closes", Mode.AIR, Point(18, 5), Point(18, 5)),
        ("deterministic_control", "static_multi_route", Mode.GROUND, Point(6, 5), Point(12, 5)),
    )
    for name, scene, mode, staging, endpoint in specs:
        scenario = (mechanism_scenario(scene) if name == "deterministic_control"
                    else development_scenario(scene))
        backend = FastBackend(scenario, "phase3-" + name)
        z = scenario.robot.cruise_altitude_m if mode == Mode.AIR else 0.0
        prefix = MacroSegment("prefix", mode,
                              (Point(2, 5, z), Point(staging.x, staging.y, z)),
                              scenario.mission.deadline_s, 0,
                              hold_duration_s=0.5 if staging == Point(2, 5) else 0)
        result = backend.execute_segment(prefix)
        if result.terminal_status != Status.COMPLETED or backend.observe().mission_status != "ACTIVE":
            raise RuntimeError("Fixed prefix failed: " + name + ": " + str(result.failure_reason))
        observation = backend.observe()
        actions = tuple(MacroSegment("probe-" + m.value, m,
                        (Point(staging.x, staging.y, scenario.robot.cruise_altitude_m if m == Mode.AIR else 0),
                         Point(endpoint.x, endpoint.y, scenario.robot.cruise_altitude_m if m == Mode.AIR else 0)),
                        scenario.mission.deadline_s - observation.sim_time,
                        observation.forecast.issue_time) for m in (Mode.GROUND, Mode.AIR))
        yield name, backend, backend.snapshot(), actions


def public_assessment(observation, action):
    """Forecast-only THR edge checks and an optimistic downstream time reserve.

    The reserve is a necessary time budget, not a mission-outcome label or a
    claim that the straight downstream route is safe/viable.
    """
    cap, mission = observation.backend_capabilities, observation.mission
    start, end = action.route[0], action.route[-1]
    graph = RouteGraph((RouteVertex("a", Point(start.x, start.y)),
                        RouteVertex("b", Point(end.x, end.y))),
                       (RouteArc("probe", "a", "b"),) if start.distance(end) > 1e-8 else (), "b")
    model, check = ExecutionEstimate(observation, graph), ForecastOccupancy(observation)
    now = observation.sim_time
    feasible = True
    if observation.robot.mode != action.desired_mode:
        transition = next(e for e in model.edges("a", observation.robot.mode) if e.site_check)
        feasible = check.feasible(transition, now) is True
        now += transition.duration_s
    if start.distance(end) > 1e-8:
        move = next(e for e in model.edges("a", action.desired_mode) if e.kind == "MOVE")
        feasible = feasible and check.feasible(move, now) is True
        now += move.duration_s
    distance = Point(end.x, end.y).distance(mission.delivery_target)
    if action.desired_mode == Mode.GROUND:
        # Automatic service belongs to the probed macro when it ends at target.
        if distance <= mission.delivery_radius_m:
            service = model.edges("b", Mode.GROUND)[0]
            feasible = feasible and check.feasible(service, now) is True
            now += mission.delivery_hold_s
            remaining = 0.0
        else:
            remaining = motion_duration(distance, cap.ground_speed_mps, cap.ground_accel_mps2) + mission.delivery_hold_s
    else:
        remaining = (motion_duration(distance, cap.air_speed_mps, cap.air_accel_mps2)
                     + motion_duration(cap.cruise_altitude_m, cap.vertical_speed_mps, cap.vertical_accel_mps2)
                     + mission.delivery_hold_s)
    return dict(forecast_occupancy_feasible=feasible,
                conservative_duration_s=now - observation.sim_time,
                available_segment_slack_s=mission.deadline_s - observation.sim_time - remaining,
                downstream_reserve_s=remaining)


def outcome_labels(result):
    """Next macro only. No eventual mission success target or scalar cost."""
    return dict(duration_s=result.end_time - result.start_time,
                energy_j=result.energy_used_j, progress_m=result.progress_m,
                hazard_exposure=result.hazard_exposure,
                immobilized=result.terminal_status == Status.IMMOBILIZED,
                blocked=result.terminal_status == Status.BLOCKED,
                transition_failure=any(t.outcome != "COMPLETED" and t.accepted_by_backend for t in result.transition_events),
                transition_rejection=any(not t.accepted_by_backend for t in result.transition_events),
                actuator_rejection=any(t.reason == "transition_actuator_rejected" for t in result.transition_events),
                status=result.terminal_status.value, reason=result.failure_reason,
                approved_mode=result.approved_mode, final_mode=result.actual_mode_trace[-1].mode,
                duration_censored=result.failure_reason in ("deadline", "segment_timeout", "energy_reserve_exhausted"))


def spread(values):
    """Population variance; empirical inverse-CDF (nearest rank) quantiles."""
    ordered = sorted(values)
    def quantile(p):
        return ordered[max(0, math.ceil(p * len(ordered)) - 1)]
    mean = statistics.mean(values)
    return dict(mean=mean, variance=statistics.pvariance(values), minimum=ordered[0],
                median=quantile(0.5), q90=quantile(0.9), q95=quantile(0.95), maximum=ordered[-1],
                q95_minus_mean=quantile(0.95) - mean)


def summarize(rows, assessment):
    completed = [r for r in rows if r["status"] == Status.COMPLETED.value]
    summary = dict(n=len(rows), assessment=assessment,
                   statuses=dict(Counter(r["status"] for r in rows)),
                   reasons=dict(Counter(r["reason"] or "none" for r in rows)),
                   final_modes=dict(Counter(r["final_mode"] for r in rows)))
    for field in ("duration_s", "energy_j", "progress_m", "hazard_exposure"):
        summary[field] = spread([r[field] for r in rows])
    for field in ("immobilized", "blocked", "transition_failure", "transition_rejection", "actuator_rejection", "duration_censored"):
        summary["p_" + field] = statistics.mean(r[field] for r in rows)
    budget = assessment["available_segment_slack_s"]
    summary["p_duration_exceeds_available_slack"] = statistics.mean(r["duration_s"] > budget + 1e-7 for r in rows)
    summary["p_incomplete_segment"] = 1 - len(completed) / len(rows)
    # Failed macros may stop early: all-outcome duration/energy alone hides risk.
    summary["completed_duration_s"] = spread([r["duration_s"] for r in completed]) if completed else None
    summary["completed_energy_j"] = spread([r["energy_j"] for r in completed]) if completed else None
    failed = [r["hazard_exposure"] for r in rows if r["status"] != Status.COMPLETED.value]
    summary["failed_hazard_exposure"] = spread(failed) if failed else None
    return summary


def run_development(output, replicates=64):
    if type(replicates) is not int or not 2 <= replicates <= 64:
        raise ValueError("This small development diagnostic permits 2..64 replicates")
    path = output_path(output)
    path.mkdir(mode=0o700, parents=True, exist_ok=False)
    summary = dict(purpose="phase3_development_only", replicate_count=replicates,
                   sampling="fixed shared history; future hazard and action keys r=0..n-1",
                   quantile="empirical inverse CDF / nearest rank", states={})
    fd = os.open(path / "outcomes.jsonl", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        for name, backend, snapshot, actions in development_boundaries():
            observation = backend.observe()
            assessments = {a.desired_mode: public_assessment(observation, a) for a in actions}
            # Public input record only; no private checkpoint, cells or future keys.
            stream.write(canonical(dict(kind="input", state=name, observation=asdict(observation),
                                        actions=[asdict(a) for a in actions])) + "\n")
            rows = {Mode.GROUND: [], Mode.AIR: []}
            for r in range(replicates):
                pair = paired_rollout(backend, snapshot, actions,
                                      action_replicate=r, hazard_replicate=r)
                for action, result in pair.branches:
                    labels = outcome_labels(result)
                    rows[action.desired_mode].append(labels)
                    # Keys are evaluator metadata, never added to observable input.
                    stream.write(canonical(dict(kind="outcome", state=name, replicate=r,
                        action=action.desired_mode, labels=labels, result=asdict(result))) + "\n")
            summary["states"][name] = {mode.value: summarize(rows[mode], assessments[mode])
                                        for mode in (Mode.GROUND, Mode.AIR)}
    fd = os.open(path / "summary.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(canonical(summary) + "\n")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--replicates", type=int, default=64)
    args = parser.parse_args(argv)
    summary = run_development(args.output, args.replicates)
    for name, modes in summary["states"].items():
        for mode, row in modes.items():
            print(name, mode, canonical({k: row[k] for k in (
                "statuses", "reasons", "duration_s", "energy_j", "hazard_exposure",
                "assessment", "p_duration_exceeds_available_slack")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
