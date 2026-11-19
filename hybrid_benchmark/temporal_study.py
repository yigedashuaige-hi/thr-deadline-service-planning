"""Independent study registry; no scenario or frozen-method changes."""
from .benchmark_registry import BenchmarkEntry, Split, FAMILIES, TOPOLOGIES
from .scenario import Seeds

ID = 'paper1-independent-temporal-v1'
ROOT = 'results/' + ID
METHODS = ('thr_v3', 'bm_mcts', 'td_astar')
CONDITIONS = tuple('charged-'+m for m in METHODS)

def planner(method):
    if method == 'td_astar':
        from planners.temporal_astar import TemporalAStar
        return TemporalAStar()
    if method == 'thr_v3':
        from planners.thr_v3.adapter import THRV3Adapter
        return THRV3Adapter()
    if method == 'bm_mcts':
        from planners.baselines import make_planner
        return make_planner(method)
    raise ValueError('Unknown independent temporal-study method')

def entries(development=False):
    base = 409_000_000 if development else 410_000_000
    count = 2 if development else 12
    return tuple(BenchmarkEntry(f'{ID}/{"development" if development else "formal"}/{family}/{i:02d}',
        Split.DEVELOPMENT if development else Split.FORMAL, family, TOPOLOGIES[i%2],
        Seeds(*(base+10000*f+4*i+j for j in range(4))), ((i+f)%3 if development else (i//2)%3))
        for f,family in enumerate(FAMILIES) for i in range(count))
