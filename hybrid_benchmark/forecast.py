"""Forecast producer consumes current observation values and public model priors.

It never imports CurrentHazard, receives its instance, seed, or a truth callback.
"""
from dataclasses import asdict, dataclass
import hashlib
import json
from .contracts import ForecastSnapshot, HazardEstimate, Layout
from .randomness import uniform


@dataclass(frozen=True, slots=True)
class CurrentObservation:
    observation_id: str
    sim_time: float
    cells: tuple[HazardEstimate, ...]


def observe_current(cells, time: float, seed: int, noise: float) -> CurrentObservation:
    """Trusted issuer passes current values, never the simulator object."""
    observed = []
    for index, cell in enumerate(cells):
        def measured(value, field):
            perturbation = noise * (2 * uniform(seed, "forecast-perception", "observe", time, index, field) - 1)
            return min(1.0, max(0.0, value + perturbation))
        observed.append(HazardEstimate(measured(cell.fire, "fire"), measured(cell.smoke, "smoke"),
                                       measured(float(cell.collapsed), "collapse"), noise))
    return CurrentObservation("obs-" + str(time), time, tuple(observed))


def issue_forecast(observation: CurrentObservation, layout: Layout, hazard_prior,
                   model, forecast_seed: int) -> ForecastSnapshot:
    """Materialize predictions once; all future queries read these frozen arrays."""
    times = tuple(round(observation.sim_time + k * model.sample_step_s, 9)
                  for k in range(round(model.horizon_s / model.sample_step_s) + 1))
    frames = []
    for time in times:
        lead = time - observation.sim_time
        estimates = []
        for index, observed in enumerate(observation.cells):
            x = (index % layout.nx + 0.5) * layout.cell_m
            y = (index // layout.nx + 0.5) * layout.cell_m
            fire, collapse = observed.fire, observed.collapse_probability
            predicted_dust = 0.0
            for ri, region in enumerate(hazard_prior.regions):
                if not region.contains(x, y):
                    continue
                bias = 1 + model.growth_bias_scale * (2 * uniform(
                    forecast_seed, "forecast-perception", "growth", observation.sim_time, ri, index) - 1)
                growth_time = max(0.0, time - max(observation.sim_time, region.fire_active_s))
                fire = min(1.0, fire + region.fire_growth_per_s * growth_time * bias)
                if region.collapse_probability_per_tick > 0:
                    future_ticks = max(0, int((time - max(observation.sim_time, region.collapse_active_s)) / hazard_prior.tick_s + 1e-8) + (1 if time >= region.collapse_active_s and observation.sim_time < region.collapse_active_s else 0))
                    new_probability = 1 - (1 - region.collapse_probability_per_tick) ** future_ticks
                    collapse = 1 - (1 - collapse) * (1 - new_probability)
                    predicted_dust = region.collapse_dust * new_probability
            uncertainty = min(1.0, observed.uncertainty + lead * model.uncertainty_per_s)
            # Conservative persistence: no future realization is consulted for decay.
            smoke = min(1.0, max(observed.smoke, 0.85 * fire, predicted_dust))
            estimates.append(HazardEstimate(fire, smoke, collapse, uncertainty))
        frames.append(tuple(estimates))
    digest = hashlib.sha256(json.dumps([
        observation.sim_time, times, model.model_version, asdict(layout),
        (hazard_prior.ground_fire_limit, hazard_prior.air_fire_limit, hazard_prior.air_smoke_limit,
         hazard_prior.landing_fire_limit, model.collapse_limit),
        [[(c.fire, c.smoke, c.collapse_probability, c.uncertainty) for c in f] for f in frames]
    ], separators=(",", ":"), allow_nan=False).encode()).hexdigest()[:16]
    return ForecastSnapshot("forecast-" + digest, observation.sim_time, times, layout,
                            tuple(frames), model.model_version, (observation.observation_id,),
                            hazard_prior.ground_fire_limit, hazard_prior.air_fire_limit,
                            hazard_prior.air_smoke_limit, hazard_prior.landing_fire_limit,
                            model.collapse_limit)
