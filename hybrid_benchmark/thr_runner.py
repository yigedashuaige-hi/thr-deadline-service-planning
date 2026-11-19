"""Phase 2 receding-horizon development runner; submit only the first macro."""
import argparse
from dataclasses import asdict
import os
import platform
import sys
from ._runtime.backend import FastBackend
from .contracts import ForecastIssue, Mode
from .logging import EpisodeLogger, canonical
from .runner import SCENARIOS
from .scenario import Seeds
from .thr_scenarios import PHASE2_SCENARIOS, mechanism_scenario, route_graph
from planners.thr import HybridPlanner, PlanStatus


def plan_record(plan):
    return dict(planner=plan.planner, status=plan.status, reason=plan.reason,
                observation_time=plan.observation_time, forecast_id=plan.forecast_id,
                estimated_delivery_time=plan.delivery_time, slack_s=plan.slack_s,
                required_energy_j=plan.required_energy_j, expanded_states=plan.expanded_states,
                latency_ms=plan.latency_ms,
                steps=[dict(kind=s.edge.kind, edge=s.edge.name, source=s.edge.source, target=s.edge.target,
                            from_mode=s.edge.from_mode, to_mode=s.edge.to_mode,
                            departure_time=s.departure_time, arrival_time=s.arrival_time,
                            duration_s=s.edge.duration_s, energy_j=s.edge.energy_j) for s in plan.steps])


def run_thr_episode(scenario, kind: str, output, ground_only: bool = False, max_macros: int = 32) -> dict:
    # Episode IDs are labels, never latent seeds or private config references.
    episode_id = scenario.name + "-phase2-" + kind + ("-ground-only" if ground_only else "")
    backend = FastBackend(scenario, episode_id)
    planner = HybridPlanner(kind, modes=(Mode.GROUND,) if ground_only else (Mode.GROUND, Mode.AIR))
    graph = route_graph(backend.observe(), multi_route=scenario.name in PHASE2_SCENARIOS)
    manifest = dict(schema_version="hybrid-benchmark-v1", episode_id=episode_id,
                    purpose="phase2_mechanism_development_only", visibility="runtime_metrics_only",
                    config=asdict(scenario), config_version=scenario.config_version,
                    seeds=asdict(scenario.seeds), backend=scenario.backend_id,
                    delivery_deadline_s=scenario.mission.deadline_s,
                    planner=kind, ground_only=ground_only, route_graph=asdict(graph),
                    python_version=platform.python_version(),
                    docker_image_id=os.environ.get("HYBRID_STANDARD_IMAGE", "unrecorded-host-runtime"))
    logger = EpisodeLogger(output, manifest, episode_id)
    decisions, results = [], []
    stop_reason = "macro_limit"
    try:
        observation = backend.observe()
        logger.record("episode_start", observation.sim_time, dict(mission=asdict(observation.mission)))
        f = observation.forecast
        logger.record("forecast_issued", f.issue_time,
                      ForecastIssue(f.forecast_id, f.issue_time, f.model_version, f.source_observation_ids))
        for index in range(max_macros):
            observation = backend.observe()
            if observation.mission_status != "ACTIVE":
                stop_reason = "mission_" + observation.mission_status.lower()
                break
            plan = planner.plan(observation, graph)
            decisions.append(plan)
            logger.record("planner_decision", observation.sim_time, plan_record(plan))
            macro = plan.first_macro(observation, "macro-" + str(index))
            if macro is None:
                stop_reason = plan.status.value + ":" + plan.reason
                break
            logger.record("macro_requested", observation.sim_time, macro)
            result = backend.execute_segment(macro)
            results.append(result)
            events = [(f.issue_time, "forecast_issued", f) for f in result.forecast_issues]
            events += [(t.end_time, "transition_result", t) for t in result.transition_events]
            for stamp, event, payload in sorted(events, key=lambda e: e[0]):
                logger.record(event, stamp, payload)
            logger.record("execution_result", result.end_time, result)
            # All outcomes return to observe/plan; no stale suffix is executed.
        observation = backend.observe()
        if observation.mission_status == "ACTIVE":
            backend.stop()
            observation = backend.observe()
        summary = dict(episode_id=episode_id, planner=kind, sim_time=observation.sim_time,
                       mission_status=observation.mission_status, delivery_time=observation.delivery_time,
                       deadline_s=scenario.mission.deadline_s,
                       deadline_success=observation.delivery_time is not None and observation.delivery_time <= scenario.mission.deadline_s,
                       stop_reason=stop_reason, macro_count=len(results), replans=max(0, len(decisions) - 1),
                       energy_used_j=sum(r.energy_used_j for r in results),
                       completed_transitions=sum(t.outcome == "COMPLETED" for r in results for t in r.transition_events),
                       failure_reasons=[r.failure_reason for r in results if r.failure_reason],
                       first_decision=plan_record(decisions[0]) if decisions else None,
                       last_plan_status=decisions[-1].status if decisions else None,
                       planning_latency_ms=[p.latency_ms for p in decisions],
                       expanded_states=[p.expanded_states for p in decisions])
        logger.finish(summary)
        return summary
    finally:
        logger.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=PHASE2_SCENARIOS + SCENARIOS, default="cross_modal_restoration")
    parser.add_argument("--planner", choices=("thr", "forward", "static"), default="thr")
    parser.add_argument("--output", required=True)
    parser.add_argument("--ground-only", action="store_true")
    parser.add_argument("--layout-seed", type=int, default=11)
    parser.add_argument("--hazard-seed", type=int, default=23)
    parser.add_argument("--forecast-perception-seed", type=int, default=37)
    parser.add_argument("--action-transition-seed", type=int, default=53)
    args = parser.parse_args(argv)
    try:
        s = mechanism_scenario(args.scenario, Seeds(args.layout_seed, args.hazard_seed,
                                                   args.forecast_perception_seed, args.action_transition_seed))
        print(canonical(run_thr_episode(s, args.planner, args.output, args.ground_only)))
        return 0
    except (ValueError, FileExistsError) as exc:
        print("Episode refused: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
