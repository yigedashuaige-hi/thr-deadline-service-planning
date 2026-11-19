"""Independent C/D/E protocol inputs. No frozen planner implementation changes."""
from dataclasses import replace
from .benchmark_registry import BenchmarkEntry, FAMILIES, TOPOLOGIES, Split
from .scenario import Seeds
from .contracts import Mode
from planners.baselines import make_planner
from planners.thr_v2 import make_thr_v2
from planners.thr_v2.planner import THRV2Planner

ID = 'paper1-computation-and-modality-v1'
ROOT = 'results/' + ID
CONDITIONS = tuple(f'{clock}-{method}' for clock in ('free','charged')
                   for method in ('thr','thr_v2','forward','bm_mcts')) + ('free-thr_v2_air_disabled',)

def planner(method):
    if method == 'thr_v2_air_disabled':
        p = make_thr_v2()
        p.configuration = replace(p.configuration, name=method,
            version='thr-v2-exact-windows-air-disabled-v1', modes=(Mode.GROUND,))
        p._planner = THRV2Planner(p.configuration.modes, p.configuration.state_limit)
        return p
    return make_thr_v2() if method == 'thr_v2' else make_planner(method)

def entries(development=False):
    # Eight development bases: every family/topology; windows/scales fixed here.
    # Formal design is exactly the original benchmark-v2 balance, new RNG streams.
    specs = [('development',2,70_000_000)] if development else [
        ('nominal',96,80_000_000),('stress',24,90_000_000)]
    return tuple((suite, BenchmarkEntry(f'{ID}/{suite}/{family}/{i:04d}',
        Split.DEVELOPMENT if development else Split.FORMAL, family, TOPOLOGIES[i%2],
        Seeds(*(base+10000*f+4*i+j for j in range(4))), (i//2)%3,
        scale=(1 if suite=='nominal' else 2+(i//6)%2) if not development else (1 if i==0 else 3)))
        for suite,count,base in specs for f,family in enumerate(FAMILIES) for i in range(count))
