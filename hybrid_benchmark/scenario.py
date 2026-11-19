"""Trusted scenario input (not a planner observation). SI units throughout."""
from dataclasses import dataclass
import math
from .contracts import Layout, MissionSpec, Obstacle, Point
from .randomness import uniform


@dataclass(frozen=True, slots=True)
class Seeds:
    layout: int = 11
    hazard: int = 23
    forecast_perception: int = 37
    action_transition: int = 53

    def __post_init__(self):
        if any(type(v) is not int or v < 0 for v in (
            self.layout, self.hazard, self.forecast_perception, self.action_transition
        )):
            raise ValueError("Seeds must be nonnegative integers")


@dataclass(frozen=True, slots=True)
class HazardRegion:
    x_min: float
    y_min: float
    x_max: float
    y_max: float
    fire_active_s: float = 0.0
    fire_growth_per_s: float = 0.0
    collapse_active_s: float = 0.0
    collapse_probability_per_tick: float = 0.0
    collapse_dust: float = 0.9

    def __post_init__(self):
        if not all(math.isfinite(v) for v in (
            self.x_min, self.y_min, self.x_max, self.y_max, self.fire_active_s,
            self.fire_growth_per_s, self.collapse_active_s, self.collapse_probability_per_tick, self.collapse_dust
        )):
            raise ValueError("Hazard region parameters must be finite")

    def contains(self, x: float, y: float) -> bool:
        return self.x_min <= x < self.x_max and self.y_min <= y < self.y_max


@dataclass(frozen=True, slots=True)
class HazardSpec:
    regions: tuple[HazardRegion, ...] = ()
    tick_s: float = 0.1
    fire_growth_noise: float = 0.35
    dust_decay_per_s: float = 0.5
    ground_fire_limit: float = 0.55
    air_fire_limit: float = 0.9
    air_smoke_limit: float = 0.8
    landing_fire_limit: float = 0.3
    model_version: str = "fire-collapse-current-v1"

    def __post_init__(self):
        if not isinstance(self.regions, tuple) or not all(isinstance(r, HazardRegion) for r in self.regions):
            raise ValueError("Hazard regions must be an immutable tuple")


@dataclass(frozen=True, slots=True)
class ForecastSpec:
    horizon_s: float = 30.0
    sample_step_s: float = 0.5
    issue_period_s: float = 1.0
    perception_noise: float = 0.03
    growth_bias_scale: float = 0.15
    uncertainty_per_s: float = 0.01
    collapse_limit: float = 0.5
    model_version: str = "observed-prior-extrapolation-v1"


