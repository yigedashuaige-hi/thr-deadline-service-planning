"""Planner-side development scripts. Import graph contains public values only."""
from .contracts import MacroSegment, Mode, PlannerObservation, Point


def scripted_action(observation: PlannerObservation, mode: Mode, segment_id: str) -> MacroSegment:
    """Uses only planner-visible values; no scenario, seed, truth or backend."""
    z = observation.backend_capabilities.cruise_altitude_m if mode == Mode.AIR else 0.0
    p, target = observation.robot.pose, observation.mission.delivery_target
    route = (Point(p.x, p.y, z), Point(target.x, target.y, z))
    return MacroSegment(segment_id, mode, route,
                        max(0.1, observation.mission.deadline_s - observation.sim_time + 0.1),
                        observation.forecast.issue_time, observation.backend_capabilities.footprint_m)
