"""E1 regional processes and public forecast. Truth never supplies future queries.

Four levels describe finite hazard severity, not CFD or structural mechanics.
Region/cycle noise is shared spatially; fire fronts traverse cells then subside
under a declared suppression/fuel-exhaustion calendar. Road/pad/airspace closures
have explicit separate channels. Permanent collapse never recovers.
"""
from dataclasses import dataclass, replace, asdict
import hashlib, json, math
from hybrid_benchmark.scenario import HazardRegion, HazardSpec, ForecastSpec
from hybrid_benchmark.contracts import HazardEstimate, ForecastSnapshot, Point, Mode
from hybrid_benchmark._runtime.hazard import CurrentHazard, RealizedCell
from hybrid_benchmark._runtime.backend import FastBackend
from hybrid_benchmark.phase8c_cc_fast import ChargedBackend
from hybrid_benchmark.randomness import uniform
from hybrid_benchmark.geometry import footprint_cells, static_feasible, transition_site_feasible
from types import FunctionType

LEVELS = (0., .2, .6, 1.)

@dataclass(frozen=True, slots=True)
class Region(HazardRegion):
    role: str = 'fire'
    onset_s: float = 3.
    period_s: float = 14.
    active_s: float = 6.
    front_speed: float = 1.5
    intensity: float = 1.
    collapse_s: float = 1e9
    collapse_chance: float = 0.

@dataclass(frozen=True, slots=True)
class Spec(HazardSpec):
    model_version: str = 'e1-regional-current-v1'

@dataclass(frozen=True, slots=True)
class Prediction(ForecastSpec):
    model_version: str = 'e1-public-regional-forecast-v1'
    timing_bias_s: float = .3
    attenuation: float = 1.
    regime: str = 'default'

@dataclass(frozen=True, slots=True)
class Cell(RealizedCell):
    road_closed: bool = False
    airspace_closed: bool = False
    site_closed: bool = False

@dataclass(frozen=True, slots=True)
class Estimate(HazardEstimate):
    road_probability: float = 0.
    airspace_probability: float = 0.
    site_probability: float = 0.

