"""Independent v3 study inputs. Existing registry/generator/methods untouched."""
from .benchmark_registry import BenchmarkEntry,FAMILIES,TOPOLOGIES,Split
from .scenario import Seeds
ID='thr-v3-stress-search-v1'
ROOT='results/'+ID
METHODS=('thr_v2','bm_mcts','thr_v3')
CONDITIONS=tuple('charged-'+m for m in METHODS)
def planner(method):
    if method=='thr_v3':
        from planners.thr_v3 import make_thr_v3
        return make_thr_v3()
    if method=='thr_v2':
        from planners.thr_v2 import make_thr_v2
        return make_thr_v2()
    if method=='bm_mcts':
        from planners.baselines import make_planner
        return make_planner(method)
    raise ValueError('Unknown v3-study method')
def entries(development=False):
    specs=[('development',2,110_000_000)] if development else [('nominal',48,120_000_000),('stress',72,130_000_000)]
    return tuple((suite,BenchmarkEntry(f'{ID}/{suite}/{family}/{i:04d}',Split.DEVELOPMENT if development else Split.FORMAL,
        family,TOPOLOGIES[i%2],Seeds(*(base+10000*f+4*i+j for j in range(4))),(i//2)%3,
        scale=(1 if i==0 else 3) if development else 1 if suite=='nominal' else 2+(i//6)%2))
        for suite,count,base in specs for f,family in enumerate(FAMILIES) for i in range(count))
