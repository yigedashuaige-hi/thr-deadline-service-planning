"""Shared public planner adapter and execution; development entrypoint stays gated."""
import argparse
from dataclasses import asdict, dataclass
from enum import Enum
import os
import time
from typing import Protocol
from .benchmark_generator import generate
from .benchmark_metrics import Termination, summarize
from .benchmark_registry import Split, lookup, registry
from .contracts import ExecutionBackend, MacroSegment, PlannerObservation
from .logging import EpisodeLogger, canonical
from .planning_budget import PlanningTimeout, WALL_TIME_CAP_S, planning_budget
from planners.thr.graph import RouteGraph


class DecisionStatus(str, Enum):
    ACTION = "ACTION"
    NOT_VIABLE = "NOT_VIABLE"
    UNKNOWN = "UNKNOWN"
    STOP = "STOP"


@dataclass(frozen=True, slots=True)
class PlanningDiagnostics:
    expanded_states: int | None = 0
    simulations: int = 0
    rollout_steps: int = 0
    unique_mode_sequences: int = 0
    budget_exhausted: bool = False
    estimated_delivery_time: float | None = None
    estimated_energy_j: float | None = None


@dataclass(frozen=True, slots=True)
class PlannerDecision:
    status: DecisionStatus
    macro: MacroSegment | None
    reason: str = ""
    diagnostics: PlanningDiagnostics | None = None

    def __post_init__(self):
        if not isinstance(self.status, DecisionStatus) or (self.status == DecisionStatus.ACTION) != (self.macro is not None):
            raise ValueError("An ACTION decision must contain exactly one macro")


class BenchmarkPlanner(Protocol):
    def decide(self, observation: PlannerObservation, graph: RouteGraph, segment_id: str) -> PlannerDecision: ...


class ExistingHybridAdapter:
    """Development smoke adapter; future A*/MCTS consume the same contract."""
    def __init__(self, kind="thr", modes=None, state_limit=3000):
        from planners.thr import HybridPlanner
        self._planner = HybridPlanner(kind, state_limit=state_limit,
                                      **({"modes": modes} if modes is not None else {}))

    def decide(self, observation, graph, segment_id):
        from planners.thr import PlanStatus
        plan = self._planner.plan(observation, graph)
        status = {PlanStatus.VIABLE: DecisionStatus.ACTION, PlanStatus.PLAN_FOUND: DecisionStatus.ACTION,
                  PlanStatus.NOT_VIABLE: DecisionStatus.NOT_VIABLE, PlanStatus.UNKNOWN: DecisionStatus.UNKNOWN}[plan.status]
        macro = plan.first_macro(observation, segment_id)
        if status == DecisionStatus.ACTION and macro is None:
            status = DecisionStatus.STOP
        return PlannerDecision(status, macro, plan.reason, PlanningDiagnostics(
            expanded_states=plan.expanded_states,
            budget_exhausted=plan.reason == "state_limit_reached",
            estimated_delivery_time=plan.delivery_time, estimated_energy_j=plan.required_energy_j))


def run_development(entry, planner: BenchmarkPlanner, output, *, backend_factory=None, max_macros=64,
                    method_id="custom-adapter"):
    # Reject BEFORE generation, backend construction or any planner invocation.
    # A later formal-experiment phase must explicitly introduce its own entrypoint.
    if entry.split != Split.DEVELOPMENT or entry not in registry(Split.DEVELOPMENT):
        raise ValueError("Phase 4 planner execution is restricted to benchmark-development")
    return _run_episode(entry, planner, output, backend_factory=backend_factory,
                        max_macros=max_macros, method_id=method_id,
                        purpose="benchmark_development_only", episode_id="benchmark-development-episode")


