"""Independent, direct-occupancy time-dependent resource A* baseline."""
from dataclasses import dataclass, asdict
from hybrid_benchmark.contracts import Mode, MacroSegment
from hybrid_benchmark.benchmark_runner import PlannerDecision, DecisionStatus, PlanningDiagnostics
from planners.thr.model import ExecutionEstimate, ForecastOccupancy, nanoseconds, EPS
from .search import Arc, solve

@dataclass(frozen=True)
class Configuration:
    name: str = 'td_astar'
    version: str = 'independent-temporal-astar-v1-r2'
    state_limit: int = 3000
    wall_time_cap_s: float = 5.0
    macro_budget: int = 64
    modes: tuple = (Mode.GROUND, Mode.AIR)
    objective: str = 'energy_then_completion_time_then_action_rank'
    waiting: bool = False

@dataclass(frozen=True)
class Diagnostics(PlanningDiagnostics):
    search_work: dict | None = None

class TemporalAStar:
    """Only shared public primitives/predicate; no THR search/window imports.

    Exact time and mode are label coordinates. Lower-energy same-time labels
    dominate; earlier arrivals never dominate later arrivals. Reverse distances
    ignore occupancy, so they are optimistic. All graph/heuristic work is inside
    decide. Partial SERVICE applies only at the literal initial state.
    """
    def __init__(self):
        self.configuration = Configuration()
        self.last_result = None

    def decide(self, o, graph, segment_id):
        def reject(reason, status=DecisionStatus.UNKNOWN):
            return PlannerDecision(status, None, reason, Diagnostics())
        if o.mission_status != 'ACTIVE':
            return reject('episode_terminal', DecisionStatus.STOP)
        if o.robot.mode not in self.configuration.modes or o.robot.speed_mps > EPS:
            return reject('unsupported_observation')
        if getattr(graph, 'execution_context', None) is not None:
            return reject('unsupported_HF_context')
        graph, root = graph.anchor(o.robot.pose)
        if root is None:
            return reject('robot_not_on_route_graph')
        if graph.frame != o.route_layout.frame or graph.point(graph.goal).distance(o.mission.delivery_target) > o.mission.delivery_radius_m:
            return reject('graph_mission_frame_mismatch')
        if not o.forecast.issue_time-EPS <= o.sim_time <= o.forecast.valid_times[-1]+EPS:
            return reject('forecast_does_not_cover_current_state')
        model = ExecutionEstimate(o, graph)
        evaluator = ForecastOccupancy(o)
        arcs, primitive = [], {}
        # This adapter supports FAST's memoryless stopped primitives only.
        # Heading/contact/warm histories are not silently abstracted for HF.
        for vertex in graph.vertices:
            for mode in self.configuration.modes:
                state = vertex.name + ':' + mode.value
                hold = o.delivery_hold_s if vertex.name == root and mode == o.robot.mode else 0.
                for rank, e in enumerate(model.edges(vertex.name, mode, hold)):
                    token = str(len(arcs))
                    target = '@delivered' if e.kind == 'SERVICE' else e.target + ':' + e.to_mode.value
                    arcs.append(Arc(state, target, nanoseconds(e.duration_s), e.energy_j, rank, token))
                    primitive[token] = e
        r = solve(arcs, root+':'+o.robot.mode.value, '@delivered', nanoseconds(o.sim_time),
                  nanoseconds(o.mission.deadline_s+EPS),
                  o.robot.energy_remaining_j-model.cap.energy_reserve_j+EPS,
                  lambda a,t: evaluator.feasible(primitive[a.token], t/1e9),
                  self.configuration.state_limit)
        self.last_result = r
        d = Diagnostics(expanded_states=r.expanded, budget_exhausted=r.reason=='state_limit',
                        estimated_delivery_time=None if r.finish is None else r.finish/1e9,
                        estimated_energy_j=r.cost, search_work=r.work)
        if r.status != 'VIABLE':
            return PlannerDecision(DecisionStatus[r.status], None, r.reason, d)
        path = [primitive[t] for t in r.tokens]
        first = path[0]
        route = (first.occupancy[0].point, first.occupancy[-1].point) if first.kind=='MOVE' else (first.occupancy[-1].point,)
        duration = first.duration_s
        if first.kind != 'SERVICE' and len(path)>1 and path[1].kind=='SERVICE':
            duration += path[1].duration_s
        macro = MacroSegment(segment_id, first.to_mode, route, max(duration,1e-6),
                             o.forecast.issue_time, model.cap.footprint_m, o.route_layout.frame)
        return PlannerDecision(DecisionStatus.ACTION, macro, 'deadline_service_witness', d)
