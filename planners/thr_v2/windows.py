"""Exact departure windows for the frozen THR-v1 swept occupancy predicate.

Only immutable forecast values are read. Geometry and thresholds are unchanged.
Intervals live on v1's integer-nanosecond departure domain, with the original
floating query index/clamping evaluated when constructing every boundary.
Rare rounding/cache-alias boundary calls delegate to the original evaluator,
preserving its ordered (cell, rounded-time) cache semantics as well.
"""
from bisect import bisect_right
from dataclasses import dataclass, field
import math
import sys
import time
from hybrid_benchmark.contracts import Mode, Point
from hybrid_benchmark.geometry import (footprint_cells, interpolate, static_feasible,
                                       transition_site_feasible)
from planners.thr.model import EPS, ForecastOccupancy, nanoseconds


@dataclass
class WindowWork:
    feasibility_calls: int = 0
    window_hits: int = 0
    window_misses: int = 0
    geometry_point_checks: int = 0
    frame_cell_predicates: int = 0
    cell_mask_hits: int = 0
    cell_mask_misses: int = 0
    point_fallback_calls: int = 0
    forecast_query_calls: int = 0
    boundary_fallbacks: int = 0
    general_fallbacks: int = 0
    uncovered_calls: int = 0
    build_ms: float = 0.0


@dataclass(frozen=True)
class EdgeWindows:
    intervals: tuple[tuple[int, int], ...]
    critical_ticks: frozenset[int]
    starts: tuple[int, ...] = field(init=False)

    def __post_init__(self):
        object.__setattr__(self, "starts", tuple(a for a, _ in self.intervals))

    def contains(self, tick):
        index = bisect_right(self.starts, tick) - 1
        return index >= 0 and tick <= self.intervals[index][1]


def intersect(a, b):
    result, i, j = [], 0, 0
    while i < len(a) and j < len(b):
        low, high = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        if low <= high:
            result.append((low, high))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return tuple(result)


