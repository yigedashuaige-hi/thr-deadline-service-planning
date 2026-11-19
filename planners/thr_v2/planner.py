"""Computational implementation: frozen Bellman search + exact safe windows."""
import math
import time
from hybrid_benchmark.contracts import Mode
from planners.thr.model import EPS, ExecutionEstimate
from planners.thr.planner import HybridPlanner, PlanResult, PlanStatus, _Solution, _StateLimit
from .windows import SafeWindowOccupancy


class THRV2Planner(HybridPlanner):
    def __init__(self, modes=(Mode.GROUND, Mode.AIR), state_limit=3000):
        super().__init__("thr", modes, state_limit)
        self.evaluator = None

    def plan(self, observation, graph):
        # Mirrors v1 plan's status/terminal/certificate handling. The inherited
        # _backward is the ORIGINAL function: same order, nanosecond labels,
        # bounds, objective, tie breaking, state cap and horizon propagation.
        started = time.perf_counter()
        self.evaluator = None  # no stale or interrupted build survives replanning
        expanded, labels = 0, ()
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
                evaluator = self.evaluator = SafeWindowOccupancy(observation)
                try:
                    solution, expanded, labels = self._backward(observation, model, evaluator, root)
                    budget = observation.robot.energy_remaining_j - model.cap.energy_reserve_j
                    if solution.steps and solution.energy <= budget + EPS:
                        status, reason = PlanStatus.VIABLE, "deadline_service_witness"
                    elif solution.unknown:
                        status, reason = PlanStatus.UNKNOWN, "forecast_horizon_insufficient"
                    else:
                        status = PlanStatus.NOT_VIABLE
                        reason = "energy_insufficient" if math.isfinite(solution.energy) else "no_feasible_sequence_in_route_graph"
                        solution = _Solution(solution.energy, unknown=False)
                except _StateLimit:
                    status, reason, expanded = PlanStatus.UNKNOWN, "state_limit_reached", self.state_limit
                except (ValueError, RecursionError) as exc:
                    status, reason = PlanStatus.UNKNOWN, "model_not_certified: " + str(exc)
        elapsed = (time.perf_counter() - started) * 1000
        return PlanResult("thr_v2", status, reason, observation.sim_time, observation.forecast.forecast_id,
                          solution.steps, solution.energy if math.isfinite(solution.energy) else None,
                          solution.delivery, None if solution.delivery is None else observation.mission.deadline_s - solution.delivery,
                          expanded, elapsed, labels)
