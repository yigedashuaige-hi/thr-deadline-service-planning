"""State-augmented Hybrid A* idea adapted to the shared public route graph.

Position + locomotion mode are search state; energy/time are Pareto labels.
Current grid only, explicit transitions, mode-dependent admissible heuristic.
No arrival-time forecast propagation or backward reachability. Not official code.
Core reference: Liu et al., IEEE TVT, doi:10.1109/TVT.2025.3581339.
"""
import heapq
import itertools
from hybrid_benchmark.benchmark_runner import DecisionStatus, PlannerDecision, PlanningDiagnostics
from .baseline_common import EPS, SearchSpace, compile_macro, terminal_decision


class StateAugmentedHybridAStar:
    def __init__(self, state_limit=3000):
        if type(state_limit) is not int or state_limit < 1:
            raise ValueError("A positive A* state budget is required")
        self.state_limit = state_limit

    def decide(self, observation, graph, segment_id):
        terminal = terminal_decision(observation)
        if terminal is not None:
            return terminal
        expanded = 0
        try:
            space = SearchSpace(observation, graph, dynamic=False)
            count = itertools.count()
            root = space.root
            queue = [(space.lower_bounds(root)[0], root.time_ns, next(count), root, ())]
            # Frozen-grid resource dominance is valid: an earlier, cheaper label
            # has no worse future static feasibility. Retain faster expensive ones.
            labels = {(root.vertex, root.mode): [root]}
            while queue:
                _, _, _, state, steps = heapq.heappop(queue)
                if state not in labels.get((state.vertex, state.mode), ()):
                    continue
                if expanded >= self.state_limit:
                    return PlannerDecision(DecisionStatus.UNKNOWN, None, "astar_state_limit",
                                           PlanningDiagnostics(expanded_states=expanded, budget_exhausted=True))
                expanded += 1
                if state.vertex == "@delivered":
                    return PlannerDecision(DecisionStatus.ACTION, compile_macro(observation, steps, segment_id),
                        "static_augmented_astar_service_path", PlanningDiagnostics(
                            expanded_states=expanded, estimated_delivery_time=state.time, estimated_energy_j=state.energy_j))
                for target, step in space.successors(state):
                    key = (target.vertex, target.mode)
                    frontier = labels.setdefault(key, [])
                    if any(s.time_ns <= target.time_ns and s.energy_j <= target.energy_j + EPS for s in frontier):
                        continue
                    frontier[:] = [s for s in frontier if not (
                        target.time_ns <= s.time_ns and target.energy_j <= s.energy_j + EPS)]
                    frontier.append(target)
                    heuristic = 0 if target.vertex == "@delivered" else space.lower_bounds(target)[0]
                    heapq.heappush(queue, (target.energy_j + heuristic, target.time_ns, next(count), target, steps + (step,)))
            return PlannerDecision(DecisionStatus.NOT_VIABLE, None, "no_service_path_in_frozen_grid",
                                   PlanningDiagnostics(expanded_states=expanded))
        except (ValueError, RecursionError) as exc:
            return PlannerDecision(DecisionStatus.UNKNOWN, None, "astar_model_not_certified: " + str(exc),
                                   PlanningDiagnostics(expanded_states=expanded))
