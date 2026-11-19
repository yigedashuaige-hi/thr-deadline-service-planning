"""Pure geometry shared by prediction and execution; no simulator data."""
import math
from .contracts import Point, Layout


def motion_duration(distance: float, max_speed: float, acceleration: float) -> float:
    """Rest-to-rest triangular/trapezoidal speed profile."""
    peak = min(max_speed, math.sqrt(distance * acceleration))
    return 0.0 if peak == 0 else distance / peak + peak / acceleration


def motion_at(time: float, distance: float, max_speed: float, acceleration: float):
    peak = min(max_speed, math.sqrt(distance * acceleration))
    total = motion_duration(distance, max_speed, acceleration)
    ramp = peak / acceleration
    if time >= total - 1e-10:
        return distance, 0.0
    if time < ramp:
        return 0.5 * acceleration * time * time, acceleration * time
    if time > total - ramp:
        remaining = total - time
        return distance - 0.5 * acceleration * remaining * remaining, acceleration * remaining
    return 0.5 * peak * ramp + peak * (time - ramp), peak


def interpolate(a: Point, b: Point, fraction: float) -> Point:
    return Point(a.x + (b.x - a.x) * fraction, a.y + (b.y - a.y) * fraction,
                 a.z + (b.z - a.z) * fraction)


def footprint_points(point: Point, radius: float) -> tuple[Point, ...]:
    return (point,) + tuple(Point(point.x + radius * math.cos(k * math.pi / 4),
                                point.y + radius * math.sin(k * math.pi / 4), point.z)
                            for k in range(8))


def footprint_cells(layout: Layout, point: Point, radius: float) -> tuple[int, ...]:
    """All grid cells intersecting a horizontal circular footprint."""
    cells = []
    c = layout.cell_m
    for y in range(max(0, int(math.floor((point.y - radius) / c))),
                   min(layout.ny - 1, int(math.floor((point.y + radius) / c))) + 1):
        for x in range(max(0, int(math.floor((point.x - radius) / c))),
                       min(layout.nx - 1, int(math.floor((point.x + radius) / c))) + 1):
            dx = max(x * c - point.x, 0, point.x - (x + 1) * c)
            dy = max(y * c - point.y, 0, point.y - (y + 1) * c)
            if dx * dx + dy * dy <= radius * radius + 1e-12:
                cells.append(y * layout.nx + x)
    return tuple(cells)


def static_feasible(layout: Layout, point: Point, radius: float) -> bool:
    if (point.x - radius < 0 or point.x + radius >= layout.width_m or
        point.y - radius < 0 or point.y + radius >= layout.height_m or point.z < 0):
        return False
    for o in layout.obstacles:
        dx = max(o.x_min - point.x, 0, point.x - o.x_max)
        dy = max(o.y_min - point.y, 0, point.y - o.y_max)
        if dx * dx + dy * dy <= radius * radius and point.z <= o.height_m + radius:
            return False
    return True


def transition_site_feasible(layout: Layout, point: Point, radius: float) -> bool:
    """Entire projected footprint must fit a public site; no hazard input."""
    p = Point(point.x, point.y)
    return static_feasible(layout, p, radius) and (
        not layout.transition_sites or any(
            p.distance(site.center) + radius <= site.radius_m + 1e-10
            for site in layout.transition_sites))


def occupancy_samples(route: tuple[Point, ...], start: float, end: float,
                      spatial_step: float, time_step: float):
    lengths = tuple(a.distance(b) for a, b in zip(route, route[1:]))
    total = sum(lengths)
    count = max(1, math.ceil(total / spatial_step), math.ceil((end - start) / time_step))
    for i in range(count + 1):
        distance = total * i / count
        point = route[-1]
        for a, b, length in zip(route, route[1:], lengths):
            if length > 0 and distance <= length:
                point = interpolate(a, b, distance / length)
                break
            distance -= length
        yield point, start + (end - start) * i / count
