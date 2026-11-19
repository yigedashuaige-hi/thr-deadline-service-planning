"""Backward deadline/resource viability and two controls on the same hybrid graph."""
from dataclasses import dataclass
from enum import Enum
import heapq
import itertools
import math
import time
from hybrid_benchmark.contracts import MacroSegment, Mode, PlannerObservation
from .graph import RouteGraph
from .model import EPS, EstimatedEdge, ExecutionEstimate, ForecastOccupancy, nanoseconds


class PlanStatus(str, Enum):
    VIABLE = "VIABLE"
    NOT_VIABLE = "NOT_VIABLE"
    UNKNOWN = "UNKNOWN"
    PLAN_FOUND = "PLAN_FOUND"  # Controls deliberately do not certify deadline viability.


@dataclass(frozen=True, slots=True)
class PlannedStep:
    edge: EstimatedEdge
    departure_time: float
    arrival_time: float


@dataclass(frozen=True, slots=True)
class ViabilityLabel:
    vertex: str
    mode: Mode
    arrival_time: float
    required_energy_j: float | None
    delivery_time: float | None
    unknown: bool


@dataclass(frozen=True, slots=True)
class PlanResult:
    planner: str
    status: PlanStatus
    reason: str
    observation_time: float
    forecast_id: str
    steps: tuple[PlannedStep, ...]
    required_energy_j: float | None
    delivery_time: float | None
    slack_s: float | None
    expanded_states: int
    latency_ms: float
    viability: tuple[ViabilityLabel, ...] = ()

    def first_macro(self, observation: PlannerObservation, segment_id: str) -> MacroSegment | None:
        if not self.steps or self.status not in (PlanStatus.VIABLE, PlanStatus.PLAN_FOUND):
            return None
        if (abs(observation.sim_time - self.observation_time) > EPS or
            observation.forecast.forecast_id != self.forecast_id):
            raise ValueError("Replan before executing against a changed observation/forecast")
        first = self.steps[0].edge
        route = (first.occupancy[0].point, first.occupancy[-1].point) if first.kind == "MOVE" else (first.occupancy[-1].point,)
        duration = first.duration_s
        # Runtime auto-services a GROUND arrival. Fuse SERVICE once in the macro
        # budget; do not execute it again after landing/traversal succeeds.
        if first.kind != "SERVICE" and len(self.steps) > 1 and self.steps[1].edge.kind == "SERVICE":
            duration += self.steps[1].edge.duration_s
        return MacroSegment(segment_id, first.to_mode, route, max(duration, 1e-6),
                            observation.forecast.issue_time, observation.backend_capabilities.footprint_m,
                            observation.route_layout.frame)


@dataclass(frozen=True, slots=True)
class _Solution:
    energy: float = math.inf
    delivery: float | None = None
    steps: tuple[PlannedStep, ...] = ()
    unknown: bool = False


class _StateLimit(Exception):
    pass


