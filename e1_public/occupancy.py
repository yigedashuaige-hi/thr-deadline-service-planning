"""Versioned E1 safety predicate and compiler. Frozen E0 code is unchanged.

Compiler differs only in per-frame mode/site masks. Its geometry, exact integer
boundary construction, interval intersection, cache-alias detection and direct
fallback retain the frozen implementation and arithmetic order.
"""
from hybrid_benchmark.contracts import Mode, Point
from hybrid_benchmark.geometry import footprint_cells, static_feasible, transition_site_feasible
from planners.thr.model import ForecastOccupancy, nanoseconds
from planners.thr_v2.windows import SafeWindowOccupancy


def allowed(h,f,mode,site=False):
    if site or mode==Mode.GROUND:
        limit=f.landing_fire_limit if site else f.ground_fire_limit
        if h.fire>=limit or h.collapse_probability>=f.collapse_limit or h.road_probability>=.5:return False
        if site and h.site_probability>=.5:return False
    elif h.fire>=f.air_fire_limit or h.smoke>=f.air_smoke_limit:return False
    # A transition checks the AIR column as well as the landing-site column.
    if mode!=Mode.GROUND and h.airspace_probability>=.5:return False
    return True


class Direct(ForecastOccupancy):
    def __init__(self,observation,static=False):
        super().__init__(observation,static)
        self.calls=self.queries=0
    def _point(self,point,time,mode,site):
        f=self.forecast;r=self.observation.backend_capabilities.footprint_m
        if not static_feasible(f.layout,point,r):return False
        if site and not transition_site_feasible(f.layout,point,r):return False
        for cell in footprint_cells(f.layout,point,r):
            key=(cell,nanoseconds(time) if not self.static else -1)
            if key not in self._cache:
                if self.static:self._cache[key]=f.frames[self._static_index][cell]
                else:
                    center=Point((cell%f.layout.nx+.5)*f.layout.cell_m,(cell//f.layout.nx+.5)*f.layout.cell_m,point.z)
                    self._cache[key]=f.query(center,min(f.valid_times[-1],max(f.issue_time,time)))
                    self.queries+=1
            if not allowed(self._cache[key],f,mode,site):return False
        return True
    def feasible(self,edge,departure):
        self.calls+=1
        return super().feasible(edge,departure)


class Windows(SafeWindowOccupancy):
    def __init__(self,observation):
        super().__init__(observation)
        self.queries=0
    def _point(self,*args):
        self.work.point_fallback_calls+=1
        return Direct._point(self,*args)
    def _masks(self,cell):
        if cell in self.cell_masks:
            self.work.cell_mask_hits+=1
            return self.cell_masks[cell]
        self.work.cell_mask_misses+=1
        f=self.forecast;masks=[0,0,0]
        # Adjacent-frame maxima include ALL E1 channels, matching Snapshot.query.
        from .environment import Estimate
        for k,frame in enumerate(f.frames):
            a,b=frame[cell],f.frames[min(k+1,self.size-1)][cell]
            h=Estimate(*(max(getattr(a,n),getattr(b,n)) for n in Estimate.__dataclass_fields__))
            flags=(allowed(h,f,Mode.GROUND),allowed(h,f,Mode.AIR),allowed(h,f,Mode.GROUND,True))
            for tag,flag in enumerate(flags):masks[tag]|=int(flag)<<k
            self.work.frame_cell_predicates+=3
        changes=0
        for mask in masks:changes|=(mask^(mask<<1))&self.full_mask&~1
        critical=[]
        while changes:
            bit=changes&-changes;index=bit.bit_length()-1
            if index not in self.boundaries:self.boundaries[index]=self._first(index,0.)
            boundary=self.boundaries[index];critical.extend(range(boundary-2,boundary+3));changes^=bit
        result=(*masks,tuple(critical));self.cell_masks[cell]=result
        return result
