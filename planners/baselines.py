"""Phase 5 frozen factory; no benchmark seeds, outcomes, or split inspection."""
from dataclasses import dataclass
from hybrid_benchmark.contracts import Mode
from hybrid_benchmark.benchmark_runner import ExistingHybridAdapter
from hybrid_benchmark.planning_budget import WALL_TIME_CAP_S
from .state_augmented_astar import StateAugmentedHybridAStar
from .bm_mcts import BimodalMCTS


@dataclass(frozen=True, slots=True)
class BaselineConfiguration:
    name: str
    category: str
    future_forecast: bool
    planning_deadline: bool
    backward_viability: bool
    state_limit: int | None = 3000
    simulations: int = 0
    max_depth: int | None = None
    exploration: float | None = None
    rollout_epsilon: float | None = None
    rollout_temperature: float | None = None
    search_seed: int | None = None
    reward_energy: float | None = None
    reward_time: float | None = None
    leaf_progress: float | None = None
    rollout_geometry: float | None = None
    modes: tuple[Mode, ...] = (Mode.GROUND, Mode.AIR)
    wall_time_cap_s: float = WALL_TIME_CAP_S
    macro_budget: int = 64
    replan: str = "after_each_successful_macro_with_actual_observation"
    execution_failure: str = "terminate_on_first_execution_failure"
    version: str = "paper1-baselines-v1"


CONFIGURATIONS = (
    BaselineConfiguration("static", "internal_mechanism", False, False, False),
    BaselineConfiguration("forward", "internal_mechanism", True, False, False),
    BaselineConfiguration("hybrid_astar", "literature_adaptation", False, True, False),
    BaselineConfiguration("bm_mcts", "literature_style_adaptation", True, True, False,
                          state_limit=None, simulations=256, max_depth=64, exploration=2 ** .5,
                          rollout_epsilon=.15, rollout_temperature=.25, search_seed=1729,
                          reward_energy=.1, reward_time=.05, leaf_progress=.2, rollout_geometry=.5),
    BaselineConfiguration("thr", "main_method", True, True, True),
    BaselineConfiguration("thr_ground", "internal_ablation", True, True, True, modes=(Mode.GROUND,)),
)
PLANNER_NAMES = tuple(c.name for c in CONFIGURATIONS)


def make_planner(name):
    config = next((c for c in CONFIGURATIONS if c.name == name), None)
    if config is None:
        raise ValueError("Unknown frozen planner configuration")
    if name == "hybrid_astar":
        planner = StateAugmentedHybridAStar(config.state_limit)
    elif name == "bm_mcts":
        planner = BimodalMCTS(config.simulations, config.max_depth, config.exploration,
                             config.rollout_epsilon, config.rollout_temperature, config.search_seed,
                             config.reward_energy, config.reward_time, config.leaf_progress, config.rollout_geometry)
    else:
        planner = ExistingHybridAdapter("thr" if name == "thr_ground" else name,
                                        modes=config.modes, state_limit=config.state_limit)
    planner.configuration = config
    return planner