class HybridPlanner:
    """Minimum-energy feasible sequence; earliest delivery breaks energy ties.

    THR computes E(v, mode, time): least forecast-feasible energy to complete
    GROUND service by deadline. VIABLE iff E <= current usable battery.
    Forward controls minimize the SAME energy but do not apply the deadline.
    """
    def __init__(self, kind: str = "thr", modes=(Mode.GROUND, Mode.AIR), state_limit: int = 3000):
        if kind not in ("thr", "forward", "static"):
            raise ValueError("Planner must be thr, forward or static")
        if not modes or any(m not in (Mode.GROUND, Mode.AIR) for m in modes) or state_limit < 1:
            raise ValueError("Invalid planner modes/state limit")
        self.kind, self.modes, self.state_limit = kind, tuple(modes), state_limit

    def plan(self, observation: PlannerObservation, graph: RouteGraph) -> PlanResult:
        started = time.perf_counter()
        expanded = 0
        labels = ()
        status, reason, solution = PlanStatus.UNKNOWN, "unsupported_observation", _Solution()
        if observation.mission_status == "SUCCEEDED":
            solution = _Solution(0.0, observation.delivery_time)
            status, reason = PlanStatus.VIABLE, "already_delivered"
        elif observation.mission_status != "ACTIVE":
            status, reason = PlanStatus.NOT_VIABLE, "episode_terminal"
        elif observation.robot.mode in self.modes and observation.robot.speed_mps <= EPS:
            graph, root = graph.anchor(observation.robot.pose)
            if (graph.frame != observation.route_layout.frame or
                graph.point(graph.goal).distance(observation.mission.delivery_target) > observation.mission.delivery_radius_m):
                reason = "graph_mission_frame_mismatch"
            elif root is None:
                reason = "robot_not_on_route_graph"
            elif not observation.forecast.issue_time - EPS <= observation.sim_time <= observation.forecast.valid_times[-1] + EPS:
                reason = "forecast_does_not_cover_current_state"
            else:
                model = ExecutionEstimate(observation, graph)
                evaluator = ForecastOccupancy(observation, static=self.kind == "static")
                try:
                    if self.kind == "thr":
                        solution, expanded, labels = self._backward(observation, model, evaluator, root)
                    else:
                        solution, expanded = self._forward(observation, model, evaluator, root)
                    budget = observation.robot.energy_remaining_j - model.cap.energy_reserve_j
                    if solution.steps and solution.energy <= budget + EPS:
                        status = PlanStatus.VIABLE if self.kind == "thr" else PlanStatus.PLAN_FOUND
                        reason = "deadline_service_witness" if self.kind == "thr" else "forward_plan_without_deadline_certificate"
                    elif solution.unknown:
                        status, reason = PlanStatus.UNKNOWN, "forecast_horizon_insufficient"
                    else:
                        status = PlanStatus.NOT_VIABLE
                        reason = "energy_insufficient" if math.isfinite(solution.energy) else "no_feasible_sequence_in_route_graph"
                        solution = _Solution(solution.energy, unknown=False)
                except _StateLimit:
                    status, reason = PlanStatus.UNKNOWN, "state_limit_reached"
                    expanded = self.state_limit
                except (ValueError, RecursionError) as exc:
                    status, reason = PlanStatus.UNKNOWN, "model_not_certified: " + str(exc)
        elapsed = (time.perf_counter() - started) * 1000
        return PlanResult(self.kind, status, reason, observation.sim_time, observation.forecast.forecast_id,
                          solution.steps, solution.energy if math.isfinite(solution.energy) else None,
                          solution.delivery, None if solution.delivery is None else observation.mission.deadline_s - solution.delivery,
                          expanded, elapsed, labels)

    def _backward(self, observation, model, evaluator, root):
        memo = {}
        expanded = 0
        deadline = observation.mission.deadline_s
        root_key = (root, observation.robot.mode, nanoseconds(observation.sim_time))

        def solve(vertex, mode, tick):
            nonlocal expanded
            key = (vertex, mode, tick)
            if key in memo:
                return memo[key]
            expanded += 1
            if expanded > self.state_limit:
                raise _StateLimit()
            departure = tick / 1_000_000_000
            # Optimistic travel bound only prunes impossible times; no hazard assumption.
            point = model.graph.point(vertex)
            distance = max(0.0, point.distance(observation.mission.delivery_target) - observation.mission.delivery_radius_m)
            hold_done = observation.delivery_hold_s if key == root_key else 0.0
            lower_time = distance / max(model.cap.ground_speed_mps, model.cap.air_speed_mps)
            lower_time += max(0.0, observation.mission.delivery_hold_s - hold_done)
            if departure + lower_time > deadline + EPS:
                memo[key] = _Solution()
                return memo[key]
            best = _Solution()
            uncertain = False
            for edge in model.edges(vertex, mode, hold_done, self.modes):
                arrival_tick = tick + nanoseconds(edge.duration_s)
                arrival = arrival_tick / 1_000_000_000
                if arrival > deadline + EPS:
                    continue
                feasible = evaluator.feasible(edge, departure)
                if feasible is None:
                    uncertain = True
                    continue
                if not feasible:
                    continue
                tail = _Solution(0.0, arrival) if edge.kind == "SERVICE" else solve(edge.target, edge.to_mode, arrival_tick)
                uncertain |= tail.unknown
                if not math.isfinite(tail.energy):
                    continue
                candidate = _Solution(edge.energy_j + tail.energy, tail.delivery,
                                      (PlannedStep(edge, departure, arrival),) + tail.steps)
                if (candidate.energy, candidate.delivery) < (best.energy, best.delivery if best.delivery is not None else math.inf):
                    best = candidate
            memo[key] = _Solution(best.energy, best.delivery, best.steps, uncertain)
            return memo[key]

        result = solve(*root_key)
        labels = tuple(ViabilityLabel(v, mode, tick / 1_000_000_000,
                                     s.energy if math.isfinite(s.energy) else None, s.delivery, s.unknown)
                       for (v, mode, tick), s in memo.items())
        return result, expanded, labels

    def _forward(self, observation, model, evaluator, root):
        # Energy label-setting control: future occupancy allowed, deadline absent.
        counter = itertools.count()
        root_key = (root, observation.robot.mode, nanoseconds(observation.sim_time))
        queue = [(0.0, root_key[2], next(counter), root_key, ())]
        best = {root_key: 0.0}
        expanded = 0
        uncertain = False
        budget = observation.robot.energy_remaining_j - model.cap.energy_reserve_j
        search_end = observation.forecast.valid_times[-1]
        while queue:
            energy, tick, _, key, steps = heapq.heappop(queue)
            if energy > best.get(key, math.inf) + EPS:
                continue
            expanded += 1
            if expanded > self.state_limit:
                raise _StateLimit()
            vertex, mode, _ = key
            if vertex == "@delivered":
                return _Solution(energy, tick / 1_000_000_000, steps), expanded
            hold_done = observation.delivery_hold_s if key == root_key else 0.0
            for edge in model.edges(vertex, mode, hold_done, self.modes):
                spent = energy + edge.energy_j
                if spent > budget + EPS:
                    continue
                arrival_tick = tick + nanoseconds(edge.duration_s)
                arrival = arrival_tick / 1_000_000_000
                if arrival > search_end + EPS:
                    uncertain = True
                    continue
                feasible = evaluator.feasible(edge, tick / 1_000_000_000)
                if feasible is None:
                    uncertain = True
                    continue
                if not feasible:
                    continue
                new = (edge.target, edge.to_mode, arrival_tick)
                if spent >= best.get(new, math.inf) - EPS:
                    continue
                best[new] = spent
                path = steps + (PlannedStep(edge, tick / 1_000_000_000, arrival),)
                heapq.heappush(queue, (spent, arrival_tick, next(counter), new, path))
        return _Solution(unknown=uncertain), expanded
