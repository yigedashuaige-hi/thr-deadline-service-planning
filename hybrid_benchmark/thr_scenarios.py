"""Three small Phase 2 mechanism scenes plus the unchanged Phase 1 sanity scenes."""
from dataclasses import replace
from .contracts import Layout, MissionSpec, Point
from .scenario import (ForecastSpec, HazardRegion, HazardSpec, RobotParams, Scenario,
                       Seeds, development_scenario)
from planners.thr.graph import RouteArc, RouteGraph, RouteVertex


PHASE2_SCENARIOS = ("static_multi_route", "arrival_time_reversal", "cross_modal_restoration")


def mechanism_scenario(name: str, seeds: Seeds = Seeds()) -> Scenario:
    if name not in PHASE2_SCENARIOS:
        return development_scenario(name, seeds)
    base = development_scenario("closing_corridor", seeds)
    hazard = HazardSpec() if name == "static_multi_route" else HazardSpec((
        HazardRegion(8, 1, 10, 7, collapse_active_s=4.5,
                     collapse_probability_per_tick=1, collapse_dust=0.6),))
    # Deterministic mechanism checks remove actuator/traction outcome variation.
    # All three planners see precisely these same public physical parameters.
    robot = replace(base.robot, ground_speed_noise=0.0, transition_failure_probability=0.0)
    deadline = 12.0 if name == "cross_modal_restoration" else 24.0
    return replace(base, name=name, hazard=hazard, robot=robot,
                   mission=MissionSpec(Point(2, 5), Point(18, 5), deadline),
                   config_version="phase2-mechanism-v1")


def route_graph(observation, multi_route: bool = True) -> RouteGraph:
    """Built only from planner-visible mission/layout; no scenario/truth input."""
    start, target = observation.mission.start, observation.mission.delivery_target
    if not multi_route:
        return RouteGraph((RouteVertex("start", start), RouteVertex("goal", target)),
                          (RouteArc("direct", "start", "goal"),), "goal", observation.route_layout.frame)
    fork = Point(6, 5)
    return RouteGraph((RouteVertex("start", start), RouteVertex("fork", fork),
                       RouteVertex("north", Point(6, 8)), RouteVertex("east", Point(target.x, 8)),
                       RouteVertex("goal", target)),
                      (RouteArc("prefix", "start", "fork"), RouteArc("direct", "fork", "goal"),
                       RouteArc("northward", "fork", "north"), RouteArc("detour", "north", "east"),
                       RouteArc("to-goal", "east", "goal")), "goal", observation.route_layout.frame)
