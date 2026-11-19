"""Frozen fresh entries, separate from every historical benchmark registry."""
from .benchmark_registry import BenchmarkEntry, BENCHMARK_VERSION, FAMILIES, Split, TOPOLOGIES, registry
from .scenario import Seeds
from .logging import PROJECT_ROOT
from planners.baselines import CONFIGURATIONS, PLANNER_NAMES, make_planner
from planners.thr_v2 import make_thr_v2

PROTOCOL_ID = "phase7.6-confirmation-v1"
ROOT = "results/phase7_6-confirmatory-20261003"
DRY_ROOT = "results/phase7_6-development-dry-20261003"
METHODS = ("static", "forward", "hybrid_astar", "bm_mcts", "thr", "thr_v2", "thr_ground")


def items():
    return tuple((suite, BenchmarkEntry(
        f"{PROTOCOL_ID}/{suite}/{family}/{i:04d}", Split.FORMAL, family,
        TOPOLOGIES[i % 2], Seeds(*(base + 10000*f + 4*i + axis for axis in range(4))),
        mission_window=(i // 2) % 3, scale=1 if suite == "nominal" else 2 + (i // 6) % 2))
        for suite, count, base in (("nominal",96,1000000),("stress",24,2000000))
        for f,family in enumerate(FAMILIES) for i in range(count))


def planner(method):
    if method not in METHODS:
        raise ValueError("Unknown frozen method")
    return make_thr_v2() if method == "thr_v2" else make_planner(method)


def configuration(method):
    return planner(method).configuration


def validate_setup():
    if f"**FROZEN — {PROTOCOL_ID}" not in (PROJECT_ROOT / "docs/PHASE7_6_PROTOCOL.md").read_text():
        raise ValueError("Freeze protocol before generation or planner invocation")
    if BENCHMARK_VERSION != "dynamic-hybrid-rescue-v2" or PLANNER_NAMES != tuple(m for m in METHODS if m != "thr_v2"):
        raise ValueError("Frozen benchmark/methods changed")
    if any(c.version != "paper1-baselines-v1" or c.wall_time_cap_s != 5 or c.macro_budget != 64
           for c in CONFIGURATIONS):
        raise ValueError("Frozen baseline configuration changed")
    v2 = configuration("thr_v2")
    if (v2.version != "thr-v2-exact-windows-v1" or v2.state_limit != 3000 or
            v2.wall_time_cap_s != 5 or v2.macro_budget != 64):
        raise ValueError("Frozen THR-v2 configuration changed")
    selected = items()
    old = {getattr(e.seeds, axis) for s in Split for e in registry(s)
           for axis in ("layout", "hazard", "forecast_perception", "action_transition")}
    from .phase7_sets import sweep_entries
    old.update(getattr(e.seeds, axis) for e in sweep_entries()
               for axis in ("layout", "hazard", "forecast_perception", "action_transition"))
    new = [getattr(e.seeds, axis) for _,e in selected
           for axis in ("layout", "hazard", "forecast_perception", "action_transition")]
    if len(selected) != 480 or len(set(new)) != 1920 or set(new) & old:
        raise ValueError("Fresh size/seed namespace isolation failed")
    return selected
