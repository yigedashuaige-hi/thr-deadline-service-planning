"""Common runner adapter; independent configuration, frozen v1 table untouched."""
from dataclasses import dataclass
from hybrid_benchmark.benchmark_runner import ExistingHybridAdapter
from hybrid_benchmark.contracts import Mode
from .planner import THRV2Planner


@dataclass(frozen=True)
class THRV2Configuration:
    name: str = "thr_v2"
    version: str = "thr-v2-exact-windows-v1"
    state_limit: int = 3000
    wall_time_cap_s: float = 5.0
    macro_budget: int = 64
    modes: tuple[Mode, ...] = (Mode.GROUND, Mode.AIR)
    replan: str = "after_each_successful_macro_with_actual_observation"
    execution_failure: str = "terminate_on_first_execution_failure"


class THRV2Adapter(ExistingHybridAdapter):
    def __init__(self):
        self.configuration = THRV2Configuration()
        self._planner = THRV2Planner(self.configuration.modes, self.configuration.state_limit)
