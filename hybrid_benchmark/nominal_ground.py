"""Public time-indexed nonholonomic Ground reference, shared by all methods.

Immutable geometry/limits only: no callbacks, feedback, hazard, forecast or seed.
Timing and occupancy are projections of this reference, never a fitted scalar.
"""
from dataclasses import dataclass
import math
from .contracts import Point
from .geometry import interpolate,motion_at,motion_duration

MODEL_ID='hf-ground-nominal-trace-v1'
# Fixed control-authority allocation: nominal reference leaves command headroom
# for tracking correction, within the unchanged actuator velocity/accel limits.
REFERENCE_SPEED_FRACTION=.75
REFERENCE_ACCEL_FRACTION=.5

@dataclass(frozen=True,slots=True)
class GroundLimits:
    speed_mps:float=.8
    acceleration_mps2:float=.5
    angular_speed_rps:float=.8
    angular_acceleration_rps2:float=.8
    minimum_curve_radius_m:float=.35
    rest_confirm_s:float=.2
    step_s:float=.02

@dataclass(frozen=True,slots=True)
class ReferenceSample:
    offset_s:float
    point:Point
    yaw_rad:float
    v_mps:float
    omega_rps:float
    phase:str
    waypoint:int

@dataclass(frozen=True,slots=True)
class TracePhase:
    kind:str
    start_s:float
    end_s:float
    waypoint:int
    spatial_role:str
    guard:str

@dataclass(frozen=True,slots=True)
class NominalExecutionTrace:
    route:tuple[Point,...]
    samples:tuple[ReferenceSample,...]
    phases:tuple[TracePhase,...]
    limits:GroundLimits
    model_id:str=MODEL_ID
    @property
    def duration_s(self):return self.samples[-1].offset_s
    def occupancy(self):return tuple((s.offset_s,s.point) for s in self.samples)
    def at(self,time):
        import bisect
        time=max(0.,min(time,self.duration_s))
        index=bisect.bisect_right([s.offset_s for s in self.samples],time)-1
        a=self.samples[index]
        if index==len(self.samples)-1:return a
        b=self.samples[index+1];fraction=(time-a.offset_s)/(b.offset_s-a.offset_s)
        yaw=a.yaw_rad+fraction*math.remainder(b.yaw_rad-a.yaw_rad,2*math.pi)
        return ReferenceSample(time,interpolate(a.point,b.point,fraction),yaw,
            a.v_mps+(b.v_mps-a.v_mps)*fraction,a.omega_rps+(b.omega_rps-a.omega_rps)*fraction,a.phase,a.waypoint)


def _bezier(control,u):
    points=list(control)
    while len(points)>1:points=[interpolate(a,b,u) for a,b in zip(points,points[1:])]
    return points[0]


def _curve(a,corner,b):
    # Quintic control polygon has collinear first/last three controls: curvature
    # tends continuously to zero at both straight/curve joins.
    p1=interpolate(a,corner,.4);p4=interpolate(b,corner,.4)
    control=(a,p1,corner,corner,p4,b)
    result=[]
    first=tuple(Point(5*(y.x-x.x),5*(y.y-x.y)) for x,y in zip(control,control[1:]))
    second=tuple(Point(4*(y.x-x.x),4*(y.y-x.y)) for x,y in zip(first,first[1:]))
    for i in range(401):
        u=i/400;p=_bezier(control,u);d=_bezier(first,u);dd=_bezier(second,u)
        norm=math.hypot(d.x,d.y)
        k=(d.x*dd.y-d.y*dd.x)/max(1e-15,norm**3)
        result.append((p,math.atan2(d.y,d.x),k))
    return result


