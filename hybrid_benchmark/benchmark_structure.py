"""Benchmark-analysis-only graph/physics summaries; no planner or hazard input.

The public candidate graph must already pass static-geometry validation. Scalar
shortest distances relax hazards, energy limits and action randomness, retaining
rest-to-rest motion, legal transition sites, final landing and mandatory service.
No policy, witness, forecast or runtime trajectory is constructed or returned.
"""
import argparse
from collections import Counter, deque
import heapq
import math
from .contracts import Mode
from .geometry import motion_duration, transition_site_feasible


def physical_delivery_times(graph, layout, robot, mission):
    """Optimistic hybrid minimum and nominal ground reference, in seconds."""
    start = next(v.name for v in graph.vertices if v.point == mission.start)
    goal = next(v.name for v in graph.vertices if v.point == mission.delivery_target)
    adjacency = {v.name: [] for v in graph.vertices}
    for arc in graph.arcs:
        adjacency[arc.source].append(arc)
    vertical = motion_duration(robot.cruise_altitude_m, robot.vertical_speed_mps,
                               robot.vertical_accel_mps2)

    def distance(allow_air):
        root = (start, Mode.GROUND)
        best, queue = {root: 0.0}, [(0.0, *root)]
        while queue:
            time, vertex, mode = heapq.heappop(queue)
            if time != best[(vertex, mode)]:
                continue
            if vertex == goal and mode == Mode.GROUND:
                return time + mission.delivery_hold_s
            edges = []
            for arc in adjacency[vertex]:
                if mode in arc.modes:
                    speed, accel = ((robot.ground_speed_mps, robot.ground_accel_mps2)
                                    if mode == Mode.GROUND else
                                    (robot.air_speed_mps, robot.air_accel_mps2))
                    duration = motion_duration(graph.point(vertex).distance(graph.point(arc.target)), speed, accel)
                    edges.append((arc.target, mode, duration))
            if allow_air and transition_site_feasible(layout, graph.point(vertex), robot.footprint_m):
                edges.append((vertex, Mode.AIR if mode == Mode.GROUND else Mode.GROUND, vertical))
            for target, next_mode, duration in edges:
                state, arrival = (target, next_mode), time + duration
                if arrival < best.get(state, math.inf):
                    best[state] = arrival
                    heapq.heappush(queue, (arrival, *state))
        return math.inf

    return dict(hybrid_min_s=distance(True), ground_reference_s=distance(False))


def deadline_category(deadline, times):
    """Predeclared geometry labels, never claims about dynamic success rates.

    Loose means at least twice the nominal shortest ground delivery reference;
    sensitivity to this descriptive factor belongs in reporting, not filtering.
    """
    if deadline + 1e-9 < times["hybrid_min_s"]:
        return "structurally_impossible"
    if deadline >= 2 * times["ground_reference_s"]:
        return "trivially_loose_geometry"
    return "informative"


def topology_summary(generated):
    graph = generated.graph
    nodes = tuple(v.name for v in graph.vertices)
    outgoing = {v: [] for v in nodes}
    neighbors = {v: set() for v in nodes}
    incoming = dict.fromkeys(nodes, 0)
    for arc in graph.arcs:
        outgoing[arc.source].append(arc.target)
        incoming[arc.target] += 1
        neighbors[arc.source].add(arc.target)
        neighbors[arc.target].add(arc.source)
    pending = deque(v for v in nodes if incoming[v] == 0)
    paths, processed = dict.fromkeys(nodes, 0), 0
    paths["start"] = 1
    while pending:
        v = pending.popleft()
        processed += 1
        for w in outgoing[v]:
            paths[w] += paths[v]
            incoming[w] -= 1
            if incoming[w] == 0:
                pending.append(w)

    def components(excluded=None):
        remaining, count = set(nodes) - {excluded}, 0
        while remaining:
            count += 1
            queue = [remaining.pop()]
            while queue:
                for w in neighbors[queue.pop()] & remaining:
                    remaining.remove(w)
                    queue.append(w)
        return count

    base_components = components()
    articulations = tuple(v for v in nodes if components(v) > base_components)

    def edge_disjoint(source, target):
        residual = {v: {} for v in nodes}
        for arc in graph.arcs:
            residual[arc.source][arc.target] = residual[arc.source].get(arc.target, 0) + 1
            residual[arc.target].setdefault(arc.source, 0)
        flow = 0
        while True:
            parent, queue = {source: None}, deque([source])
            while queue and target not in parent:
                v = queue.popleft()
                for w, capacity in residual[v].items():
                    if capacity and w not in parent:
                        parent[w] = v
                        queue.append(w)
            if target not in parent:
                return flow
            v = target
            while parent[v] is not None:
                u = parent[v]
                residual[u][v] -= 1
                residual[v][u] += 1
                v = u
            flow += 1

    routes = [set(zip(route, route[1:])) for route in generated.ground_routes]
    overlap = [len(a & b) / len(a | b) for i, a in enumerate(routes) for b in routes[i + 1:]]
    sites = generated.scenario.layout.transition_sites
    distances = [a.center.distance(b.center) for i, a in enumerate(sites) for b in sites[i + 1:]]
    return dict(vertices=len(nodes), arcs=len(graph.arcs),
                branching_vertices=sum(len(outgoing[v]) > 1 for v in nodes),
                max_out_degree=max(map(len, outgoing.values())),
                undirected_cycle_rank=len(graph.arcs) - len(nodes) + base_components,
                directed_acyclic=processed == len(nodes),
                directed_routes=paths[graph.goal] if processed == len(nodes) else None,
                articulation_vertices=articulations,
                end_to_end_edge_disjoint=edge_disjoint("start", "goal"),
                corridor_edge_disjoint=edge_disjoint("fork", "merge"),
                named_route_mean_edge_jaccard=sum(overlap) / len(overlap),
                transition_sites=len(sites),
                transition_pair_distance_min_m=min(distances),
                transition_pair_distance_max_m=max(distances))


def main(argv=None):
    from .benchmark_generator import generate
    from .benchmark_registry import Split, registry
    from .logging import canonical
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default=None)
    args = parser.parse_args(argv)
    for split in Split:
        entries = registry(split, **({"version": args.version} if args.version else {}))
        counts, times_by_topology, ratios, minima, references, deadlines = Counter(), {}, [], [], [], []
        ood_counts = {}
        for entry in entries:
            g = generate(entry)
            s = g.scenario
            times = physical_delivery_times(g.graph, s.layout, s.robot, s.mission)
            category = deadline_category(s.mission.deadline_s, times)
            counts[category] += 1
            if entry.ood_dimension:
                ood_counts.setdefault(entry.ood_dimension, Counter())[category] += 1
            ratios.append(s.mission.deadline_s / times["hybrid_min_s"])
            minima.append(times["hybrid_min_s"])
            references.append(times["ground_reference_s"])
            deadlines.append(s.mission.deadline_s)
            times_by_topology.setdefault((entry.topology, entry.scale), topology_summary(g))
        print(canonical(dict(version=entries[0].version, split=split.value, instances=len(entries), planner_runs=0,
                             deadline_categories=dict(counts), deadline_to_min_range=(min(ratios), max(ratios)),
                             hybrid_min_range_s=(min(minima), max(minima)),
                             ground_reference_range_s=(min(references), max(references)),
                             deadline_range_s=(min(deadlines), max(deadlines)),
                             ood_dimension_categories={k: dict(v) for k, v in ood_counts.items()},
                             representative_topologies={f"{k[0]}-scale{k[1]}": v for k, v in times_by_topology.items()})))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
