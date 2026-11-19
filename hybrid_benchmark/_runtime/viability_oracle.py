"""Development oracle from public state + existing model priors, never truth.

Only deterministic-current latent states are supported. Hypothetical future
paths and execution draws are materialized at issue time before any scoring.
The unchanged FastBackend integrator/safety/service logic evaluates sequences.
"""
from dataclasses import dataclass
import math
import statistics
from ..contracts import MacroSegment, Mode, PlannerObservation, Point, Status
from ..randomness import uniform
from ..scenario import HazardSpec, RobotParams, Scenario, Seeds
from .backend import EpisodeState, FastBackend
from .hazard import CurrentHazard, RealizedCell


class UnsupportedBelief(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ModelPrior:
    # Existing generative parameters, deliberately no world seeds/checkpoint.
    hazard: HazardSpec
    robot: RobotParams


@dataclass(frozen=True, slots=True)
class Step:
    kind: str
    source: str
    target: str
    mode: Mode
    arc: str = ""

    @property
    def key(self):
        return ":".join((self.kind, self.source, self.target, self.mode.value, self.arc))


@dataclass(frozen=True, slots=True)
class Sequence:
    steps: tuple[Step, ...]

    @property
    def name(self):
        return " / ".join(s.key for s in self.steps)


def candidate_sequences(observation, graph):
    """All simple directed paths; at most one mode change per visited vertex.

    No forecast pruning: an over-conservative forecast is exactly one gate
    question. No cycles, explicit WAIT, retries or feedback policies are added.
    """
    graph, root = graph.anchor(observation.robot.pose)
    if root is None:
        raise ValueError("Public state is not on graph")
    sequences = []
    def visit(vertex, mode, steps, visited):
        if vertex == graph.goal:
            if mode == Mode.AIR:
                steps += (Step("LAND", vertex, vertex, Mode.GROUND),)
            sequences.append(Sequence(steps + (Step("SERVICE", vertex, vertex, Mode.GROUND),)))
            return
        for arc in graph.arcs:
            if arc.source != vertex or arc.target in visited:
                continue
            for next_mode in arc.modes:
                prefix = steps
                if next_mode != mode:
                    prefix += (Step("TAKEOFF" if next_mode == Mode.AIR else "LAND",
                                    vertex, vertex, next_mode),)
                visit(arc.target, next_mode,
                      prefix + (Step("MOVE", vertex, arc.target, next_mode, arc.name),),
                      visited | {arc.target})
    visit(root, observation.robot.mode, (), {root})
    return graph, tuple(sequences)


def witness_sequence(plan):
    if not plan.steps:
        return None
    return Sequence(tuple(Step(s.edge.kind, s.edge.source,
                               s.edge.source if s.edge.kind == "SERVICE" else s.edge.target,
                               s.edge.to_mode, s.edge.name if s.edge.kind == "MOVE" else "")
                          for s in plan.steps))


def known_current_cells(observation, prior):
    """Reconstruct only point-mass current priors, without inspecting truth.

    The forecast uncertainty scalar is not a likelihood/posterior. Do not invert
    clipped observations or invent a distribution over current fire/terrain.
    """
    if observation.mission_status != "ACTIVE" or observation.robot.speed_mps != 0:
        raise UnsupportedBelief("Only live stationary public boundaries supported")
    tick = int(observation.sim_time / prior.hazard.tick_s + 1e-8)
    for region in prior.hazard.regions:
        def has_advanced(active):
            return tick >= max(1, math.ceil(active / prior.hazard.tick_s - 1e-8))
        if (region.fire_growth_per_s > 0 and prior.hazard.fire_growth_noise > 0
                and has_advanced(region.fire_active_s)):
            raise UnsupportedBelief("Current stochastic fire posterior unsupported by observation interface")
        if 0 < region.collapse_probability_per_tick < 1 and has_advanced(region.collapse_active_s):
            raise UnsupportedBelief("Current stochastic collapse posterior unsupported by observation interface")
    hazard = CurrentHazard(observation.route_layout, prior.hazard, 0)
    hazard.advance(observation.sim_time)
    return hazard.current_cells()


class _PriorHazard(CurrentHazard):
    def __init__(self, observation, prior, split, replicate):
        super().__init__(observation.route_layout, prior.hazard, 0)
        self._split, self._replicate = split, replicate
        self._tick = int(observation.sim_time / prior.hazard.tick_s + 1e-8)
        self._cells = known_current_cells(observation, prior)

    def _draw(self, *key):
        # Computational namespace; not any episode's hidden hazard seed.
        return uniform(0, "hazard", "phase3b-prior", self._split, self._replicate, *key)


@dataclass(frozen=True, slots=True)
class ExecutionDraw:
    step_key: str
    traction: float
    actuator: float


@dataclass(frozen=True, slots=True)
class BeliefSample:
    issue_time: float
    first_tick: int
    hazard_frames: tuple[tuple[RealizedCell, ...], ...]
    execution_draws: tuple[ExecutionDraw, ...]


def issue_ensemble(observation: PlannerObservation, prior: ModelPrior, sequences,
                   *, split: str, count: int):
    """Frozen generative hypotheses conditional on a known current latent state.

    Different hypotheses have identical h. IID per-leg traction and Bernoulli
    actuators retain their existing laws. Semantic step keys couple candidate
    comparisons, without a PRNG cursor or changing each sequence's marginals.
    """
    if count < 1 or split not in ("selection", "heldout"):
        raise ValueError("Explicit selection/heldout split and positive count required")
    initial = known_current_cells(observation, prior)
    first = int(observation.sim_time / prior.hazard.tick_s + 1e-8)
    last = math.ceil(observation.mission.deadline_s / prior.hazard.tick_s - 1e-8)
    if observation.mission.deadline_s > observation.forecast.valid_times[-1] + 1e-8:
        raise UnsupportedBelief("Issued forecast does not cover delivery deadline")
    stochastic_hazard = any(
        (r.fire_growth_per_s > 0 and prior.hazard.fire_growth_noise > 0) or
        0 < r.collapse_probability_per_tick < 1 for r in prior.hazard.regions)
    keys = sorted({s.key for sequence in sequences for s in sequence.steps})
    samples, deterministic_frames = [], None
    for replicate in range(count):
        if deterministic_frames is None or stochastic_hazard:
            hazard = _PriorHazard(observation, prior, split, replicate)
            frames = [initial]
            for tick in range(first + 1, last + 1):
                hazard.advance(round(tick * prior.hazard.tick_s, 9))
                # Share unchanged values instead of retaining duplicate zero cells.
                frame = tuple(old if old == new else new
                              for old, new in zip(frames[-1], hazard.current_cells()))
                frames.append(frame)
            frozen = tuple(frames)
            if not stochastic_hazard:
                deterministic_frames = frozen
        else:
            frozen = deterministic_frames
        draws = tuple(ExecutionDraw(key,
            uniform(0, "action-transition", "phase3b-prior", split, replicate, key, "traction"),
            uniform(0, "action-transition", "phase3b-prior", split, replicate, key, "transition")) for key in keys)
        samples.append(BeliefSample(observation.sim_time, first, frozen, draws))
    return tuple(samples)


class _FrozenHazard(CurrentHazard):
    def __init__(self, observation, prior, sample):
        super().__init__(observation.route_layout, prior.hazard, 0)
        self._sample = sample
        self._tick, self._cells = sample.first_tick, sample.hazard_frames[0]

    def advance(self, episode_time):
        target = int(episode_time / self._spec.tick_s + 1e-8)
        index = target - self._sample.first_tick
        if target < self._tick or not 0 <= index < len(self._sample.hazard_frames):
            raise ValueError("Frozen belief horizon/clock violation")
        self._tick, self._cells = target, self._sample.hazard_frames[index]


class _SampleBackend(FastBackend):
    def __init__(self, observation, prior, sample):
        self._issued_forecast = observation.forecast
        # Reuse the exact physical integrator; no privileged world config/seeds.
        from ..scenario import ForecastSpec
        scenario = Scenario("phase3b-hypothesis", Seeds(0, 0, 0, 0), observation.route_layout,
                            prior.hazard, ForecastSpec(), observation.mission, prior.robot)
        super().__init__(scenario, observation.episode_id)
        s = observation.robot
        self._state = EpisodeState(observation.sim_time, s.pose, s.mode, s.speed_mps,
                                   s.energy_remaining_j, observation.delivery_hold_s,
                                   observation.delivery_time, observation.mission_status)
        self._history = observation.history
        self._hazard = _FrozenHazard(observation, prior, sample)
        self._draws = {d.step_key: d for d in sample.execution_draws}

    def _issue(self):
        # Open-loop U never consumes future reissued observations/forecasts.
        return self._issued_forecast

    def _action_draw(self, *key):
        draw = self._draws[key[1]]
        return draw.traction if key[0] == "traction" else draw.actuator


@dataclass(frozen=True, slots=True)
class MissionOutcome:
    success: bool
    energy_j: float
    delivery_time: float | None
    elapsed_s: float
    reason: str | None


def step_macro(step, backend, graph, issue_time):
    s = backend._state
    z = backend.capabilities().cruise_altitude_m if step.mode == Mode.AIR else 0.0
    endpoint = graph.point(step.target)
    endpoint = Point(endpoint.x, endpoint.y, z)
    route = (Point(s.pose.x, s.pose.y, z), endpoint) if step.kind == "MOVE" else (endpoint,)
    return MacroSegment(step.key, step.mode, route,
                        max(1e-6, backend._scenario.mission.deadline_s - s.sim_time),
                        issue_time, backend.capabilities().footprint_m, graph.frame)


def evaluate_sample(observation, prior, graph, sequences, sample):
    """Shared-prefix checkpoint tree, propagating actual duration/energy/mode.

    Every child restores its parent boundary. The tree is an efficiency device;
    each leaf is a fixed U, not a feedback policy with clairvoyant branching.
    """
    backend = _SampleBackend(observation, prior, sample)
    tree = {}
    for sequence in sequences:
        node = tree
        for step in sequence.steps:
            node = node.setdefault(step, {})
        node[None] = sequence.name
    results = {}
    def collect(node, outcome):
        for step, child in node.items():
            if step is None:
                results[child] = outcome
            else:
                collect(child, outcome)
    def visit(node, reason=None):
        s = backend._state
        success = (reason is None and s.mission_status == "SUCCEEDED" and s.delivery_time is not None
                   and s.delivery_time <= observation.mission.deadline_s + 1e-8)
        outcome = MissionOutcome(success, observation.robot.energy_remaining_j - s.energy_j,
                                 s.delivery_time if success else None,
                                 s.sim_time - observation.sim_time, reason)
        if reason or success:
            collect(node, outcome)
            return
        saved = backend.snapshot()
        for step, child in node.items():
            if step is None:
                results[child] = outcome
                continue
            backend.restore(saved)
            result = backend.execute_segment(step_macro(step, backend, graph, observation.forecast.issue_time))
            visit(child, result.failure_reason if result.terminal_status != Status.COMPLETED else None)
        backend.restore(saved)
    visit(tree)
    return results


def wilson(successes, count):
    z = 1.959963984540054
    p = successes / count
    denominator = 1 + z * z / count
    center = (p + z * z / (2 * count)) / denominator
    radius = z * math.sqrt(p * (1 - p) / count + z * z / (4 * count * count)) / denominator
    return max(0, center - radius), min(1, center + radius)


def paired_comparison(a, b):
    wins = sum(x.success and not y.success for x, y in zip(a, b))
    losses = sum(y.success and not x.success for x, y in zip(a, b))
    discordant = wins + losses
    pvalue = (min(1, 2 * sum(math.comb(discordant, k) for k in range(min(wins, losses) + 1))
                  / 2 ** discordant) if discordant else 1.0)
    return dict(wins=wins, losses=losses, probability_difference=(wins - losses) / len(a),
                exact_paired_pvalue=pvalue)


def outcome_summary(outcomes):
    success = [o for o in outcomes if o.success]
    from collections import Counter
    return dict(n=len(outcomes), successes=len(success), rescue_probability=len(success) / len(outcomes),
                probability_ci95=wilson(len(success), len(outcomes)),
                expected_energy_j=statistics.mean(o.energy_j for o in outcomes),
                expected_delivery_time_given_success_s=statistics.mean(o.delivery_time for o in success) if success else None,
                expected_elapsed_until_termination_s=statistics.mean(o.elapsed_s for o in outcomes),
                failures=dict(Counter(o.reason or "no_delivery" for o in outcomes if not o.success)))


def select_sequence(outcomes):
    """Probability first; energy for statistically unresolved probability ties.

    Bonferroni controls comparisons to the empirical probability leader inside
    this small fixed candidate family. Heldout never participates in selection.
    """
    if not outcomes or not any(o.success for rows in outcomes.values() for o in rows):
        return None, ()
    summaries = {name: outcome_summary(rows) for name, rows in outcomes.items()}
    leader = max(sorted(outcomes), key=lambda name: summaries[name]["successes"])
    alpha = 0.05 / max(1, len(outcomes) * (len(outcomes) - 1) // 2)
    ties = tuple(name for name in sorted(outcomes) if
        paired_comparison(outcomes[leader], outcomes[name])["exact_paired_pvalue"] >= alpha)
    selected = min(ties, key=lambda name: (summaries[name]["expected_energy_j"], name))
    return selected, ties
