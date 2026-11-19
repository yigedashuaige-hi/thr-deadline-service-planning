"""Public physical primitives and macro compiler; no THR search/certificate calls."""
from dataclasses import dataclass
import heapq
import math
from hybrid_benchmark.benchmark_runner import DecisionStatus, PlannerDecision, PlanningDiagnostics
from hybrid_benchmark.contracts import MacroSegment, Mode
from hybrid_benchmark.geometry import motion_duration
from planners.thr.model import EPS, ExecutionEstimate, ForecastOccupancy, nanoseconds


@dataclass(frozen=True, slots=True)
class SearchState:
    vertex: str
    mode: Mode
    time_ns: int
    energy_j: float = 0.0

    @property
    def time(self):
        return self.time_ns / 1_000_000_000


@dataclass(frozen=True, slots=True)
class SearchStep:
    edge: object
    departure_time: float
    arrival_time: float


def geometry_distances(graph, mission):
    """Relaxed directed graph distance to ANY legal service vertex, public to all."""
    # Optional HF colocated mode links are part of the public physical graph.
    # Omitting them would incorrectly make a Ground->Air route infinite for
    # A*/MCTS. Same relaxed geometry definition, no policy or tuning change.
    context=getattr(graph,'execution_context',None)
    distance = {v.name: math.inf for v in graph.vertices}
    queue = []
    for vertex in graph.vertices:
        if vertex.point.distance(mission.delivery_target) <= mission.delivery_radius_m:
            distance[vertex.name] = 0.0
            heapq.heappush(queue, (0.0, vertex.name))
    while queue:
        cost, target = heapq.heappop(queue)
        if cost > distance[target]:
            continue
        for arc in graph.arcs:
            if arc.target == target and arc.modes:
                candidate = cost + graph.point(arc.source).distance(graph.point(target))
                if candidate < distance[arc.source]:
                    distance[arc.source] = candidate
                    heapq.heappush(queue, (candidate, arc.source))
        if context is not None:
            for t in context.transitions:
                if t.target==target and cost<distance[t.source]:
                    # Validated colocated links have zero relaxed XY length.
                    distance[t.source]=cost
                    heapq.heappush(queue,(cost,t.source))
    distance["@delivered"] = 0.0
    return distance


class SearchSpace:
    def __init__(self, observation, graph, *, dynamic):
        self.o = observation
        self.graph, root = graph.anchor(observation.robot.pose)
        if (root is None or graph.frame != observation.route_layout.frame or
            graph.point(graph.goal).distance(observation.mission.delivery_target) > observation.mission.delivery_radius_m):
            raise ValueError("graph_pose_or_mission_mismatch")
        if observation.robot.mode not in (Mode.GROUND, Mode.AIR) or observation.robot.speed_mps > EPS:
            raise ValueError("unsupported_macro_boundary")
        if not observation.forecast.issue_time - EPS <= observation.sim_time <= observation.forecast.valid_times[-1] + EPS:
            raise ValueError("forecast_does_not_cover_current_state")
        self.root = SearchState(root, observation.robot.mode, nanoseconds(observation.sim_time))
        self.model = ExecutionEstimate(observation, self.graph)
        self.evaluator = ForecastOccupancy(observation, static=not dynamic)
        self.dynamic = dynamic
        self.budget = observation.robot.energy_remaining_j - self.model.cap.energy_reserve_j
        self.distances = geometry_distances(self.graph, observation.mission)
        self.unknown = False
        self._feasibility = {}

    def hold_done(self, state):
        return self.o.delivery_hold_s if state == self.root else 0.0

    def lower_bounds(self, state):
        c = self.model.cap
        hold = max(0.0, self.o.mission.delivery_hold_s - self.hold_done(state))
        length = self.distances[state.vertex]
        vertical = motion_duration(c.cruise_altitude_m, c.vertical_speed_mps, c.vertical_accel_mps2) if state.mode == Mode.AIR else 0
        # Relaxed geometry bounds, not a feasibility certificate or THR cost-to-go.
        energy = length * min(c.ground_power_w / c.ground_speed_mps, c.air_power_w / c.air_speed_mps)
        energy += vertical * c.transition_power_w + hold * c.ground_power_w
        duration = length / max(c.ground_speed_mps, c.air_speed_mps) + vertical + hold
        return energy, duration

    def successors(self, state):
        if state.vertex == "@delivered":
            return ()
        result = []
        for edge in self.model.edges(state.vertex, state.mode, self.hold_done(state)):
            target = SearchState(edge.target, edge.to_mode, state.time_ns + nanoseconds(edge.duration_s),
                                 state.energy_j + edge.energy_j)
            if target.energy_j > self.budget + EPS or target.time > self.o.mission.deadline_s + EPS:
                continue
            if edge.kind != "SERVICE":
                lower_energy, lower_time = self.lower_bounds(target)
                if target.energy_j + lower_energy > self.budget + EPS or target.time + lower_time > self.o.mission.deadline_s + EPS:
                    continue
            key = (edge.name, edge.from_mode, state.time_ns, edge.duration_s)
            if key not in self._feasibility:
                self._feasibility[key] = self.evaluator.feasible(edge, state.time)
            feasible = self._feasibility[key]
            if feasible is None:
                self.unknown = True
            elif feasible:
                result.append((target, SearchStep(edge, state.time, target.time)))
        return tuple(result)


def compile_macro(observation, steps, segment_id):
    first = steps[0].edge
    route = ((first.occupancy[0].point, first.occupancy[-1].point)
             if first.kind == "MOVE" else (first.occupancy[-1].point,))
    duration = first.duration_s
    if first.kind != "SERVICE" and len(steps) > 1 and steps[1].edge.kind == "SERVICE":
        duration += steps[1].edge.duration_s
    return MacroSegment(segment_id, first.to_mode, route, max(duration, 1e-6),
                        observation.forecast.issue_time, observation.backend_capabilities.footprint_m,
                        observation.route_layout.frame)


def terminal_decision(observation):
    if observation.mission_status == "SUCCEEDED":
        return PlannerDecision(DecisionStatus.STOP, None, "already_delivered", PlanningDiagnostics())
    if observation.mission_status != "ACTIVE":
        return PlannerDecision(DecisionStatus.NOT_VIABLE, None, "episode_terminal", PlanningDiagnostics())
    return None
