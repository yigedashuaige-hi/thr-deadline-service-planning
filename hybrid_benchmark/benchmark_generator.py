"""Trusted composition of layout, mission, hazard, forecast and backend inputs.

Candidate routes depend ONLY on layout seed/topology/scale, never a forecast,
deadline, planner, viability witness, oracle or runtime result. The immutable
RouteGraph value type is shared with existing planners; no planner is invoked.
"""
from dataclasses import dataclass, replace
from .benchmark_registry import BenchmarkEntry, LEGACY_BENCHMARK_VERSION, MISSION_WINDOWS_S
from .benchmark_structure import physical_delivery_times
from .contracts import Layout, MissionSpec, Obstacle, Point, TransitionSite
from .randomness import uniform
from .scenario import ForecastSpec, HazardRegion, HazardSpec, RobotParams, Scenario
from planners.thr.graph import RouteArc, RouteGraph, RouteVertex


@dataclass(frozen=True, slots=True)
class GeneratedBenchmark:
    entry: BenchmarkEntry
    scenario: Scenario                  # Trusted runner only, never planner input.
    graph: RouteGraph                   # Public geometric candidate graph.
    ground_routes: tuple[tuple[str, ...], ...]
    short_pair: tuple[str, str]
    long_pair: tuple[str, str]
    closure_probe: Point | None
    landing_probe: Point | None
    airspace_probe: Point | None


def _layout(entry):
    span = (16 + 4 * int(3 * uniform(entry.seeds.layout, "layout", "span"))) * entry.scale
    stages = 2 + (entry.scale - 1) * 2
    if entry.topology == "ladder":
        stages += 1
    start, fork, merge, goal = Point(2, 7), Point(4, 7), Point(4 + span, 7), Point(6 + span, 7)
    vertices = [RouteVertex("start", start), RouteVertex("fork", fork)]
    arcs = [RouteArc("stem", "start", "fork")]
    lanes, sites = [], [start, fork, merge, goal]
    for lane, y in enumerate((3, 7, 11)):
        names = []
        for stage in range(stages):
            x = fork.x + 2 + stage * (span - 4) / (stages - 1)
            name = f"lane{lane}-{stage}"
            point = Point(x, y)
            vertices.append(RouteVertex(name, point))
            names.append(name)
            if stage in (0, stages - 1):
                sites.append(point)
        route = ("fork", *names, "merge")
        for index, (a, b) in enumerate(zip(route, route[1:])):
            arcs.append(RouteArc(f"lane{lane}-edge{index}", a, b))
        lanes.append(("start", *route, "goal"))
    if entry.topology == "ladder":
        # Forward diagonals permit changing corridor; no hazard-conditioned cuts.
        for stage in range(stages - 1):
            for lane in range(3):
                for other in (lane - 1, lane + 1):
                    if 0 <= other < 3:
                        arcs.append(RouteArc(f"rung{lane}-{other}-{stage}",
                                             f"lane{lane}-{stage}", f"lane{other}-{stage + 1}"))
    vertices.extend((RouteVertex("merge", merge), RouteVertex("goal", goal)))
    # The central straight corridor is available to BOTH modes. Intermediate
    # waypoints enable pad stops, rather than imposing extra stops on ground.
    arcs.extend((RouteArc("delivery", "merge", "goal"),
                 RouteArc("central-corridor", "fork", "merge")))
    if entry.topology == "parallel":
        obstacles = tuple(Obstacle(7, y, merge.x - 3, y + 1, 2) for y in (4.5, 8.5))
    else:
        # Short dividers leave gaps for the ladder's forward diagonal links.
        obstacles = tuple(Obstacle(graph_x - .5, y, graph_x + .5, y + 1, 2)
                          for stage in range(1, stages - 1)
                          for graph_x in (fork.x + 2 + stage * (span - 4) / (stages - 1),)
                          for y in (4.5, 8.5))
    layout = Layout(span + 10, 14, 1, obstacles,
                    transition_sites=tuple(TransitionSite(p, .7) for p in sites))
    graph = RouteGraph(tuple(vertices), tuple(arcs), "goal")
    return layout, graph, tuple(lanes)