@dataclass(frozen=True, slots=True)
class RobotParams:
    ground_speed_mps: float = 1.5
    air_speed_mps: float = 5.0
    ground_accel_mps2: float = 2.0
    air_accel_mps2: float = 4.0
    vertical_speed_mps: float = 2.0
    vertical_accel_mps2: float = 3.0
    cruise_altitude_m: float = 3.0
    footprint_m: float = 0.15
    energy_capacity_j: float = 5000.0
    energy_reserve_j: float = 50.0
    ground_power_w: float = 25.0
    air_power_w: float = 180.0
    transition_power_w: float = 210.0
    ground_speed_noise: float = 0.1
    transition_failure_probability: float = 0.02
    integration_step_s: float = 0.1
    energy_model_id: str = "fast-phase-power-v1"


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    seeds: Seeds
    layout: Layout
    hazard: HazardSpec
    forecast: ForecastSpec
    mission: MissionSpec
    robot: RobotParams = RobotParams()
    backend_id: str = "fast-integrated-v1"
    config_version: str = "phase1-dev-v1"

    def __post_init__(self):
        l, h, f, r = self.layout, self.hazard, self.forecast, self.robot
        positives = (l.width_m, l.height_m, l.cell_m, h.tick_s, f.horizon_s,
                     f.sample_step_s, f.issue_period_s, r.ground_speed_mps, r.air_speed_mps,
                     r.ground_accel_mps2, r.air_accel_mps2, r.vertical_speed_mps,
                     r.vertical_accel_mps2, r.cruise_altitude_m, r.footprint_m,
                     r.energy_capacity_j, r.ground_power_w, r.air_power_w,
                     r.transition_power_w, r.integration_step_s)
        if not all(math.isfinite(v) and v > 0 for v in positives):
            raise ValueError("Scenario dimensions, rates and physical parameters must be positive")
        bounded = (h.fire_growth_noise, h.ground_fire_limit, h.air_fire_limit,
                   h.air_smoke_limit, h.landing_fire_limit, f.perception_noise,
                   f.growth_bias_scale, f.collapse_limit, r.ground_speed_noise,
                   r.transition_failure_probability)
        if not all(math.isfinite(v) and 0 <= v <= 1 for v in bounded):
            raise ValueError("Probabilities/noise/thresholds outside [0,1]")
        if r.energy_reserve_j < 0 or r.energy_reserve_j >= r.energy_capacity_j:
            raise ValueError("Energy reserve must be below capacity")
        if f.horizon_s < f.sample_step_s or abs(f.horizon_s / f.sample_step_s - round(f.horizon_s / f.sample_step_s)) > 1e-8:
            raise ValueError("Forecast horizon must contain an integer number of samples")
        if abs(l.width_m / l.cell_m - l.nx) > 1e-8 or abs(l.height_m / l.cell_m - l.ny) > 1e-8:
            raise ValueError("Layout dimensions must align to grid")
        if r.integration_step_s > h.tick_s:
            raise ValueError("Execution step must not skip hazard ticks")
        if h.dust_decay_per_s < 0 or f.uncertainty_per_s < 0:
            raise ValueError("Decay/uncertainty rates cannot be negative")
        for region in h.regions:
            if not (0 <= region.x_min < region.x_max <= l.width_m and
                    0 <= region.y_min < region.y_max <= l.height_m):
                raise ValueError("Hazard region outside layout")
            if (region.fire_active_s < 0 or region.collapse_active_s < 0 or
                region.fire_growth_per_s < 0 or not 0 <= region.collapse_probability_per_tick <= 1 or
                not 0 <= region.collapse_dust <= 1):
                raise ValueError("Invalid hazard process")
        from .geometry import static_feasible
        if not static_feasible(l, self.mission.start, r.footprint_m):
            raise ValueError("Start must be statically feasible")
        if self.backend_id != "fast-integrated-v1":
            raise ValueError("This runtime implements only fast-integrated-v1")


def development_scenario(name: str, seeds: Seeds = Seeds()) -> Scenario:
    """Small development regimes, not a frozen evaluation benchmark."""
    # Independent layout stream: low rubble outside the direct decision corridor.
    rubble_x = 11.0 + 2.0 * uniform(seeds.layout, "layout", "rubble-x")
    layout = Layout(22.0, 10.0, 1.0, (Obstacle(rubble_x, 1.0, rubble_x + 1, 2.0, 1.0),))
    start = Point(2, 5)
    if name == "short_ground":
        return Scenario(name, seeds, layout, HazardSpec(), ForecastSpec(),
                        MissionSpec(start, Point(4, 5), 8))
    if name == "closing_corridor":
        hazard = HazardSpec((HazardRegion(8, 0, 10, 10, collapse_active_s=4.5,
                                         collapse_probability_per_tick=1.0, collapse_dust=0.6),))
        return Scenario(name, seeds, layout, hazard, ForecastSpec(),
                        MissionSpec(start, Point(18, 5), 11))
    if name == "fire_airspace":
        hazard = HazardSpec((HazardRegion(8, 0, 10, 10, fire_growth_per_s=0.6),))
        return Scenario(name, seeds, layout, hazard, ForecastSpec(),
                        MissionSpec(start, Point(18, 5), 20))
    if name == "landing_closes":
        hazard = HazardSpec((HazardRegion(17, 4, 20, 7, fire_active_s=3,
                                         fire_growth_per_s=0.13),))
        return Scenario(name, seeds, layout, hazard, ForecastSpec(),
                        MissionSpec(start, Point(18, 5), 20))
    raise ValueError("Unknown development scenario: " + name)
