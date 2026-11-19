"""Predeclared Phase 7 sets, kept outside every frozen benchmark registry."""
from .benchmark_registry import BenchmarkEntry, FAMILIES, Split, TOPOLOGIES, registry
from .scenario import Seeds
from .logging import PROJECT_ROOT
from planners.baselines import CONFIGURATIONS, PLANNER_NAMES

PROTOCOL_ID = "phase7-robustness-v1"
ROOT = "results/phase7-evaluation-20261002"
DRY_ROOT = "results/phase7-development-dry-20261002"


def sweep_entries():
    return tuple(BenchmarkEntry(
        f"phase7-exploratory-scale-v1/{family}/{topology}/scale{scale}",
        Split.DEVELOPMENT, family, topology,
        Seeds(*(400000 + 4000 * fi + 4 * ti + axis for axis in range(4))),
        mission_window=1, scale=scale)
        for fi, family in enumerate(FAMILIES)
        for ti, topology in enumerate(TOPOLOGIES) for scale in (1, 2, 3))


def items():
    return tuple(("ood", e) for e in registry(Split.OOD)) + tuple(("scale_sweep", e) for e in sweep_entries())


def validate_setup():
    if f"**FROZEN — {PROTOCOL_ID}" not in (PROJECT_ROOT / "docs/PHASE7_PROTOCOL.md").read_text():
        raise ValueError("Freeze Phase 7 protocol before planner performance")
    if len(registry(Split.OOD)) != 20 or len(sweep_entries()) != 24:
        raise ValueError("Frozen Phase 7 sets changed")
    if PLANNER_NAMES != ("static", "forward", "hybrid_astar", "bm_mcts", "thr", "thr_ground"):
        raise ValueError("Frozen methods changed")
    if any(c.version != "paper1-baselines-v1" or c.wall_time_cap_s != 5 or c.macro_budget != 64
           for c in CONFIGURATIONS):
        raise ValueError("Frozen budgets/configuration changed")
    return items()
