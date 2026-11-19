"""Public DDR reference transfer tube; immutable geometry, never feedback/truth.

Bounds are frozen from development only. They are a validation candidate, not
a mathematical stability proof of the NMPC/contact plant.
"""
from dataclasses import dataclass
import math
from .contracts import Point
from .nominal_ground import ground_trace, GroundLimits, NominalExecutionTrace

MODEL_ID = 'hf-ddr-ground-envelope-v1'

def rectangle_support(rect,layout=None,footprint_m=.26):
    x0,x1,y0,y1=rect
    points=[Point(x0,y0),Point(x1,y0),Point(x1,y1),Point(x0,y1),Point(x0,y0)]
    def anchor(x,y):return Point(min(x1,max(x0,x)),min(y1,max(y0,y)))
    if layout is not None:
        c=layout.cell_m;r=footprint_m
        for iy in range(max(0,math.floor((y0-r)/c)),min(layout.ny-1,math.floor((y1+r)/c))+1):
            for ix in range(max(0,math.floor((x0-r)/c)),min(layout.nx-1,math.floor((x1+r)/c))+1):
                points.append(anchor((ix+.5)*c,(iy+.5)*c))
        for o in layout.obstacles:points.append(anchor((o.x_min+o.x_max)/2,(o.y_min+o.y_max)/2))
    return tuple(dict.fromkeys(points))

def stationary_occupancy(point,duration,layout,footprint_m=.26,spatial_m=.08):
    points=rectangle_support((point.x-spatial_m,point.x+spatial_m,point.y-spatial_m,point.y+spatial_m),layout,footprint_m)
    return tuple((t,p) for t in (0.,duration) for p in points)

@dataclass(frozen=True, slots=True)
class GroundExecutionEnvelope:
    trace: NominalExecutionTrace
    temporal_s: float = .27
    spatial_m: float = .08
    step_s: float = .02
    model_id: str = MODEL_ID

    @property
    def duration_s(self): return round(self.trace.duration_s+self.temporal_s, 9)

    def rectangle(self, t0, t1):
        lo=max(0.,t0-self.temporal_s);hi=min(self.trace.duration_s,t1+self.temporal_s)
        lo=min(lo,self.trace.duration_s)
        points=[self.trace.at(lo).point,self.trace.at(hi).point]
        points += [s.point for s in self.trace.samples if lo<s.offset_s<hi]
        r=self.spatial_m
        return (min(p.x for p in points)-r,max(p.x for p in points)+r,
                min(p.y for p in points)-r,max(p.y for p in points)+r)

    def slabs(self):
        for k in range(math.ceil(self.duration_s/self.step_s)):
            a=round(k*self.step_s,9);b=min(self.duration_s,round((k+1)*self.step_s,9))
            yield a,b,self.rectangle(a,b)

    def contains_xy(self, elapsed, point):
        if elapsed<0 or elapsed>self.duration_s+1e-9:return False
        a=min(math.floor((elapsed+1e-10)/self.step_s)*self.step_s,self.duration_s-1e-9)
        x0,x1,y0,y1=self.rectangle(a,min(self.duration_s,a+self.step_s))
        return x0-1e-9<=point.x<=x1+1e-9 and y0-1e-9<=point.y<=y1+1e-9

    def occupancy(self, layout=None, footprint_m=.26):
        """Same slab tube at BOTH tick endpoints, consumed by existing evaluators.

        Grid anchors ensure every cell intersecting any footprint centered in
        the rectangle is checked. Obstacle anchors do the same for public
        rectangles. No risk threshold or evaluator discretization is changed.
        """
        result=[]
        for a,b,rect in self.slabs():
            # Every adjacent support sweep remains inside this convex tube.
            unique=rectangle_support(rect,layout,footprint_m)
            result.extend((t,p) for t in (a,b) for p in unique)
        return tuple(result)

def ground_envelope(route, entry_heading, limits=None):
    limits=limits or GroundLimits()
    return GroundExecutionEnvelope(ground_trace(route,entry_heading,limits),step_s=limits.step_s)
