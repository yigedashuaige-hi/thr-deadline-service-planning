"""Independent development episode runner. Fixed scripts, no THR implementation."""
import argparse
from dataclasses import asdict, replace
import hashlib
import os
from pathlib import Path
import platform
import sys
from ._runtime.backend import FastBackend
from .contracts import ForecastIssue, Mode, Status
from .development_actions import scripted_action
from .logging import EpisodeLogger, canonical
from .scenario import Seeds, development_scenario


SCENARIOS = ("short_ground", "closing_corridor", "fire_airspace", "landing_closes")


def source_digest() -> str:
    h = hashlib.sha256()
    root = Path(__file__).resolve().parent
    for path in sorted(root.rglob("*.py")):
        h.update(str(path.relative_to(root)).encode())
        h.update(path.read_bytes())
    return h.hexdigest()


def run_episode(scenario, policy: str, output) -> dict:
    config_hash = hashlib.sha256(canonical(scenario).encode()).hexdigest()
    episode_id = scenario.name + "-" + policy + "-" + config_hash[:12]
    backend = FastBackend(scenario, episode_id)
    manifest = dict(schema_version="hybrid-benchmark-v1", episode_id=episode_id,
                    purpose="phase1_development_only", visibility="runtime_metrics_only",
                    config=asdict(scenario), config_hash=config_hash,
                    config_version=scenario.config_version, backend=scenario.backend_id,
                    delivery_deadline_s=scenario.mission.deadline_s,
                    seeds=asdict(scenario.seeds), source_sha256=source_digest(),
                    python_version=platform.python_version(),
                    docker_image_id=os.environ.get("HYBRID_STANDARD_IMAGE", "unrecorded-host-runtime"),
                    policy=policy)
    logger = EpisodeLogger(output, manifest, episode_id)
    results = []
    try:
        observation = backend.observe()
        logger.record("episode_start", observation.sim_time, dict(mission=asdict(observation.mission)))
        f = observation.forecast
        logger.record("forecast_issued", f.issue_time,
                      ForecastIssue(f.forecast_id, f.issue_time, f.model_version, f.source_observation_ids))
        modes = (Mode.GROUND,) if policy == "ground" else (Mode.AIR, Mode.GROUND)
        for index, mode in enumerate(modes):
            action = scripted_action(backend.observe(), mode, "script-" + str(index))
            logger.record("macro_requested", backend.observe().sim_time, action)
            result = backend.execute_segment(action)
            results.append(result)
            events = [(f.issue_time, "forecast_issued", f) for f in result.forecast_issues]
            events += [(t.end_time, "transition_result", t) for t in result.transition_events]
            for time, kind, payload in sorted(events, key=lambda e: e[0]):
                logger.record(kind, time, payload)
            logger.record("execution_result", result.end_time, result)
            if result.terminal_status != Status.COMPLETED or result.mission_status != "ACTIVE":
                break
        observation = backend.observe()
        if observation.mission_status == "ACTIVE":
            backend.stop()
            observation = backend.observe()
        reasons = [r.failure_reason for r in results if r.failure_reason]
        summary = dict(episode_id=episode_id, sim_time=observation.sim_time,
                       mission_status=observation.mission_status, delivery_time=observation.delivery_time,
                       deadline_s=scenario.mission.deadline_s,
                       deadline_success=observation.delivery_time is not None and observation.delivery_time <= scenario.mission.deadline_s,
                       failure_reasons=reasons, energy_used_j=sum(r.energy_used_j for r in results),
                       energy_model_id=scenario.robot.energy_model_id,
                       hazard_exposure=sum(r.hazard_exposure for r in results),
                       completed_transitions=sum(t.outcome == "COMPLETED" for r in results for t in r.transition_events),
                       segment_count=len(results))
        logger.finish(summary)
        return summary
    finally:
        logger.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="closing_corridor")
    parser.add_argument("--policy", choices=("ground", "air"), default="ground")
    parser.add_argument("--output", required=True, help="New subdirectory under project results/")
    parser.add_argument("--layout-seed", type=int, default=11)
    parser.add_argument("--hazard-seed", type=int, default=23)
    parser.add_argument("--forecast-perception-seed", type=int, default=37)
    parser.add_argument("--action-transition-seed", type=int, default=53)
    parser.add_argument("--deadline", type=float)
    args = parser.parse_args(argv)
    try:
        scenario = development_scenario(args.scenario, Seeds(args.layout_seed, args.hazard_seed,
                                                            args.forecast_perception_seed, args.action_transition_seed))
        if args.deadline is not None:
            scenario = replace(scenario, mission=replace(scenario.mission, deadline_s=args.deadline))
        print(canonical(run_episode(scenario, args.policy, args.output)))
        return 0
    except (ValueError, FileExistsError) as exc:
        print("Episode refused: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
