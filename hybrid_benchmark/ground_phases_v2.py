"""Public HF Ground phase values; no controller, forecast, RNG or runtime access."""
from dataclasses import dataclass
import math
from .contracts import Point
from .geometry import interpolate, motion_at, motion_duration

TIMING_MODEL_ID = 'hf-ground-timing-v2'
INITIAL_ALIGN = 'INITIAL_ALIGN'
INTERMEDIATE_ALIGN = 'INTERMEDIATE_ALIGN'
TRANSLATE = 'TRANSLATE'
TERMINAL_CAPTURE = 'TERMINAL_CAPTURE'
FINAL_ALIGN = 'FINAL_ALIGN'
SETTLE = 'SETTLE'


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

    @property
    def motion(self): return self.kind == TRANSLATE

    def point_at(self, time):
        if not self.motion: return self.start_point
        distance = self.start_point.distance(self.end_point)
        traveled, _ = motion_at(min(self.end_s-self.start_s,max(0.,time-self.start_s)),
                                distance,self.speed_mps,self.acceleration_mps2)
        return interpolate(self.start_point,self.end_point,traveled/distance)


@dataclass(frozen=True, slots=True)
class GroundPhaseSchedule:
    phases: tuple[GroundPhase, ...]
    entry_heading_rad: float
    exit_heading_rad: float
    model_id: str = TIMING_MODEL_ID

    @property
    def duration_s(self): return self.phases[-1].end_s if self.phases else 0.

    def occupancy(self, step_s):
        if not self.phases:return ()
        # Include every phase boundary, not merely a rescaled duration. Native
        # tick spacing stays unchanged; fractional boundary offsets are explicit.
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
                          intermediate=False):
    """Frozen v3 structure + development phase characterization, common to methods.

    Initial alignment is the controller's 6s minimum reservation for EACH leg.
    Changed entry heading activates its lateral-error re-alignment/XY capture
    phase. That phase is not angle-linear; its nominal duration is a calibrated
    phase parameter, tested separately on unseen geometry. Final braking/yaw
    capture and continuous rest confirmation are endpoint occupations.
    """
    if not math.isfinite(entry_heading_rad):raise ValueError('Public entry heading required')
    phases=[];offset=0.;heading=entry_heading_rad
    speed=capabilities.ground_speed_mps*(1-capabilities.ground_speed_noise)
    accel=capabilities.ground_accel_mps2
    for leg,(a,b) in enumerate(zip(route,route[1:])):
        if a.distance(b)<1e-10:continue
        desired=math.atan2(b.y-a.y,b.x-a.x)
        corner=abs(math.remainder(desired-heading,2*math.pi))>capabilities.yaw_tolerance_rad
        alignment=INTERMEDIATE_ALIGN if leg or intermediate else INITIAL_ALIGN
        durations=((alignment,capabilities.ground_alignment_s,a,a),
                   (TRANSLATE,motion_duration(a.distance(b),speed,accel),a,b),
                   (TERMINAL_CAPTURE,capabilities.ground_corner_capture_s if corner else 0.,b,b),
                   (FINAL_ALIGN,capabilities.ground_final_align_s,b,b),
                   (SETTLE,capabilities.ground_rest_confirm_s,b,b))
        for kind,duration,x,y in durations:
            stop=round(offset+duration,9)
            phases.append(GroundPhase(kind,leg,offset,stop,x,y,capabilities.footprint_m,
                speed if kind==TRANSLATE else 0.,accel if kind==TRANSLATE else 0.))
            offset=stop
        heading=desired
    if final_heading_rad is not None and abs(math.remainder(final_heading_rad-heading,2*math.pi))>1e-8:
        raise ValueError('Frozen v3 requires exit heading along the final leg')
    return GroundPhaseSchedule(tuple(phases),entry_heading_rad,heading)
