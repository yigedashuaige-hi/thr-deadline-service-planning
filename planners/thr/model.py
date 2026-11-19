"""Shared public motion/energy/forecast estimator for all three planners."""
from dataclasses import dataclass
import math
from hybrid_benchmark.contracts import Mode, PlannerObservation, Point
from hybrid_benchmark.geometry import (footprint_cells, interpolate, motion_at,
                                       motion_duration, static_feasible)
from .graph import RouteGraph

EPS = 1e-7


def nanoseconds(time: float) -> int:
    return round(time * 1_000_000_000)


@dataclass(frozen=True, slots=True)
class Occupancy:
    offset_s: float
    point: Point


@dataclass(frozen=True, slots=True)
class EstimatedEdge:
    name: str
    kind: str
    source: str
    target: str
    from_mode: Mode
    to_mode: Mode
    duration_s: float
    energy_j: float
    occupancy: tuple[Occupancy, ...]
    site_check: bool = False
    ground_phases: tuple = ()


class ExecutionEstimate:
    def __init__(self, observation: PlannerObservation, graph: RouteGraph):
        self.observation, self.graph = observation, graph
        self.cap = observation.backend_capabilities
        self._edges: dict[tuple, EstimatedEdge] = {}
        # Optional literal HF input, shared by ALL planners. No search,
        # forecast, sampling, objective or fast execution semantics change.
        self._context = getattr(graph, 'execution_context', None)
        if self._context is not None:
            from hybrid_benchmark.execution_context import HFExecutionContext
            if type(self._context) is not HFExecutionContext:
                raise ValueError('Literal public HF execution context required')
            self._context.validate(observation,graph)

    def position(self, vertex: str, mode: Mode) -> Point:
        p = self.graph.point(vertex)
        return Point(p.x, p.y, self.cap.cruise_altitude_m if mode == Mode.AIR else 0.0)

    def _hf_ground(self, vertex, a, b, target):
        # Optional public HF contract only. No solver, objective, state-budget
        # or FAST estimate changes. Every planner consumes this same estimator.
        if self.cap.ground_timing_model_id=="hf-ground-timing-v2":
            from hybrid_benchmark.ground_phases_v2 import ground_phase_schedule
        else:
            from hybrid_benchmark.ground_phases import ground_phase_schedule
        explicit=dict(self.cap.ground_entry_headings)
        if self._context is not None:heading=self._context.state(vertex).heading_rad
        elif vertex in explicit: heading=explicit[vertex]
        elif self.graph.point(vertex).distance(Point(self.observation.robot.pose.x,self.observation.robot.pose.y))<=1e-7:
            heading=self.cap.ground_entry_heading_rad if self.observation.robot.mode==Mode.GROUND else 0.
        else:
            incoming=[arc for arc in self.graph.arcs if arc.target==vertex and Mode.GROUND in arc.modes]
            headings=[math.atan2(self.graph.point(vertex).y-self.graph.point(arc.source).y,
                                 self.graph.point(vertex).x-self.graph.point(arc.source).x) for arc in incoming]
            # The public airborne controller has yaw reference zero. Unknown
            # arrival context must not silently become a free straight entry.
            if any(arc.target==vertex and Mode.AIR in arc.modes for arc in self.graph.arcs):headings.append(0.)
            if not headings or any(abs(math.remainder(h-headings[0],2*math.pi))>self.cap.yaw_tolerance_rad for h in headings):
                raise ValueError('HF Ground timing needs explicit public entry-heading context')
            heading=headings[0]
        kwargs={}
        if self.cap.ground_timing_model_id=="hf-ground-timing-v3":
            explicit_context=dict(self.cap.ground_leg_contexts).get(vertex)
            if explicit_context is not None: kwargs['contexts']=(explicit_context,)
            elif self.graph.point(target).distance(self.observation.mission.delivery_target)<=self.observation.mission.delivery_radius_m:
                kwargs['endpoint_role']='SERVICE'
        schedule=ground_phase_schedule((a,b),heading,self.cap,**kwargs)
        occupancy=tuple(Occupancy(t,p) for t,p in schedule.occupancy(self.cap.integration_step_s))
        return schedule.duration_s,occupancy,schedule.phases

    def _motion(self, a: Point, b: Point, vmax: float, accel: float,
                setup_s: float = 0.0, settle_s: float = 0.0) -> tuple[float, tuple[Occupancy, ...]]:
        length = a.distance(b)
        if vmax <= 0:
            raise ValueError("No finite conservative ground speed bound")
        duration = motion_duration(length, vmax, accel)
        samples = [Occupancy(0.0, a)]
        # Optional PUBLIC backend timing, shared by every method. Fast inputs
        # have zero overhead and retain their original samples/timing exactly.
        if setup_s or settle_s:
            if length == 0:
                return 0.0, tuple(samples)
            total = setup_s + duration + settle_s
            elapsed = 0.0
            while elapsed < total - 1e-10:
                elapsed = min(total, elapsed + self.cap.integration_step_s)
                t = min(duration, max(0.0, elapsed - setup_s))
                distance, _ = motion_at(t, length, vmax, accel)
                samples.append(Occupancy(round(elapsed, 9), interpolate(a, b, distance / length)))
            return round(total, 9), tuple(samples)
        elapsed = 0.0
        while elapsed < duration - 1e-10:
            elapsed = min(duration, elapsed + self.cap.integration_step_s)
            distance, _ = motion_at(elapsed, length, vmax, accel)
            samples.append(Occupancy(round(elapsed, 9), interpolate(a, b, distance / length)))
        return round(duration, 9), tuple(samples)

    def edges(self, vertex: str, mode: Mode, hold_done_s: float = 0.0,
              modes=(Mode.GROUND, Mode.AIR)) -> tuple[EstimatedEdge, ...]:
        if self._context is not None and self._context.state(vertex).mode!=mode:
            return ()
        if (mode==Mode.GROUND and hasattr(self.cap,'physics_model_id')
            and getattr(self.cap,'ground_timing_model_id',None) not in (
                None,'hf-ground-timing-v2','hf-ground-timing-v3','hf-ground-nominal-trace-v1',
                'hf-ddr-ground-envelope-v1','hf-ddr-ground-envelope-v2')):
            # Unknown/uncertified HF contracts must not silently use the FAST
            # fallback. Legacy recognized HF inputs remain replayable; no new
            # candidate is registered or promoted by this common check.
            raise ValueError('HF Ground execution envelope NOT_CERTIFIED')
        # GROUND at the delivery site is a service state, never a terminal arrival.
        at_goal = self.graph.point(vertex).distance(self.observation.mission.delivery_target) <= self.observation.mission.delivery_radius_m
        if mode == Mode.GROUND and at_goal:
            key = ("service", vertex, round(hold_done_s, 9))
            if key not in self._edges:
                duration = max(0.0, self.observation.mission.delivery_hold_s - hold_done_s)
                point = self.position(vertex, Mode.GROUND)
                count = max(1, math.ceil(duration / self.cap.integration_step_s))
                occupancy = tuple(Occupancy(round(duration * k / count, 9), point) for k in range(count + 1))
                if getattr(self.cap,'ground_timing_model_id',None) in ('hf-ddr-ground-envelope-v1','hf-ddr-ground-envelope-v2'):
                    if self.cap.ground_timing_model_id=='hf-ddr-ground-envelope-v2':
                        from hybrid_benchmark.ground_envelope_v2 import stationary_occupancy_v2 as stationary_occupancy
                    else:
                        from hybrid_benchmark.ground_envelope import stationary_occupancy
                    occupancy=tuple(Occupancy(t,p) for t,p in stationary_occupancy(point,duration,self.observation.forecast.layout,self.cap.footprint_m))
                self._edges[key] = EstimatedEdge("service-" + vertex, "SERVICE", vertex, "@delivered",
                    Mode.GROUND, Mode.GROUND, duration, duration * self.cap.ground_power_w, occupancy)
            return (self._edges[key],)
        result = []
        for arc in self.graph.arcs:
            if arc.source != vertex or mode not in arc.modes:
                continue
            key = (arc.name, mode)
            if key not in self._edges:
                a, b = self.position(vertex, mode), self.position(arc.target, mode)
                if mode == Mode.GROUND:
                    if getattr(self.cap, "ground_timing_model_id", None) in ("hf-rpp-development-unvalidated", "hf-ddr-nmpc-development-unvalidated"):
                        raise ValueError("HF Ground execution envelope NOT_CERTIFIED")
                    # Declared conservative speed, no action/hazard RNG seed access.
                    vmax = self.cap.ground_speed_mps * (1 - self.cap.ground_speed_noise)
                    accel, power = self.cap.ground_accel_mps2, self.cap.ground_power_w
                else:
                    vmax, accel, power = self.cap.air_speed_mps, self.cap.air_accel_mps2, self.cap.air_power_w
                phases=()
                if mode==Mode.GROUND and getattr(self.cap,"ground_timing_model_id",None) in ("hf-ground-nominal-trace-v1","hf-ddr-ground-envelope-v1","hf-ddr-ground-envelope-v2"):
                    from hybrid_benchmark.nominal_ground import ground_trace,GroundLimits
                    # Same public entry-heading localization as the older HF
                    # contract. No solver/objective/fast-model changes.
                    explicit=dict(self.cap.ground_entry_headings)
                    if self._context is not None:heading=self._context.state(vertex).heading_rad
                    elif vertex in explicit:heading=explicit[vertex]
                    elif self.graph.point(vertex).distance(Point(self.observation.robot.pose.x,self.observation.robot.pose.y))<=1e-7:
                        heading=self.cap.ground_entry_heading_rad if self.observation.robot.mode==Mode.GROUND else 0.
                    else:
                        incoming=[math.atan2(self.graph.point(vertex).y-self.graph.point(arc.source).y,
                            self.graph.point(vertex).x-self.graph.point(arc.source).x) for arc in self.graph.arcs
                            if arc.target==vertex and Mode.GROUND in arc.modes]
                        if any(arc.target==vertex and Mode.AIR in arc.modes for arc in self.graph.arcs):incoming.append(0.)
                        if not incoming or any(abs(math.remainder(h-incoming[0],2*math.pi))>self.cap.yaw_tolerance_rad for h in incoming):
                            raise ValueError('HF Ground timing needs explicit public entry-heading context')
                        heading=incoming[0]
                    limits=GroundLimits(min(.8,self.cap.ground_speed_mps),min(.5,self.cap.ground_accel_mps2),
                        self.cap.angular_speed_rps,self.cap.angular_acceleration_rps2,self.cap.minimum_curve_radius_m,
                        .2,self.cap.integration_step_s)
                    trace=ground_trace((a,b),heading,limits)
                    duration=trace.duration_s;occupancy=tuple(Occupancy(t,p) for t,p in trace.occupancy());phases=trace.phases
                    if self.cap.ground_timing_model_id in ('hf-ddr-ground-envelope-v1','hf-ddr-ground-envelope-v2'):
                        if self.cap.ground_timing_model_id=='hf-ddr-ground-envelope-v2':
                            from hybrid_benchmark.ground_envelope_v2 import ActuatorAwareGroundEnvelope as GroundExecutionEnvelope
                        else:
                            from hybrid_benchmark.ground_envelope import GroundExecutionEnvelope
                        envelope=GroundExecutionEnvelope(trace,step_s=self.cap.integration_step_s)
                        duration=envelope.duration_s
                        occupancy=tuple(Occupancy(t,p) for t,p in envelope.occupancy(self.observation.forecast.layout,self.cap.footprint_m))
                elif mode==Mode.GROUND and getattr(self.cap,"ground_timing_model_id",None) in ("hf-ground-timing-v2","hf-ground-timing-v3"):
                    duration,occupancy,phases=self._hf_ground(vertex,a,b,arc.target)
                else:
                    duration, occupancy = self._motion(a, b, vmax, accel,
                        getattr(self.cap, "ground_alignment_s", 0.) if mode == Mode.GROUND else 0.,
                        getattr(self.cap, "motion_settle_s", 0.))
                self._edges[key] = EstimatedEdge(arc.name, "MOVE", vertex, arc.target, mode, mode,
                                                duration, duration * power, occupancy,ground_phases=phases)
            result.append(self._edges[key])
        target_mode = Mode.AIR if mode == Mode.GROUND else Mode.GROUND
        if target_mode in modes:
            key = ("transition", vertex, mode)
            if key not in self._edges:
                target_vertex=vertex if self._context is None else self._context.target(vertex,mode,target_mode)
                a, b = self.position(vertex, mode), self.position(target_vertex, target_mode)
                duration, occupancy = self._motion(a, b, self.cap.vertical_speed_mps, self.cap.vertical_accel_mps2,
                    settle_s=getattr(self.cap, "motion_settle_s", 0.))
                self._edges[key] = EstimatedEdge("transition-" + vertex + "-" + target_mode.value,
                    "TAKEOFF" if mode == Mode.GROUND else "LAND", vertex, target_vertex, mode, target_mode,
                    duration, duration * self.cap.transition_power_w, occupancy, True)
            result.append(self._edges[key])
        return tuple(result)