class SafeWindowOccupancy(ForecastOccupancy):
    def __init__(self, observation):
        super().__init__(observation)
        self.work = WindowWork()
        self.windows = {}  # id -> (retained exact edge object, EdgeWindows)
        self.cell_masks = {}
        self.boundaries = {}
        self.size = len(self.forecast.frames)
        self.full_mask = (1 << self.size) - 1
        self.step = self.forecast.valid_times[1] - self.forecast.issue_time
        self.low = math.floor((self.forecast.issue_time - EPS) * 1e9) - 2
        self.high = math.ceil((self.forecast.valid_times[-1] + EPS) * 1e9) + 2

    def _index(self, tick, offset):
        f = self.forecast
        value = min(f.valid_times[-1], max(f.issue_time, tick / 1e9 + offset))
        return min(int((value - f.issue_time) / self.step + 1e-8), self.size - 1)

    def _first(self, index, offset):
        if index <= 0:
            return self.low
        if index >= self.size:
            return self.high + 1
        # Use the formula only as a candidate; verify using EXACT v1 arithmetic.
        candidate = math.ceil((self.forecast.issue_time + self.step * (index - 1e-8) - offset) * 1e9)
        if self.low < candidate <= self.high:
            if self._index(candidate, offset) >= index and self._index(candidate - 1, offset) < index:
                return candidate
        low, high = self.low, self.high + 1
        while low < high:
            middle = (low + high) // 2
            if self._index(middle, offset) >= index:
                high = middle
            else:
                low = middle + 1
        return low

    def _masks(self, cell):
        if cell in self.cell_masks:
            self.work.cell_mask_hits += 1
            return self.cell_masks[cell]
        self.work.cell_mask_misses += 1
        f, masks = self.forecast, [0, 0, 0]
        for k, frame in enumerate(f.frames):
            a, b = frame[cell], f.frames[min(k + 1, self.size - 1)][cell]
            fire, smoke, collapse = max(a.fire, b.fire), max(a.smoke, b.smoke), max(a.collapse_probability, b.collapse_probability)
            flags = (not (fire >= f.ground_fire_limit or collapse >= f.collapse_limit),
                     not (fire >= f.air_fire_limit or smoke >= f.air_smoke_limit),
                     not (fire >= f.landing_fire_limit or collapse >= f.collapse_limit))
            for tag, allowed in enumerate(flags):
                masks[tag] |= int(allowed) << k
            self.work.frame_cell_predicates += 3
        # Any mode's change can expose a v1 shared-cell-cache rounding alias.
        changes = 0
        for mask in masks:
            changes |= (mask ^ (mask << 1)) & self.full_mask & ~1
        critical = []
        while changes:
            bit = changes & -changes
            index = bit.bit_length() - 1
            if index not in self.boundaries:
                self.boundaries[index] = self._first(index, 0.0)
            boundary = self.boundaries[index]
            critical.extend(range(boundary - 2, boundary + 3))
            changes ^= bit
        result = (*masks, tuple(critical))
        self.cell_masks[cell] = result
        return result

    def _intervals(self, mask, offset):
        if mask == self.full_mask:
            return ((self.low, self.high),)
        result = []
        while mask:
            start = (mask & -mask).bit_length() - 1
            shifted = mask >> start
            length = (shifted ^ (shifted + 1)).bit_length() - 1
            low, high = self._first(start, offset), self._first(start + length, offset) - 1
            if low <= high:
                result.append((low, high))
            mask &= ~(((1 << length) - 1) << start)
        return tuple(result)

    def _build(self, edge):
        f, radius = self.forecast, self.observation.backend_capabilities.footprint_m
        spatial_step = min(f.layout.cell_m / 8, radius / 2)
        groups, geometry = {}, True
        for a, b in zip(edge.occupancy, edge.occupancy[1:]):
            count = max(1, math.ceil(a.point.distance(b.point) / spatial_step))
            for i in range(count + 1):
                p = interpolate(a.point, b.point, i / count)
                self.work.geometry_point_checks += 1
                geometry &= static_feasible(f.layout, p, radius)
                cells = footprint_cells(f.layout, p, radius)
                tag = 1 if edge.site_check or edge.to_mode == Mode.AIR else 0
                if edge.site_check:
                    ground = Point(p.x, p.y)
                    self.work.geometry_point_checks += 1
                    geometry &= transition_site_feasible(f.layout, ground, radius)
                for offset in (a.offset_s, b.offset_s):
                    group = groups.setdefault(offset, (set(), set(), set()))
                    group[tag].update(cells)
                    if edge.site_check:
                        group[2].update(cells)
        intervals, critical = ((self.low, self.high),), set()
        # Include every group's critical cache keys even if an earlier constraint
        # already empties the safe set; a v1 early rejection can still fill cache.
        for offset, requirements in groups.items():
            mask = self.full_mask
            for tag, cells in enumerate(requirements):
                for cell in cells:
                    masks = self._masks(cell)
                    mask &= masks[tag]
                    critical.update(t - nanoseconds(offset) for t in masks[3])
            if intervals:
                intervals = intersect(intervals, self._intervals(mask, offset))
        return EdgeWindows(intervals if geometry else (), frozenset(critical))

    def _point(self, *args):
        self.work.point_fallback_calls += 1
        before = len(self._cache)
        try:
            return super()._point(*args)
        finally:
            self.work.forecast_query_calls += len(self._cache) - before

    def feasible(self, edge, departure):
        self.work.feasibility_calls += 1
        f = self.forecast
        if departure < f.issue_time - EPS or departure + edge.duration_s > f.valid_times[-1] + EPS:
            self.work.uncovered_calls += 1
            return None
        tick = nanoseconds(departure)
        # Outside v1's representable nanosecond domain, retain the original
        # evaluator rather than silently round or alter precision.
        if (departure != tick / 1e9 or math.ulp(max(abs(f.valid_times[-1]), abs(departure) + edge.duration_s)) * 1e9 >= .01 or
            any(o.offset_s != nanoseconds(o.offset_s) / 1e9 for o in edge.occupancy)):
            self.work.general_fallbacks += 1
            return super().feasible(edge, departure)
        key = id(edge)
        if key not in self.windows:
            self.work.window_misses += 1
            started = time.perf_counter()
            try:
                window = self._build(edge)
                self.windows[key] = (edge, window)  # publish only a complete build
            finally:
                self.work.build_ms += (time.perf_counter() - started) * 1000
        else:
            self.work.window_hits += 1
            retained, window = self.windows[key]
            assert retained is edge
        if tick in window.critical_ticks:
            self.work.boundary_fallbacks += 1
            return super().feasible(edge, departure)
        return window.contains(tick)

    def retained_cache_bytes(self):
        """Post-solve diagnostic sizeof, excluding shared forecast/motion inputs."""
        seen = set()
        def size(value):
            if id(value) in seen:
                return 0
            seen.add(id(value))
            n = sys.getsizeof(value)
            if isinstance(value, dict):
                return n + sum(size(k) + size(v) for k, v in value.items())
            if isinstance(value, (tuple, list, set, frozenset)):
                return n + sum(size(v) for v in value)
            if isinstance(value, EdgeWindows):
                return n + size(vars(value))
            return n
        return size((self.cell_masks, self.boundaries, self._cache,
                     {key: window for key, (_, window) in self.windows.items()}))
