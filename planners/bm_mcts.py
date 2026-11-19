"""BM-MCTS-style adaptation: UCT, bimodal resources, rollout, backpropagation.

The exploration paper's frontier/viewpoint coverage and grouped-TSP return tour
become a single delivery service objective and public geometry-guided rollout.
Simulation is ONLY forecast/model evaluation, never a simulator or THR call.
Core reference: Gao et al., arXiv:2507.21338. Not an official implementation.
"""
from dataclasses import dataclass, field
import math
from hybrid_benchmark.benchmark_runner import DecisionStatus, PlannerDecision, PlanningDiagnostics
from hybrid_benchmark.planning_budget import PlanningTimeout
from hybrid_benchmark.randomness import uniform
from .baseline_common import SearchSpace, compile_macro, terminal_decision


@dataclass
class _Node:
    state: object
    steps: tuple
    children: list = field(default_factory=list)
    pending: list | None = None
    visits: int = 0
    reward_sum: float = 0.0


class BimodalMCTS:
    def __init__(self, simulations=256, max_depth=64, exploration=math.sqrt(2),
                 rollout_epsilon=.15, temperature=.25, search_seed=1729,
                 reward_energy=.1, reward_time=.05, leaf_progress=.2, rollout_geometry=.5):
        if (type(simulations) is not int or simulations < 1 or type(max_depth) is not int or max_depth < 1 or
            not math.isfinite(exploration) or exploration <= 0 or not 0 <= rollout_epsilon <= 1 or
            not math.isfinite(temperature) or temperature <= 0 or type(search_seed) is not int or search_seed < 0 or
            any(not math.isfinite(w) or w < 0 for w in (reward_energy, reward_time, leaf_progress, rollout_geometry)) or
            reward_energy + reward_time + leaf_progress >= 1):
            raise ValueError("Invalid MCTS development budget/policy")
        self.simulations, self.max_depth, self.exploration = simulations, max_depth, exploration
        self.rollout_epsilon, self.temperature, self.search_seed = rollout_epsilon, temperature, search_seed
        self.reward_energy, self.reward_time = reward_energy, reward_time
        self.leaf_progress, self.rollout_geometry = leaf_progress, rollout_geometry

    def decide(self, observation, graph, segment_id):
        terminal = terminal_decision(observation)
        if terminal is not None:
            return terminal
        expanded, completed, rollout_steps = 0, 0, 0
        signatures = set()
        incumbent = None
        exhausted = False
        draw_index = 0
        def draw(simulation, role):
            nonlocal draw_index
            draw_index += 1
            return uniform(self.search_seed, "planner-search", observation.sim_time,
                           observation.forecast.forecast_id, simulation, role, draw_index)
        def note(steps):
            # Compress identical adjacent modes: count actual mode-sequence diversity.
            modes = [observation.robot.mode]
            for step in steps:
                if step.edge.to_mode != modes[-1]:
                    modes.append(step.edge.to_mode)
            signatures.add(tuple(modes))
        try:
            space = SearchSpace(observation, graph, dynamic=True)
            root = _Node(space.root, ())
            root_length = max(space.distances[space.root.vertex], 1e-8)
            available_time = max(observation.mission.deadline_s - observation.sim_time, 1e-8)
            for simulation in range(self.simulations):
                node, visited = root, [root]
                while node.state.vertex != "@delivered" and len(node.steps) < self.max_depth:
                    if node.pending is None:
                        node.pending = list(space.successors(node.state))
                    if node.pending:
                        # Random expansion, every legal GROUND/AIR/transition candidate.
                        index = min(len(node.pending) - 1, int(draw(simulation, "expand") * len(node.pending)))
                        target, step = node.pending.pop(index)
                        child = _Node(target, node.steps + (step,))
                        node.children.append(child)
                        node = child
                        visited.append(node)
                        expanded += 1
                        break
                    if not node.children:
                        break
                    node = max(node.children, key=lambda c: c.reward_sum / max(1, c.visits) +
                               self.exploration * math.sqrt(math.log(max(1, node.visits)) / max(1, c.visits)))
                    visited.append(node)
                state, steps = node.state, node.steps
                while state.vertex != "@delivered" and len(steps) < self.max_depth:
                    options = space.successors(state)
                    if not options:
                        break
                    if draw(simulation, "epsilon") < self.rollout_epsilon:
                        index = min(len(options) - 1, int(draw(simulation, "uniform") * len(options)))
                    else:
                        # Geometry + energy guidance, available to any planner;
                        # no THR witness/cost-to-go and no alternate future worlds.
                        weights = [math.exp(-(step.edge.energy_j / max(space.budget, 1e-8) +
                                   self.rollout_geometry * space.distances[target.vertex] / root_length) / self.temperature)
                                   for target, step in options]
                        threshold = draw(simulation, "weighted") * sum(weights)
                        index = len(weights) - 1
                        for k, weight in enumerate(weights):
                            threshold -= weight
                            if threshold <= 0:
                                index = k
                                break
                    state, step = options[index]
                    steps = steps + (step,)
                    rollout_steps += 1
                note(steps)
                if state.vertex == "@delivered":
                    candidate = (state.energy_j, state.time, steps)
                    if incumbent is None or candidate[:2] < incumbent[:2]:
                        incumbent = candidate
                    reward = 1 - self.reward_energy * state.energy_j / max(space.budget, 1e-8)
                    reward -= self.reward_time * (state.time - observation.sim_time) / available_time
                elif len(steps) >= self.max_depth:
                    # A truncated leaf gets bounded geometric progress, NEVER a
                    # delivery reward or a reachability certificate.
                    reward = self.leaf_progress * max(0, 1 - space.distances[state.vertex] / root_length)
                else:
                    reward = 0.0  # dead end, deadline/energy or forecast uncovered
                for ancestor in visited:
                    ancestor.visits += 1
                    ancestor.reward_sum += reward
                completed += 1
        except PlanningTimeout:
            # Anytime: a fully evaluated incumbent remains usable on timeout.
            exhausted = True
        except (ValueError, RecursionError) as exc:
            return PlannerDecision(DecisionStatus.UNKNOWN, None, "mcts_model_not_certified: " + str(exc),
                PlanningDiagnostics(expanded_states=expanded, simulations=completed, rollout_steps=rollout_steps,
                                    unique_mode_sequences=len(signatures)))
        diagnostics = PlanningDiagnostics(
            expanded_states=expanded, simulations=completed, rollout_steps=rollout_steps,
            unique_mode_sequences=len(signatures), budget_exhausted=exhausted,
            estimated_delivery_time=incumbent[1] if incumbent else None,
            estimated_energy_j=incumbent[0] if incumbent else None)
        if incumbent is not None:
            return PlannerDecision(DecisionStatus.ACTION, compile_macro(observation, incumbent[2], segment_id),
                                   "best_complete_mcts_sample", diagnostics)
        # Finite unsuccessful sampling is NOT proof of no viable route.
        reason = "mcts_wall_time_cap" if exhausted else "no_complete_sequence_sampled"
        return PlannerDecision(DecisionStatus.UNKNOWN, None, reason, diagnostics)
