"""Frozen primary outcome and metric schema for every future benchmark method."""
from dataclasses import dataclass
from enum import Enum
import math
from .contracts import Mode, PlannerObservation


METRIC_VERSION = "dynamic-hybrid-rescue-metrics-v1"
PRIMARY_METRIC = "delivery_before_deadline_success"


class Termination(str, Enum):
    DELIVERY_SUCCESS = "DELIVERY_SUCCESS"
    NOT_VIABLE = "NOT_VIABLE"
    UNKNOWN = "UNKNOWN"
    EXECUTION_FAILURE = "EXECUTION_FAILURE"
    DEADLINE_EXPIRED = "DEADLINE_EXPIRED"
    ENERGY_EXHAUSTED = "ENERGY_EXHAUSTED"
    MACRO_LIMIT = "MACRO_LIMIT"
    PLANNER_STOP = "PLANNER_STOP"


@dataclass(frozen=True, slots=True)
class EpisodeMetrics:
    delivery_before_deadline_success: bool
    delivery_time_s: float | None
    lateness_s: float | None
    delivery_censored: bool
    sim_time: float
    deadline_s: float
    energy_used_j: float
    hazard_exposure_s: float
    ground_distance_m: float
    air_distance_m: float
    transition_distance_m: float
    completed_mode_transitions: int
    transition_attempts: int
    rejected_or_failed_transitions: int
    execution_failure_count: int
    macro_count: int
    planning_calls: int
    planning_latency_ms: tuple[float, ...]
    planning_latency_total_ms: float
    planning_latency_max_ms: float
    termination: Termination
    termination_reason: str
    schema_version: str = METRIC_VERSION
    primary_metric: str = PRIMARY_METRIC


def summarize(observation: PlannerObservation, latency_ms: tuple[float, ...],
              termination: Termination, reason: str) -> EpisodeMetrics:
    if not isinstance(termination, Termination) or any(not math.isfinite(x) or x < 0 for x in latency_ms):
        raise ValueError("Metrics require a defined termination and finite nonnegative latency")
    results = observation.history
    distances = {Mode.GROUND: 0.0, Mode.AIR: 0.0, Mode.TAKEOFF: 0.0, Mode.LANDING: 0.0}
    for result in results:
        for a, b in zip(result.actual_mode_trace, result.actual_mode_trace[1:]):
            # Runtime labels an interval by its ending sample's executed mode.
            distances[b.mode] += a.pose.distance(b.pose)
    transitions = tuple(t for r in results for t in r.transition_events)
    delivered = observation.delivery_time
    success = (observation.mission_status == "SUCCEEDED" and delivered is not None and
               delivered <= observation.mission.deadline_s + 1e-8)
    if success:
        termination, reason = Termination.DELIVERY_SUCCESS, "ground_stationary_service_confirmed"
    return EpisodeMetrics(
        success, delivered, None if delivered is None else max(0.0, delivered - observation.mission.deadline_s),
        delivered is None, observation.sim_time, observation.mission.deadline_s,
        sum(r.energy_used_j for r in results), sum(r.hazard_exposure for r in results),
        distances[Mode.GROUND], distances[Mode.AIR], distances[Mode.TAKEOFF] + distances[Mode.LANDING],
        sum(t.outcome == "COMPLETED" for t in transitions), len(transitions),
        sum(t.outcome != "COMPLETED" for t in transitions),
        sum(r.failure_reason is not None for r in results), len(results), len(latency_ms), latency_ms,
        sum(latency_ms), max(latency_ms, default=0.0), termination, reason)