def mission_deadline(entry, layout, graph, robot):
    """v2 preserves the nominal physical slack of the same unscaled geometry.

    Only graph geometry/nominal motion/service enter this rule. Hazard, forecast,
    energy, action draws and compared planners never enter the calculation.
    Historical v1 keeps its original fixed mission windows on every scale.
    """
    base = MISSION_WINDOWS_S[entry.mission_window]
    if entry.version == LEGACY_BENCHMARK_VERSION or entry.scale == 1:
        return base
    mission = MissionSpec(graph.point("start"), graph.point("goal"), base)
    reference_layout, reference_graph, _ = _layout(replace(entry, scale=1))
    reference_mission = MissionSpec(reference_graph.point("start"), reference_graph.point("goal"), base)
    scaled = physical_delivery_times(graph, layout, robot, mission)["hybrid_min_s"]
    reference = physical_delivery_times(reference_graph, reference_layout, robot, reference_mission)["hybrid_min_s"]
    return base + scaled - reference


def generate(entry: BenchmarkEntry) -> GeneratedBenchmark:
    layout, graph, routes = _layout(entry)
    fork, merge = graph.point("fork"), graph.point("merge")
    # Hazard calendar is sampled in absolute episode seconds, independently of
    # mission windows and ALL motion estimates/algorithm outputs.
    onset = 3 + 4 * uniform(entry.seeds.hazard, "hazard", "calendar")
    rate = .18 + .08 * uniform(entry.seeds.hazard, "hazard", "growth-rate")
    multiplier = 1.7 if entry.ood_dimension == "hazard_rate" else 1.0
    onset /= multiplier
    rate *= multiplier
    mid = float(int((fork.x + merge.x) / 2))
    regions, closure, landing, airspace = [], None, None, None
    if entry.family == "control":
        # Weak remote fire does not occupy any candidate corridor or site.
        regions.append(HazardRegion(1, 0, 3, 1, fire_active_s=onset, fire_growth_per_s=.01 * multiplier))
    elif entry.family == "dynamic_multi_route":
        closure = Point(mid + .5, 7)
        regions.append(HazardRegion(mid, 6, mid + 2, 8, collapse_active_s=onset,
                                     collapse_probability_per_tick=1, collapse_dust=.6))
        # Interpretable front: consecutive bands ignite at distance/front speed.
        front_speed = (1 + uniform(entry.seeds.hazard, "hazard", "front-speed")) * multiplier
        for band in range(3):
            regions.append(HazardRegion(mid - 2 + band * 2, 10, mid + band * 2, 12,
                                         fire_active_s=onset + band * 2 / front_speed, fire_growth_per_s=rate))
    elif entry.family == "cross_modal":
        closure = Point(mid + .5, 7)
        regions.append(HazardRegion(mid, 0, mid + 2, 14, collapse_active_s=onset,
                                     collapse_probability_per_tick=1, collapse_dust=.6))
    else:
        closure = Point(mid + .5, 7)
        landing, airspace = merge, Point(mid + .5, 11)
        regions.extend((
            HazardRegion(mid, 6, mid + 2, 8, collapse_active_s=onset,
                         collapse_probability_per_tick=1, collapse_dust=.6),
            HazardRegion(merge.x - 1, 6, merge.x + 1, 8,
                         fire_active_s=onset, fire_growth_per_s=rate),
            HazardRegion(mid, 10, mid + 2, 12,
                         fire_active_s=onset / 2, fire_growth_per_s=.45 * multiplier)))
    # Traction is the existing per-leg speed variation; no new stochastic law.
    traction = .04 + .12 * uniform(entry.seeds.action_transition, "action-transition", "traction-level")
    if entry.ood_dimension == "ground_traction":
        traction = .35
    robot = RobotParams(ground_speed_noise=traction,
                        energy_capacity_j=2600 if entry.ood_dimension == "battery_capacity" else 5000)
    deadline = mission_deadline(entry, layout, graph, robot)
    noise = .01 + .02 * uniform(entry.seeds.forecast_perception, "forecast-perception", "sensor-level")
    forecast = ForecastSpec(horizon_s=60, perception_noise=.15 if entry.ood_dimension == "forecast_noise" else noise)
    scenario = Scenario(entry.instance_id, entry.seeds, layout, HazardSpec(tuple(regions)), forecast,
                        MissionSpec(graph.point("start"), graph.point("goal"), deadline), robot,
                        config_version=entry.version)
    return GeneratedBenchmark(entry, scenario, graph, routes,
                              ("start", "fork"), ("fork", "merge"), closure, landing, airspace)
