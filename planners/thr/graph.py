"""Small immutable route graphs. Positions use the public episode map frame."""
from dataclasses import dataclass
import math
from hybrid_benchmark.contracts import Mode, Point


@dataclass(frozen=True, slots=True)
class RouteVertex:
    name: str
    point: Point


@dataclass(frozen=True, slots=True)
class RouteArc:
    name: str
    source: str
    target: str
    modes: tuple[Mode, ...] = (Mode.GROUND, Mode.AIR)


@dataclass(frozen=True, slots=True)
class RouteGraph:
    vertices: tuple[RouteVertex, ...]
    arcs: tuple[RouteArc, ...]
    goal: str
    frame: str = "episode_map_m"

    def __post_init__(self):
        if not isinstance(self.vertices, tuple) or not isinstance(self.arcs, tuple):
            raise ValueError("Route graph storage must be immutable")
        names = {v.name for v in self.vertices}
        if len(names) != len(self.vertices) or self.goal not in names:
            raise ValueError("Graph vertex names/goal must be unambiguous")
        if len({a.name for a in self.arcs}) != len(self.arcs):
            raise ValueError("Arc names must be unique")
        for arc in self.arcs:
            if arc.source not in names or arc.target not in names or arc.source == arc.target:
                raise ValueError("Invalid route arc endpoints")
            if self.point(arc.source).distance(self.point(arc.target)) <= 1e-8:
                raise ValueError("Traversal arcs need positive length")
            if not isinstance(arc.modes, tuple) or any(m not in (Mode.GROUND, Mode.AIR) for m in arc.modes):
                raise ValueError("Invalid arc modes")
        if any(v.point.z != 0 for v in self.vertices):
            raise ValueError("Graph vertices store ground projections")

    def point(self, name: str) -> Point:
        return next(v.point for v in self.vertices if v.name == name)

    def anchor(self, pose: Point) -> tuple["RouteGraph", str | None]:
        """Re-anchor a partial macro on its geometric arc without free shortcuts."""
        p = Point(pose.x, pose.y)
        for vertex in self.vertices:
            if p.distance(vertex.point) <= 1e-8:
                return self, vertex.name
        arcs = []
        for arc in self.arcs:
            a, b = self.point(arc.source), self.point(arc.target)
            if abs(a.distance(p) + p.distance(b) - a.distance(b)) <= 1e-6:
                for target in (arc.source, arc.target):
                    arcs.append(RouteArc("anchor-" + arc.name + "-" + target, "@current", target, arc.modes))
        if not arcs:
            return self, None
        return RouteGraph(self.vertices + (RouteVertex("@current", p),), self.arcs + tuple(arcs),
                          self.goal, self.frame), "@current"
