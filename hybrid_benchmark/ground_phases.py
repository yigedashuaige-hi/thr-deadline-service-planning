"""Pure public leg/boundary schedule for frozen physics-v3.

No angle lookup, controller feedback, runtime, RNG or forecast access. This is a
nominal transfer model, not a certification of the physical tracking residual.
Historical timing-v2 remains executable in ground_phases_v2.py.
"""
from dataclasses import dataclass
import math
from .contracts import Point
from .geometry import interpolate, motion_at, motion_duration

TIMING_MODEL_ID = 'hf-ground-timing-v3'
INITIAL_ALIGN = 'INITIAL_ALIGN'
INTERMEDIATE_ALIGN = 'INTERMEDIATE_ALIGN'
TRANSLATE = 'TRANSLATE'
TERMINAL_CAPTURE = 'TERMINAL_CAPTURE'
FINAL_ALIGN = 'FINAL_ALIGN'
SETTLE = 'SETTLE'
ENDPOINT_ROLES = ('FINAL_ENDPOINT', 'MODE_TRANSITION', 'SERVICE')


@dataclass(frozen=True, slots=True)
class WaypointBoundary:
    context_class: str
    point: Point
    # EVERY frozen-v3 leg releases only after capture and final pose/rest.
    xy_capture_release_guard: bool = True
    capture_absorbed_by_next_align: bool = False
    native_capture_radius_m: float = .0075
    endpoint_radius_m: float = .015
    yaw_tolerance_rad: float = .03
    yaw_rate_tolerance_rps: float = .02
    rest_speed_mps: float = .01
    continuous_rest_s: float = .2


@dataclass(frozen=True, slots=True)
class GroundLegContext:
    leg: int
    entry_heading_rad: float
    absolute_bearing_rad: float
    previous_leg_bearing_rad: float | None
    next_leg_bearing_rad: float | None
    leg_role: str
    boundary: WaypointBoundary


def ground_leg_contexts(route, entry_heading_rad, *, endpoint_role='FINAL_ENDPOINT',
                        intermediate=False, previous_leg_bearing_rad=None):
    if endpoint_role not in ENDPOINT_ROLES: raise ValueError('Unknown public endpoint role')
    if not math.isfinite(entry_heading_rad): raise ValueError('Public entry heading required')
    if len(route)<2: return ()
    if any(a.distance(b)<1e-10 for a,b in zip(route,route[1:])):
        raise ValueError('Ground context requires nonzero legs')
    bearings=tuple(math.atan2(b.y-a.y,b.x-a.x) for a,b in zip(route,route[1:]))
    result=[]
    for i,bearing in enumerate(bearings):
        previous=bearings[i-1] if i else previous_leg_bearing_rad
        following=bearings[i+1] if i+1<len(bearings) else None
        if following is None: role=endpoint_role
        else:
            # Geometric equality labels context only; it NEVER activates or
            # suppresses capture, or determines a duration.
            same=abs(math.remainder(following-bearing,2*math.pi))<=1e-9
            role='SAME_HEADING_CONTINUATION' if same else 'HEADING_CHANGING_CONTINUATION'
        leg_role='FINAL' if following is None else 'INTERMEDIATE' if i or intermediate else 'FIRST'
        result.append(GroundLegContext(i,entry_heading_rad if i==0 else bearings[i-1],
            bearing,previous,following,leg_role,WaypointBoundary(role,route[i+1])))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class GroundPhase:
    kind: str
    leg: int
    start_s: float
    end_s: float
    start_point: Point
    end_point: Point
    footprint_m: float
    speed_mps: float = 0.
    acceleration_mps2: float = 0.
    profile_start_s: float | None = None
    profile_origin: Point | None = None
    profile_target: Point | None = None
    context: GroundLegContext | None = None
    active: bool = True
    spatial_role: str = ''

    @property
    def motion(self): return self.profile_start_s is not None

    def point_at(self, time):
        if not self.motion: return self.start_point
        distance=self.profile_origin.distance(self.profile_target)
        traveled,_=motion_at(max(0.,time-self.profile_start_s),distance,
                             self.speed_mps,self.acceleration_mps2)
        return interpolate(self.profile_origin,self.profile_target,traveled/distance)


