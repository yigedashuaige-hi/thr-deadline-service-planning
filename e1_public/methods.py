"""Isolated evaluator injection; all search code objects/parameters remain frozen."""
from dataclasses import asdict,replace
from types import FunctionType
from .occupancy import Direct,Windows

METHODS=('THR-Full','THR-Direct','TD-Astar-Direct','TD-Astar-Windows','BM-MCTS-style','Forward','Ground-only-THR')

def clone(f,**overrides):
    g=FunctionType(f.__code__,dict(f.__globals__,**overrides),f.__name__,f.__defaults__,f.__closure__)
    g.__kwdefaults__=f.__kwdefaults__
    return g

class Method:
    def __init__(self,name):
        if name not in METHODS:raise ValueError(name)
        self.name=name;self.evaluator=None
        def evaluator(observation,static=False):
            obj=Windows(observation) if name in ('THR-Full','TD-Astar-Windows','Ground-only-THR') else Direct(observation,static)
            self.evaluator=obj
            return obj
        if name.startswith('THR') or name=='Ground-only-THR':
            from planners.thr_v3.adapter import THRV3Adapter
            from planners.thr_v3.planner import THRV3Planner,SearchWork
            from planners.thr_v2.planner import THRV2Planner
            from hybrid_benchmark.contracts import Mode
            plan=clone(THRV2Planner.plan,SafeWindowOccupancy=evaluator)
            class Controlled(THRV3Planner):
                def plan(self,o,g):
                    self.search_work=SearchWork()
                    self.last_plan=plan(self,o,g)
                    return self.last_plan
            self.adapter=THRV3Adapter()
            modes=(Mode.GROUND,) if name=='Ground-only-THR' else self.adapter.configuration.modes
            self.adapter._planner=Controlled(modes,3000)
            self.configuration=replace(self.adapter.configuration,name=name,modes=modes)
        elif name.startswith('TD-'):
            from planners.temporal_astar import TemporalAStar
            self.adapter=TemporalAStar()
            self.adapter.decide=clone(TemporalAStar.decide,ForecastOccupancy=evaluator).__get__(self.adapter)
            self.configuration=replace(self.adapter.configuration,name=name)
        elif name=='Forward':
            from planners.baselines import make_planner
            from planners.thr.planner import HybridPlanner
            self.adapter=make_planner('forward')
            self.adapter._planner.plan=clone(HybridPlanner.plan,ForecastOccupancy=evaluator).__get__(self.adapter._planner)
            self.configuration=self.adapter.configuration
        else:
            from planners.baselines import make_planner
            from planners.bm_mcts import BimodalMCTS
            from planners.baseline_common import SearchSpace
            class Space(SearchSpace):pass
            Space.__init__=clone(SearchSpace.__init__,ForecastOccupancy=evaluator)
            self.adapter=make_planner('bm_mcts')
            self.adapter.decide=clone(BimodalMCTS.decide,SearchSpace=Space).__get__(self.adapter)
            self.configuration=self.adapter.configuration
    def decide(self,o,g,segment_id):
        self.evaluator=None
        return self.adapter.decide(o,g,segment_id)
    def signature(self,decision):
        d=asdict(decision)
        if self.name.startswith('THR') or self.name=='Ground-only-THR':
            plan=asdict(self.adapter._planner.last_plan);plan.pop('latency_ms',None);d['whole_path']=plan
        elif self.name.startswith('TD-'):d['whole_path']=asdict(self.adapter.last_result) if self.adapter.last_result else None
        return d
    def occupancy_work(self):
        e=self.evaluator
        if e is None:return {}
        if isinstance(e,Windows):return dict(asdict(e.work),kind='windows',forecast_query_calls=e.queries)
        return dict(kind='direct',feasibility_calls=e.calls,forecast_query_calls=e.queries,cached_cell_times=len(e._cache))

def planner(name):return Method(name)