class ForecastOccupancy:
    def __init__(self, observation: PlannerObservation, static: bool = False):
        self.observation, self.forecast = observation, observation.forecast
        self.static = static
        self._cache = {}
        # Static freezes the most recent available issued grid at planning time.
        times = self.forecast.valid_times
        self._static_index = max(k for k, t in enumerate(times) if t <= observation.sim_time + EPS)

    def _point(self, point: Point, time: float, mode: Mode, site: bool) -> bool:
        from hybrid_benchmark.geometry import transition_site_feasible
        f = self.forecast
        r = self.observation.backend_capabilities.footprint_m
        if not static_feasible(f.layout, point, r):
            return False
        if site and not transition_site_feasible(f.layout, point, r):
            return False
        for cell in footprint_cells(f.layout, point, r):
            key = (cell, nanoseconds(time) if not self.static else -1)
            if key not in self._cache:
                if self.static:
                    self._cache[key] = f.frames[self._static_index][cell]
                else:
                    center = Point((cell % f.layout.nx + 0.5) * f.layout.cell_m,
                                   (cell // f.layout.nx + 0.5) * f.layout.cell_m, point.z)
                    self._cache[key] = f.query(center, min(f.valid_times[-1], max(f.issue_time, time)))
            h = self._cache[key]
            if site or mode == Mode.GROUND:
                limit = f.landing_fire_limit if site else f.ground_fire_limit
                if h.fire >= limit or h.collapse_probability >= f.collapse_limit:
                    return False
            elif h.fire >= f.air_fire_limit or h.smoke >= f.air_smoke_limit:
                return False
        return True

    def feasible(self, edge: EstimatedEdge, departure: float) -> bool | None:
        """None means uncertified occupancy; never assume an uncovered future safe."""
        if not self.static and (departure < self.forecast.issue_time - EPS or
                                departure + edge.duration_s > self.forecast.valid_times[-1] + EPS):
            return None
        radius = self.observation.backend_capabilities.footprint_m
        spatial_step = min(self.forecast.layout.cell_m / 8, radius / 2)
        samples = edge.occupancy
        for a, b in zip(samples, samples[1:]):
            count = max(1, math.ceil(a.point.distance(b.point) / spatial_step))
            # Match runtime: entire tick's swept footprint at BOTH tick endpoints.
            for i in range(count + 1):
                p = interpolate(a.point, b.point, i / count)
                for offset in (a.offset_s, b.offset_s):
                    time = departure + offset
                    mode = Mode.AIR if edge.site_check else edge.to_mode
                    if not self._point(p, time, mode, False):
                        return False
                    if edge.site_check and not self._point(Point(p.x, p.y), time, Mode.GROUND, True):
                        return False
        return True
