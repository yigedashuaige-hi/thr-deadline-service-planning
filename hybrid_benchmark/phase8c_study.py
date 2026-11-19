"""Independent Phase8C registry and interventions; no frozen factory edits."""
from dataclasses import dataclass,replace
from .benchmark_registry import BenchmarkEntry,FAMILIES,TOPOLOGIES,Split
from .scenario import Seeds
from .contracts import Mode

ID='paper1-thr-v3-adoption-v1'
ROOT='results/'+ID
METHODS=('thr','thr_v2','thr_v3','forward','bm_mcts','thr_v3_air_disabled',
         'thr_v3_no_dominance','thr_v3_no_bounds','thr_v3_no_incumbent')
CONDITIONS=tuple('charged-'+m for m in METHODS)

@dataclass(frozen=True)
class AblationConfiguration:
    name: str='thr_v3_ablation'
    version: str='thr-v3-ablation-v1'
    state_limit: int=3000
    wall_time_cap_s: float=5.0
    macro_budget: int=64
    modes: tuple[Mode,...]=(Mode.GROUND,Mode.AIR)
    replan: str='after_each_successful_macro_with_actual_observation'
    execution_failure: str='terminate_on_first_execution_failure'
    dominance: bool=True
    reverse_bounds: bool=True
    incumbent_pruning: bool=True

def planner(method):
    if method in ('thr','forward','bm_mcts'):
        from planners.baselines import make_planner
        return make_planner(method)
    if method=='thr_v2':
        from planners.thr_v2 import make_thr_v2
        return make_thr_v2()
    # Keep algorithm imports inside the caller's measured PREPARATION interval.
    # Importing the public registry must not prewarm v3 or an ablation.
    from planners.thr_v3.adapter import THRV3Adapter
    p=THRV3Adapter()
    if method=='thr_v3':return p
    if method=='thr_v3_air_disabled':
        from planners.thr_v3.planner import THRV3Planner
        p.configuration=replace(p.configuration,name=method,version='thr-v3-air-disabled-v1',modes=(Mode.GROUND,))
        p._planner=THRV3Planner(p.configuration.modes,p.configuration.state_limit)
        return p
    if method not in METHODS:raise ValueError('Unknown Phase8C method')
    config=AblationConfiguration(name=method,version=method.replace('_','-')+'-v1',
        dominance=method!='thr_v3_no_dominance',reverse_bounds=method!='thr_v3_no_bounds',
        incumbent_pruning=method!='thr_v3_no_incumbent')
    p.configuration=config
    from planners.thr_v3_ablation import THRV3AblationPlanner
    p._planner=THRV3AblationPlanner(config.modes,config.state_limit,dominance=config.dominance,
        bounds=config.reverse_bounds,incumbent_pruning=config.incumbent_pruning)
    return p

def entries(development=False):
    specs=[('development',2,141_000_000)] if development else [('nominal',48,150_000_000),('stress',72,160_000_000)]
    return tuple((suite,BenchmarkEntry(f'{ID}/{"development-r2" if development else suite}/{family}/{i:04d}',
        Split.DEVELOPMENT if development else Split.FORMAL,family,TOPOLOGIES[i%2],
        Seeds(*(base+10000*f+4*i+j for j in range(4))),(i//2)%3,
        scale=(1 if i==0 else 3) if development else 1 if suite=='nominal' else 2+(i//6)%2))
        for suite,count,base in specs for f,family in enumerate(FAMILIES) for i in range(count))
