"""Method-free generator/geometry checks, safe even for held-out candidates.

No backend, planner, forecast query, oracle, success-rate target or selection.
All registered instances are retained regardless of this report.
"""
import argparse
import math
from .benchmark_generator import generate, mission_deadline
from .benchmark_registry import BENCHMARK_VERSION, BENCHMARK_VERSIONS, Split, registry
from .contracts import Mode, Point
from .geometry import interpolate, motion_duration, static_feasible, transition_site_feasible
from .logging import canonical


def inspect_structure(generated):
    s, graph = generated.scenario, generated.graph
    r = s.robot
    geometry = True
    for arc in graph.arcs:
        a, b = graph.point(arc.source), graph.point(arc.target)
        for mode in arc.modes:
            altitude = 0 if mode == Mode.GROUND else r.cruise_altitude_m
            for k in range(math.ceil(a.distance(b) / .1) + 1):
                count = math.ceil(a.distance(b) / .1)
                p = interpolate(a, b, k / count)
                geometry &= static_feasible(s.layout, Point(p.x, p.y, altitude), r.footprint_m)
    legal_routes = []
    for route in generated.ground_routes:
        legal_routes.append(all(any(a.source == u and a.target == v and Mode.GROUND in a.modes
                                    for a in graph.arcs) for u, v in zip(route, route[1:])))
    short = graph.point(generated.short_pair[0]).distance(graph.point(generated.short_pair[1]))
    long = graph.point(generated.long_pair[0]).distance(graph.point(generated.long_pair[1]))
    vertical = motion_duration(r.cruise_altitude_m, r.vertical_speed_mps, r.vertical_accel_mps2)
    short_ground_upper = motion_duration(short, r.ground_speed_mps * (1 - r.ground_speed_noise), r.ground_accel_mps2)
    short_air = 2 * vertical + motion_duration(short, r.air_speed_mps, r.air_accel_mps2)
    long_ground_lower = motion_duration(long, r.ground_speed_mps, r.ground_accel_mps2)
    flight = motion_duration(long, r.air_speed_mps, r.air_accel_mps2)
    long_air = 2 * vertical + flight
    sites = all(transition_site_feasible(s.layout, graph.point(name), r.footprint_m)
                for name in (*generated.short_pair, *generated.long_pair))
    # These are physical time/energy tradeoffs, not any planner's cost or witness.
    # Every layout has a short ground-favored trip and a long faster-air trip,
    # with air consuming more energy. No instance is filtered by these checks.
    nondominance = (sites and short_ground_upper < short_air and long_air < long_ground_lower and
                   long_ground_lower * r.ground_power_w <
                   2 * vertical * r.transition_power_w + flight * r.air_power_w)
    arrival_reversal = False
    if generated.closure_probe is not None:
        p = generated.closure_probe
        earliest = s.mission.start.distance(p) / r.ground_speed_mps
        arrival_reversal = any(region.contains(p.x, p.y) and
                               0 < region.collapse_active_s < earliest and
                               region.collapse_probability_per_tick == 1 for region in s.hazard.regions)
    cross_modal = (sites and generated.entry.family == "cross_modal" and any(
        region.y_min == 0 and region.y_max == s.layout.height_m and
        region.collapse_probability_per_tick == 1 and region.collapse_dust < s.hazard.air_smoke_limit
        for region in s.hazard.regions))
    return dict(format_and_static_geometry=bool(geometry),
                multiple_connected_ground_routes=all(legal_routes) and len(legal_routes) >= 3,
                legal_ground_and_air_geometry=sites and geometry,
                dynamic_closure_events=any(z.collapse_probability_per_tick > 0 or z.fire_growth_per_s > 0
                                           for z in s.hazard.regions),
                current_safe_arrival_unsafe_opportunity=arrival_reversal,
                cross_modal_physical_opportunity=cross_modal,
                dynamic_landing_and_airspace_generated=generated.landing_probe is not None and generated.airspace_probe is not None,
                method_independent_deadline=s.mission.deadline_s == mission_deadline(generated.entry, s.layout, graph, r),
                geometry_motion_nondominance=nondominance,
                motion_bounds_s=dict(short_ground_upper=short_ground_upper, short_air=short_air,
                                     long_ground_lower=long_ground_lower, long_air=long_air))


def inspect_pool(split=Split.DEVELOPMENT, *, version=BENCHMARK_VERSION):
    entries = registry(split, version=version)
    checks, replay = [], True
    for entry in entries:
        generated = generate(entry)
        replay &= generated == generate(entry)
        checks.append(inspect_structure(generated))
    every = ("format_and_static_geometry", "multiple_connected_ground_routes", "legal_ground_and_air_geometry",
             "method_independent_deadline", "geometry_motion_nondominance")
    exists = ("dynamic_closure_events", "current_safe_arrival_unsafe_opportunity",
              "cross_modal_physical_opportunity", "dynamic_landing_and_airspace_generated")
    return dict(version=version, split=Split(split).value, instances=len(entries), planner_runs=0,
                **{key: all(c[key] for c in checks) for key in every},
                **{key: any(c[key] for c in checks) for key in exists}, generator_replay=replay)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=[s.value for s in Split], default=Split.DEVELOPMENT.value)
    parser.add_argument("--version", choices=BENCHMARK_VERSIONS, default=BENCHMARK_VERSION)
    args = parser.parse_args(argv)
    report = inspect_pool(Split(args.split), version=args.version)
    print(canonical(report))
    return 0 if all(v for v in report.values() if isinstance(v, bool)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
