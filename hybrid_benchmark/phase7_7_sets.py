"""Predeclared exploratory operators and resource variants, no outcome input."""
from dataclasses import asdict, dataclass, replace
from .benchmark_generator import generate
from .benchmark_registry import BenchmarkEntry, FAMILIES, Split, TOPOLOGIES, registry
from .benchmark_structure import physical_delivery_times
from .logging import PROJECT_ROOT
from .scenario import Seeds
from planners.baselines import make_planner
from planners.thr_v2 import make_thr_v2

PROTOCOL_ID = "phase7.7-mechanism-v1"
ROOT = "results/phase7_7-mechanism-20261003"
DRY_ROOT = "results/phase7_7-development-dry-20261003"
STATES = (1000, 3000, 12000)
SIMULATIONS = (64, 256, 1024)
DEADLINES = (1.05, 1.5, 2.25)
HAZARDS = (.5, 1., 1.7)
BUDGET_METHODS = tuple(f"thr_v2_s{x}" for x in STATES) + tuple(f"bm_mcts_n{x}" for x in SIMULATIONS)
REGIME_METHODS = ("static", "forward", "bm_mcts_n256", "thr_v2_s3000", "thr_ground")


@dataclass(frozen=True)
class Cell:
    suite: str
    entry: BenchmarkEntry
    base_id: str
    deadline_factor: float | None = None
    hazard_factor: float | None = None

    @property
    def methods(self):
        return BUDGET_METHODS if self.suite == "budget" else REGIME_METHODS


def cells():
    output = []
    for f, family in enumerate(FAMILIES):
        for t, topology in enumerate(TOPOLOGIES):
            for scale in (1, 3):
                for r in range(2):
                    i = 8*t + 4*(scale == 3) + r
                    k = 3000000 + 10000*f + 4*i
                    name = f"{PROTOCOL_ID}/budget/{family}/{i:04d}"
                    output.append(Cell("budget", BenchmarkEntry(name, Split.DEVELOPMENT, family,
                        topology, Seeds(k,k+1,k+2,k+3), mission_window=1, scale=scale), name))
            for r in range(2):
                i = 2*t+r
                k = 4000000 + 10000*f + 4*i
                base = f"{PROTOCOL_ID}/regime/{family}/{i:04d}"
                for d, deadline in enumerate(DEADLINES):
                    for h, hazard in enumerate(HAZARDS):
                        name = f"{base}-d{d}-h{h}"
                        entry = BenchmarkEntry(name, Split.DEVELOPMENT, family, topology,
                            Seeds(k,k+1,k+2,k+3), mission_window=1, scale=1)
                        output.append(Cell("regime", entry, base, deadline, hazard))
    return tuple(output)


def scenario(cell):
    g = generate(cell.entry)
    if cell.suite == "budget":
        return g
    s = g.scenario
    times = physical_delivery_times(g.graph, s.layout, s.robot, s.mission)
    regions = tuple(replace(region, fire_active_s=region.fire_active_s/cell.hazard_factor,
        collapse_active_s=region.collapse_active_s/cell.hazard_factor,
        fire_growth_per_s=region.fire_growth_per_s*cell.hazard_factor) for region in s.hazard.regions)
    return replace(g, scenario=replace(s, mission=replace(s.mission,
        deadline_s=times["hybrid_min_s"]*cell.deadline_factor), hazard=replace(s.hazard, regions=regions)))


def planner(method):
    if method.startswith("thr_v2_s"):
        limit = int(method.removeprefix("thr_v2_s"))
        if limit not in STATES:
            raise ValueError("Undeclared state budget")
        p = make_thr_v2()
        p.configuration = replace(p.configuration, state_limit=limit)
        p._planner.state_limit = limit
        return p
    if method.startswith("bm_mcts_n"):
        n = int(method.removeprefix("bm_mcts_n"))
        if n not in SIMULATIONS:
            raise ValueError("Undeclared simulation budget")
        p = make_planner("bm_mcts")
        p.configuration = replace(p.configuration, simulations=n)
        p.simulations = n
        return p
    if method not in REGIME_METHODS:
        raise ValueError("Undeclared method")
    return make_planner(method)


def validate_setup():
    if f"**FROZEN — {PROTOCOL_ID}" not in (PROJECT_ROOT / "docs/PHASE7_7_PROTOCOL.md").read_text():
        raise ValueError("Freeze before any performance")
    from .phase7_sets import sweep_entries
    from .phase7_6_sets import items
    old_entries = tuple(e for s in Split for e in registry(s)) + sweep_entries() + tuple(e for s,e in items())
    old = {v for e in old_entries for v in asdict(e.seeds).values()}
    selected = cells()
    seeds = {v for c in selected for v in asdict(c.entry.seeds).values()}
    if (len(selected) != 176 or sum(len(c.methods) for c in selected) != 912 or
            len(seeds) != 48*4 or seeds & old):
        raise ValueError("Matrix or fresh namespace mismatch")
    return selected