@dataclass(frozen=True, slots=True)
class GroundPhaseSchedule:
    phases: tuple[GroundPhase,...]
    entry_heading_rad: float
    exit_heading_rad: float
    contexts: tuple[GroundLegContext,...]
    model_id: str = TIMING_MODEL_ID

    @property
    def duration_s(self): return self.phases[-1].end_s if self.phases else 0.

    def occupancy(self, step_s):
        if step_s<=0: raise ValueError('Positive occupancy step required')
        if not self.phases: return ()
        times={0.,self.duration_s}
        for leg in {p.leg for p in self.phases}:
            group=[p for p in self.phases if p.leg==leg]
            begin,stop=group[0].start_s,group[-1].end_s
            times.update(round(min(stop,begin+i*step_s),9)
                         for i in range(math.ceil((stop-begin)/step_s)+1))
        for phase in self.phases: times.update((phase.start_s,phase.end_s))
        result=[]
        for time in sorted(times):
            phase=next((p for p in self.phases if p.start_s<=time<=p.end_s),self.phases[-1])
            result.append((time,phase.point_at(time)))
        return tuple(result)


def ground_phase_schedule(route, entry_heading_rad, capabilities, *, final_heading_rad=None,
                          intermediate=False, endpoint_role='FINAL_ENDPOINT', contexts=None):
    """Feedback release guards are mandatory, including collinear continuation.

    Capture has an explicit nominal *moving* reservation: the final 15mm of the
    SAME rest-to-rest reference, ending at the native reference-finished guard.
    This is not an added padding constant. If actual residual XY/yaw requires
    post-reference capture/realignment, validation must expose that error; we do
    not assume that a future 6s alignment can absorb a preceding release guard.
    """
    contexts=tuple(contexts) if contexts is not None else ground_leg_contexts(
        route,entry_heading_rad,endpoint_role=endpoint_role,intermediate=intermediate)
    if len(contexts)!=len(route)-1: raise ValueError('One public context per Ground leg required')
    phases=[];offset=0.
    speed=capabilities.ground_speed_mps*(1-capabilities.ground_speed_noise)
    accel=capabilities.ground_accel_mps2
    for leg,((a,b),context) in enumerate(zip(zip(route,route[1:]),contexts)):
        if context.boundary.point.distance(b)>1e-8: raise ValueError('Context boundary/route mismatch')
        if not context.boundary.xy_capture_release_guard or context.boundary.capture_absorbed_by_next_align:
            raise ValueError('Frozen v3 cannot omit an endpoint capture release guard')
        duration=motion_duration(a.distance(b),speed,accel)
        # Invert the unchanged analytic profile at the public endpoint tolerance.
        low,high=0.,duration
        for _ in range(64):
            t=(low+high)/2
            traveled,_=motion_at(t,a.distance(b),speed,accel)
            if a.distance(b)-traveled>context.boundary.endpoint_radius_m: low=t
            else: high=t
        capture_start=high
        capture_point=interpolate(a,b,motion_at(capture_start,a.distance(b),speed,accel)[0]/a.distance(b))
        align=INTERMEDIATE_ALIGN if leg or intermediate or context.previous_leg_bearing_rad is not None else INITIAL_ALIGN
        translate_start=round(offset+capabilities.ground_alignment_s,9)
        translate_end=round(translate_start+duration,9)
        capture_offset=round(translate_start+capture_start,9)
        # Both moving phases share the original profile; motion is neither
        # restarted nor slowed, and no transition/time/energy is counted twice.
        specifications=((align,offset,translate_start,a,a,'LEG_START',False),
            (TRANSLATE,translate_start,capture_offset,a,capture_point,'LEG_INTERIOR',True),
            (TERMINAL_CAPTURE,capture_offset,translate_end,capture_point,b,'ENDPOINT_NEIGHBORHOOD',True),
            (FINAL_ALIGN,translate_end,round(translate_end+capabilities.ground_final_align_s,9),b,b,'ENDPOINT',False))
        for kind,start,end,x,y,spatial,moving in specifications:
            phases.append(GroundPhase(kind,leg,start,end,x,y,capabilities.footprint_m,
                speed if moving else 0.,accel if moving else 0.,translate_start if moving else None,
                a if moving else None,b if moving else None,context,True,spatial))
        offset=round(phases[-1].end_s+capabilities.ground_rest_confirm_s,9)
        phases.append(GroundPhase(SETTLE,leg,phases[-1].end_s,offset,b,b,
                                 capabilities.footprint_m,context=context,spatial_role='ENDPOINT'))
    heading=contexts[-1].absolute_bearing_rad if contexts else entry_heading_rad
    if final_heading_rad is not None and abs(math.remainder(final_heading_rad-heading,2*math.pi))>1e-8:
        raise ValueError('Frozen v3 requires exit heading along the final leg')
    return GroundPhaseSchedule(tuple(phases),entry_heading_rad,heading,contexts)