@dataclass(frozen=True, slots=True)
class Snapshot(ForecastSnapshot):
    def query(self, point, time):
        if not self.valid_times[0] <= time <= self.valid_times[-1]:
            raise ValueError('Forecast query outside issued validity window')
        if not (0 <= point.x < self.layout.width_m and 0 <= point.y < self.layout.height_m):
            raise ValueError('Forecast query outside layout')
        i = min(int((time-self.issue_time)/(self.valid_times[1]-self.valid_times[0])+1e-8), len(self.frames)-1)
        c = int(point.y/self.layout.cell_m)*self.layout.nx+int(point.x/self.layout.cell_m)
        a,b = self.frames[i][c],self.frames[min(i+1,len(self.frames)-1)][c]
        return Estimate(*(max(getattr(a,k),getattr(b,k)) for k in Estimate.__dataclass_fields__))


    def feasible(self,route,start_time,end_time,mode,footprint_m=.15,landing=False):
        from hybrid_benchmark.geometry import occupancy_samples
        from .occupancy import allowed
        if not route or end_time<start_time or footprint_m<=0:raise ValueError('Invalid occupancy request')
        if start_time<self.issue_time or end_time>self.valid_times[-1]:return False
        for p,t in occupancy_samples(route,start_time,end_time,min(self.layout.cell_m/4,footprint_m/2),.1):
            if not static_feasible(self.layout,p,footprint_m):return False
            if landing and not transition_site_feasible(self.layout,p,footprint_m):return False
            for cell in footprint_cells(self.layout,p,footprint_m):
                center=Point((cell%self.layout.nx+.5)*self.layout.cell_m,(cell//self.layout.nx+.5)*self.layout.cell_m,p.z)
                if not allowed(self.query(center,t),self,mode,landing):return False
        return True


def severity(region, x, time, onset_shift=0.):
    """Piecewise 0→1→3→2→0 cycle; propagation delay is shared front distance/speed."""
    local=time-region.onset_s-onset_shift-(x-region.x_min)/region.front_speed
    if local < 0:return 0
    phase=local % region.period_s
    if phase >= region.active_s:return 0
    return 1 if phase < .2*region.active_s else 3 if phase < .65*region.active_s else 2


def active_cells(layout, regions):
    result={}
    for i in range(layout.nx*layout.ny):
        x=(i%layout.nx+.5)*layout.cell_m;y=(i//layout.nx+.5)*layout.cell_m
        rs=tuple((j,r) for j,r in enumerate(regions) if r.contains(x,y))
        if rs:result[i]=(x,y,rs)
    return result


def values(role, level, intensity):
    a=LEVELS[level]*intensity
    return (a if role in ('fire','compound') else 0.,
            a if role in ('smoke','compound') else .65*a if role=='fire' else 0.,
            level>=2 and role in ('road','compound'),
            level==3 and role=='airspace',
            level>=2 and role in ('pad','compound'))


class Hazard(CurrentHazard):
    def __init__(self, layout, spec, seed):
        super().__init__(layout,spec,seed)
        self._cells=(Cell(),)*len(self._cells)
        self._active=active_cells(layout,spec.regions)
        self._events=[]
    def advance(self, episode_time):
        target=int(episode_time/self._spec.tick_s+1e-8)
        if target<self._tick:raise ValueError('Hazard cannot rewind')
        while self._tick<target:
            self._tick+=1;now=self._tick*self._spec.tick_s
            new=list(self._cells)
            for i,(x,y,regions) in self._active.items():
                fire=smoke=0.;road=air=site=False;collapsed=self._cells[i].collapsed
                for j,r in regions:
                    local=now-r.onset_s-(x-r.x_min)/r.front_speed
                    cycle=max(0,int(local/r.period_s))
                    # One regional/cycle multiplier, shared by every affected cell.
                    intensity=r.intensity*(.94+.12*self._draw('regional',j,cycle))
                    f,s,g,a,p=values(r.role,severity(r,x,now),intensity)
                    fire=max(fire,min(1.,f));smoke=max(smoke,min(1.,s));road|=g;air|=a;site|=p
                    if now>=r.collapse_s and self._draw('permanent-collapse',j,0)<r.collapse_chance:
                        # Permanent construction failure on a narrow structural strip.
                        collapsed=True
                cell=Cell(fire,smoke,collapsed,0.,road,air,site)
                if cell!=self._cells[i]:
                    self._events.append((self._tick,i,cell.fire,cell.smoke,cell.road_closed,cell.airspace_closed,cell.site_closed,cell.collapsed))
                new[i]=cell
            self._cells=tuple(new)
    def check_current(self, point, radius, mode, site=False):
        ok,reason,exposure=super().check_current(point,radius,mode,site)
        if not ok:return ok,reason,exposure
        for i in footprint_cells(self._layout,point,radius):
            c=self._cells[i]
            if site and c.site_closed:return False,'temporary_site_closure',exposure
            if (site or mode==Mode.GROUND) and c.road_closed:return False,'temporary_road_closure',exposure
            if mode!=Mode.GROUND and c.airspace_closed:return False,'temporary_airspace_closure',exposure
        return True,None,exposure


def issue(observed, time, layout, spec, prediction, seed):
    """Current measured values + public calendar prior. No truth seed/object/callback."""
    times=tuple(round(time+k*prediction.sample_step_s,9) for k in range(round(prediction.horizon_s/prediction.sample_step_s)+1))
    active=active_cells(layout,spec.regions)
    measured={}
    for i,(_,_,rs) in active.items():
        c=observed[i]
        noise=prediction.perception_noise*(2*uniform(seed,'e1-observation',time,i)-1)
        measured[i]=(max(0.,min(1.,c.fire+noise)),max(0.,min(1.,c.smoke+noise)),float(c.collapsed),float(c.road_closed),float(c.airspace_closed),float(c.site_closed))
    # Reuse identical immutable background values in every full-grid frame.
    background=Estimate(0.,0.,0.,prediction.perception_noise)
    frames=[]
    for future in times:
        lead=future-time
        frame=[background]*(layout.nx*layout.ny)
        for i,(x,y,regions) in active.items():
            obs=measured[i];fire=smoke=0.;road=air=site=0.;collapse=obs[2]
            for j,r in regions:
                bias=prediction.timing_bias_s*(2*uniform(seed,'e1-issued-timing',time,j)-1)
                level=severity(r,x,future,bias)
                f,s,g,a,p=values(r.role,level,r.intensity*prediction.attenuation)
                fire=max(fire,f);smoke=max(smoke,s);road=max(road,float(g));air=max(air,float(a));site=max(site,float(p))
                if future>=r.collapse_s:collapse=max(collapse,r.collapse_chance)
            # Decaying current innovation; a calendar forecast is revised on each issue.
            decay=math.exp(-lead/2.)
            prior_now=[0.]*5
            for j,r in regions:
                vv=values(r.role,severity(r,x,time,prediction.timing_bias_s*(2*uniform(seed,'e1-issued-timing',time,j)-1)),r.intensity*prediction.attenuation)
                prior_now=[max(a,float(b)) for a,b in zip(prior_now,vv)]
            predicted=[fire,smoke,road,air,site]
            current=[obs[0],obs[1],obs[3],obs[4],obs[5]]
            predicted=[max(0.,min(1.,v+(o-p)*decay)) for v,o,p in zip(predicted,current,prior_now)]
            # Actual observed permanent collapse is retained forever.
            frame[i]=Estimate(predicted[0],predicted[1],collapse,min(1.,prediction.perception_noise+lead*prediction.uncertainty_per_s),*predicted[2:])
        frames.append(tuple(frame))
    frames=tuple(frames)
    # Complete public content binds the version; no private truth seed in id.
    digest=hashlib.sha256(json.dumps([time,asdict(layout),sorted(active),asdict(spec),prediction.regime,asdict(prediction),
        [[asdict(fr[i]) for i in sorted(active)] for fr in frames]],sort_keys=True,separators=(',',':')).encode()).hexdigest()[:20]
    return Snapshot('e1-'+digest,time,times,layout,frames,prediction.model_version,
                    ('e1-observed-'+str(time),),spec.ground_fire_limit,spec.air_fire_limit,
                    spec.air_smoke_limit,spec.landing_fire_limit,prediction.collapse_limit)


class Backend(ChargedBackend):
    """Unchanged charged-clock execution/energy/service, E1 environment only."""
    def _issue(self):
        s=self._scenario
        return issue(self._hazard.current_cells(),self._state.sim_time,s.layout,s.hazard,s.forecast,s.seeds.forecast_perception)

# Same initializer code object, isolated globals; original runtime is not patched.
_namespace=dict(FastBackend.__init__.__globals__,CurrentHazard=Hazard)
Backend.__init__=FunctionType(FastBackend.__init__.__code__,_namespace,FastBackend.__init__.__name__,FastBackend.__init__.__defaults__)
