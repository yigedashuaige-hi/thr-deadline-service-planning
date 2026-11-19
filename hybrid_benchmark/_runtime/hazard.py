"""Current realized hazard only. No function accepts a future truth query time."""
from dataclasses import dataclass
from ..contracts import Layout, Point
from ..geometry import footprint_cells, static_feasible, transition_site_feasible
from ..randomness import uniform


@dataclass(frozen=True, slots=True)
class RealizedCell:
    fire: float = 0.0
    smoke: float = 0.0
    collapsed: bool = False
    dust: float = 0.0


class CurrentHazard:
    def __init__(self, layout: Layout, spec, seed: int):
        self._layout, self._spec, self._seed = layout, spec, seed
        self._tick = 0
        # Trusted conditional rollouts can resample only not-yet-advanced ticks.
        self._future_replicate: int | None = None
        self._cells = tuple(RealizedCell() for _ in range(layout.nx * layout.ny))

    def _draw(self, *key) -> float:
        if self._future_replicate is not None:
            key += ("replicate", self._future_replicate)
        return uniform(self._seed, "hazard", *key)

    def advance(self, episode_time: float) -> None:
        """Only the trusted clock owner calls this, after advancing episode time."""
        target = int(episode_time / self._spec.tick_s + 1e-8)
        if target < self._tick:
            raise ValueError("Hazard cannot rewind without restore")
        while self._tick < target:
            self._tick += 1
            now = self._tick * self._spec.tick_s
            cells = []
            for index, old in enumerate(self._cells):
                x = (index % self._layout.nx + 0.5) * self._layout.cell_m
                y = (index // self._layout.nx + 0.5) * self._layout.cell_m
                fire, collapsed = old.fire, old.collapsed
                dust = max(0.0, old.dust - self._spec.dust_decay_per_s * self._spec.tick_s)
                for ri, region in enumerate(self._spec.regions):
                    if not region.contains(x, y):
                        continue
                    if now >= region.fire_active_s:
                        noise = 1 + self._spec.fire_growth_noise * (2 * self._draw(
                            "fire", ri, index, self._tick) - 1)
                        fire = min(1.0, fire + region.fire_growth_per_s * self._spec.tick_s * noise)
                    if not collapsed and now >= region.collapse_active_s:
                        if self._draw("collapse", ri, index, self._tick) < region.collapse_probability_per_tick:
                            collapsed, dust = True, max(dust, region.collapse_dust)
                cells.append(RealizedCell(fire, min(1.0, max(0.85 * fire, dust)), collapsed, dust))
            self._cells = tuple(cells)

    def current_cells(self) -> tuple[RealizedCell, ...]:
        """Execution/observation producer only; callers receive current values."""
        return self._cells

    def check_current(self, point: Point, radius: float, mode, site: bool = False) -> tuple[bool, str | None, float]:
        from ..contracts import Mode
        if not static_feasible(self._layout, point, radius):
            return False, "static_obstacle_or_bounds", 0.0
        if site and not transition_site_feasible(self._layout, point, radius):
            return False, "outside_transition_site", 0.0
        exposure = 0.0
        for index in footprint_cells(self._layout, point, radius):
            cell = self._cells[index]
            exposure = max(exposure, cell.fire + cell.smoke)
            if site or mode == Mode.GROUND:
                if cell.collapsed:
                    return False, "collapsed_site" if site else "collapsed_route", exposure
                limit = self._spec.landing_fire_limit if site else self._spec.ground_fire_limit
                if cell.fire >= limit:
                    return False, "fire_at_site" if site else "ground_fire", exposure
            else:
                if cell.fire >= self._spec.air_fire_limit:
                    return False, "air_fire", exposure
                if cell.smoke >= self._spec.air_smoke_limit:
                    return False, "air_smoke", exposure
        return True, None, exposure
