"""Trusted macro-boundary interventions; checkpoints never leave the owner."""
from dataclasses import dataclass
from ..contracts import ExecutionResult, MacroSegment, Mode, PlannerObservation
from .backend import EpisodeSnapshot, FastBackend


@dataclass(frozen=True, slots=True)
class PairedRollout:
    # Only these public pre-action values may be used as model/planner inputs.
    observation: PlannerObservation
    branches: tuple[tuple[MacroSegment, ExecutionResult], ...]


def paired_rollout(backend: FastBackend, snapshot: EpisodeSnapshot,
                   actions: tuple[MacroSegment, MacroSegment], *,
                   action_replicate: int, hazard_replicate: int | None = None,
                   order: tuple[Mode, Mode] = (Mode.GROUND, Mode.AIR)) -> PairedRollout:
    """Execute each action once from the SAME checkpoint, then restore owner.

    Both branches share the future hazard key within a replicate, even when
    their clocks advance to different endpoints. Action-specific keyed draws
    remain independent of branch order. Rejections are ordinary outcome labels.
    """
    if ({a.desired_mode for a in actions} != {Mode.GROUND, Mode.AIR} or
            len(actions) != 2 or set(order) != {Mode.GROUND, Mode.AIR} or len(order) != 2):
        raise ValueError("Exactly one GROUND and one AIR intervention required")
    if (snapshot.stopped or snapshot.state.mission_status != "ACTIVE" or
            snapshot.state.mode not in (Mode.GROUND, Mode.AIR) or snapshot.state.speed_mps != 0):
        raise ValueError("A live stationary macro boundary is required")
    original = backend.snapshot()
    results = {}
    try:
        backend.restore(snapshot)
        observation = backend.observe()
        for mode in order:
            backend.restore_replicate(snapshot, action_replicate=action_replicate,
                                      hazard_replicate=hazard_replicate)
            if backend.observe() != observation:
                raise AssertionError("Replicate changed observable pre-action state")
            action = next(a for a in actions if a.desired_mode == mode)
            results[mode] = (action, backend.execute_segment(action))
        return PairedRollout(observation, tuple(results[m] for m in (Mode.GROUND, Mode.AIR)))
    finally:
        backend.restore(original)
