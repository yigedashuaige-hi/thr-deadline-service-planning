from dataclasses import dataclass
from hybrid_benchmark.benchmark_runner import ExistingHybridAdapter,PlanningDiagnostics
from hybrid_benchmark.contracts import Mode
from .planner import THRV3Planner

@dataclass(frozen=True)
class THRV3Configuration:
    name: str='thr_v3'
    version: str='thr-v3-admissible-exact-time-v1'
    state_limit: int=3000
    wall_time_cap_s: float=5.0
    macro_budget: int=64
    modes: tuple[Mode,...]=(Mode.GROUND,Mode.AIR)
    replan: str='after_each_successful_macro_with_actual_observation'
    execution_failure: str='terminate_on_first_execution_failure'

class THRV3Adapter(ExistingHybridAdapter):
    def __init__(self):
        self.configuration=THRV3Configuration()
        self._planner=THRV3Planner(self.configuration.modes,self.configuration.state_limit)

    def decide(self,observation,graph,segment_id):
        from dataclasses import asdict,replace
        result=super().decide(observation,graph,segment_id)
        return replace(result,diagnostics=THRV3Diagnostics(**asdict(result.diagnostics),search_work=asdict(self._planner.search_work)))

@dataclass(frozen=True,slots=True)
class THRV3Diagnostics(PlanningDiagnostics):
    search_work: dict | None=None