def ground_trace(route,entry_yaw,limits=GroundLimits(),*,exit_yaw=None):
    route=tuple(Point(p.x,p.y) for p in route)
    if not route or not math.isfinite(entry_yaw):raise ValueError('Finite public pose/yaw required')
    if any(v<=0 for v in (limits.speed_mps,limits.acceleration_mps2,limits.angular_speed_rps,
                          limits.angular_acceleration_rps2,limits.step_s)):raise ValueError('Positive limits required')
    route=tuple(p for i,p in enumerate(route) if i==0 or p.distance(route[i-1])>1e-10)
    samples=[];phases=[];offset=0.;heading=entry_yaw
    def append_phase(kind,duration,waypoint,spatial,guard,evaluate):
        nonlocal offset
        begin=offset;end=round(begin+duration,9)
        count=math.ceil(duration/limits.step_s)
        times=[min(duration,i*limits.step_s) for i in range(count+1)]
        if duration==0:times=[0.]
        for t in times:
            point,yaw,v,w=evaluate(t)
            s=ReferenceSample(round(begin+t,9),point,yaw,v,w,kind,waypoint)
            if samples and s.offset_s==samples[-1].offset_s:samples[-1]=s
            else:samples.append(s)
        phases.append(TracePhase(kind,begin,end,waypoint,spatial,guard));offset=end
    def rotate(point,desired,kind,waypoint):
        nonlocal heading
        change=math.remainder(desired-heading,2*math.pi)
        if abs(change)<1e-10:heading=desired;return
        start=heading;sign=1 if change>0 else -1
        duration=motion_duration(abs(change),REFERENCE_SPEED_FRACTION*limits.angular_speed_rps,REFERENCE_ACCEL_FRACTION*limits.angular_acceleration_rps2)
        def evaluate(t):
            distance,w=motion_at(t,abs(change),REFERENCE_SPEED_FRACTION*limits.angular_speed_rps,REFERENCE_ACCEL_FRACTION*limits.angular_acceleration_rps2)
            return point,start+sign*distance,0.,sign*w
        append_phase(kind,duration,waypoint,'WAYPOINT','trajectory yaw; final measured yaw/rate guard',evaluate)
        heading=desired
    # Smooth feasible corners; a short/sharp corner requiring curvature beyond
    # the declared bound uses a *timed* zero-translation yaw reference. It does
    # not request full intermediate XY capture/rest release.
    bends={}
    for i in range(1,len(route)-1):
        before,corner,after=route[i-1:i+2]
        h1=math.atan2(corner.y-before.y,corner.x-before.x);h2=math.atan2(after.y-corner.y,after.x-corner.x)
        if abs(math.remainder(h2-h1,2*math.pi))<1e-9:continue
        trim=.35*min(before.distance(corner),corner.distance(after))
        a=interpolate(corner,before,trim/corner.distance(before));b=interpolate(corner,after,trim/corner.distance(after))
        curve=_curve(a,corner,b)
        if max(abs(k) for _,_,k in curve)<=1/limits.minimum_curve_radius_m:bends[i]=(a,b,curve)
    blocks=[];path=[]
    def line(a,b,waypoint):
        if a.distance(b)<1e-10:return
        yaw=math.atan2(b.y-a.y,b.x-a.x)
        count=max(1,math.ceil(a.distance(b)/.005))
        for i in range(count+1):
            p=interpolate(a,b,i/count)
            if not path or p.distance(path[-1][0])>1e-10:path.append((p,yaw,0.,waypoint))
    current=route[0]
    for leg in range(len(route)-1):
        vertex=leg+1;target=route[vertex]
        if vertex in bends:
            a,b,curve=bends[vertex];line(current,a,vertex)
            for p,yaw,k in curve[1:]:path.append((p,yaw,k,vertex))
            current=b
        else:
            line(current,target,vertex);current=target
            next_same=vertex==len(route)-1 or abs(math.remainder(
                math.atan2(route[vertex+1].y-target.y,route[vertex+1].x-target.x)-path[-1][1],2*math.pi))<1e-9
            if not next_same or vertex==len(route)-1:
                blocks.append(path);path=[]
    for path in blocks:
        rotate(path[0][0],path[0][1],'ALIGN' if not samples else 'TURN',path[0][3]-1)
        lengths=[0.]
        for a,b in zip(path,path[1:]):lengths.append(lengths[-1]+a[0].distance(b[0]))
        distance=lengths[-1];curvature=max(abs(k) for _,_,k,_ in path)
        slope=max((abs(b[2]-a[2])/max(1e-9,s2-s1) for a,b,s1,s2 in zip(path,path[1:],lengths,lengths[1:])),default=0.)
        # alpha = k*a + dk/ds*v^2. Allocate half the public angular acceleration
        # to each term. This is kinematic trajectory generation, not padding.
        speed=min(REFERENCE_SPEED_FRACTION*limits.speed_mps,
                  REFERENCE_SPEED_FRACTION*limits.angular_speed_rps/max(curvature,1e-12),
                  math.sqrt(.5*REFERENCE_ACCEL_FRACTION*limits.angular_acceleration_rps2/max(slope,1e-12)))
        accel=min(REFERENCE_ACCEL_FRACTION*limits.acceleration_mps2,
                  .5*REFERENCE_ACCEL_FRACTION*limits.angular_acceleration_rps2/max(curvature,1e-12))
        duration=motion_duration(distance,speed,accel)
        def evaluate(t,path=path,lengths=lengths,distance=distance,speed=speed,accel=accel):
            import bisect
            traveled,v=motion_at(t,distance,speed,accel)
            j=min(len(path)-2,max(0,bisect.bisect_right(lengths,traveled)-1))
            f=(traveled-lengths[j])/max(1e-12,lengths[j+1]-lengths[j]);a,b=path[j:j+2]
            p=interpolate(a[0],b[0],f);yaw=a[1]+f*math.remainder(b[1]-a[1],2*math.pi)
            k=a[2]+f*(b[2]-a[2]);return p,yaw,v,v*k
        append_phase('TRACK',duration,path[-1][3],'REFERENCE_PATH','continuous reference tracking',evaluate)
        heading=path[-1][1]
    if exit_yaw is not None:rotate(route[-1],exit_yaw,'FINAL_YAW',len(route)-1)
    append_phase('REST',limits.rest_confirm_s,len(route)-1,'ENDPOINT',
                 'original15mm/yaw.03/rate.02/full-speed.01/contact continuous.2s',
                 lambda t:(route[-1],heading,0.,0.))
    return NominalExecutionTrace(route,tuple(samples),tuple(phases),limits)