def _run_episode(entry, planner, output, *, backend_factory=None, max_macros=64,
                 method_id="custom-adapter", purpose, episode_id, generated=None):
    """Trusted execution core. Callers must validate their split before entry."""
    if type(max_macros) is not int or max_macros < 1:
        raise ValueError("A positive common macro budget is required")
    if not isinstance(method_id, str) or not method_id:
        raise ValueError("A method identifier must be recorded")
    if backend_factory is None:
        from ._runtime.backend import FastBackend
        backend_factory = FastBackend
    # Trusted exploratory protocols may supply a predeclared external scenario
    # operator. All historical callers retain the exact original generation.
    generated = generate(entry) if generated is None else generated
    if generated.entry != entry:
        raise ValueError("Generated scenario must belong to the validated entry")
    scenario = generated.scenario
    # Episode label contains no seeds or private hazard parameters.
    backend: ExecutionBackend = backend_factory(scenario, episode_id)
    configuration = getattr(planner, "configuration", None)
    logger = EpisodeLogger(output, dict(
        purpose=purpose, visibility="runtime_metrics_only",
        registry_entry=asdict(entry), config=asdict(scenario), config_version=entry.version,
        seeds=asdict(scenario.seeds), backend=scenario.backend_id,
        deadline_s=scenario.mission.deadline_s, route_graph=asdict(generated.graph),
        method_id=method_id, metric_schema="dynamic-hybrid-rescue-metrics-v1", max_macros=max_macros,
        planning_wall_time_cap_s=WALL_TIME_CAP_S,
        planner_configuration=asdict(configuration) if configuration is not None else None,
        docker_image_id=os.environ.get("HYBRID_STANDARD_IMAGE", "unrecorded-host-runtime")), episode_id)
    latency, work, termination, reason = [], [], Termination.MACRO_LIMIT, "macro_budget"
    try:
        observation = backend.observe()
        logger.record("episode_start", observation.sim_time, observation.mission)
        logger.record("forecast_issued", observation.forecast.issue_time, dict(forecast_id=observation.forecast.forecast_id))
        for index in range(max_macros):
            observation = backend.observe()
            if observation.mission_status != "ACTIVE":
                break
            started = time.perf_counter()
            try:
                with planning_budget():
                    decision = planner.decide(observation, generated.graph, f"macro-{index}")
            except PlanningTimeout:
                decision = PlannerDecision(DecisionStatus.UNKNOWN, None, "planning_wall_time_cap",
                                           PlanningDiagnostics(expanded_states=None, budget_exhausted=True))
            latency.append((time.perf_counter() - started) * 1000)
            work.append(asdict(decision.diagnostics) if decision.diagnostics is not None else None)
            logger.record("planner_decision", observation.sim_time, decision)
            if decision.status != DecisionStatus.ACTION:
                termination = {DecisionStatus.NOT_VIABLE: Termination.NOT_VIABLE,
                               DecisionStatus.UNKNOWN: Termination.UNKNOWN,
                               DecisionStatus.STOP: Termination.PLANNER_STOP}[decision.status]
                reason = decision.reason
                break
            logger.record("macro_requested", observation.sim_time, decision.macro)
            result = backend.execute_segment(decision.macro)
            events = [(f.issue_time, "forecast_issued", f) for f in result.forecast_issues]
            events += [(t.end_time, "transition_result", t) for t in result.transition_events]
            for stamp, event, payload in sorted(events, key=lambda e: e[0]):
                logger.record(event, stamp, payload)
            logger.record("execution_result", result.end_time, result)
            # One outcome policy for all methods: any execution failure ends this
            # episode; recoverable failures stay separately visible in metrics.
            if result.failure_reason is not None:
                reason = result.failure_reason
                termination = (Termination.DEADLINE_EXPIRED if reason == "deadline" else
                               Termination.ENERGY_EXHAUSTED if reason == "energy_reserve_exhausted" else
                               Termination.EXECUTION_FAILURE)
                break
        observation = backend.observe()
        if observation.mission_status == "ACTIVE":
            backend.stop()
            observation = backend.observe()
        metrics = summarize(observation, tuple(latency), termination, reason)
        summary = dict(episode_id=episode_id, planning_work=work, **asdict(metrics))
        logger.finish(summary)
        return metrics
    finally:
        logger.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", default=registry()[0].instance_id)
    from planners.baselines import PLANNER_NAMES, make_planner
    parser.add_argument("--planner", choices=PLANNER_NAMES, default="thr")
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    entry = lookup(args.instance)
    if entry.split != Split.DEVELOPMENT:
        parser.error("Phase 4 permits planner smoke tests on development entries only")
    print(canonical(run_development(entry, make_planner(args.planner), args.output, method_id=args.planner)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
