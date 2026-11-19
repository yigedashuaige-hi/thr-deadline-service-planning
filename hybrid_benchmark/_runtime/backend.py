"""Trusted episode owner. Finite-time kinematic integration, no ROS/Gazebo calls."""
from dataclasses import asdict, dataclass, replace
import hashlib
import json
import math
from ..contracts import (BackendCapabilities, ExecutionResult, ForecastIssue, ForecastSnapshot,
                         MacroSegment, Mode, PlannerObservation, Point, StateSample,
                         Status, TransitionResult)
from ..forecast import issue_forecast, observe_current
from ..geometry import interpolate, occupancy_samples, motion_at, motion_duration
from ..scenario import Scenario
from .hazard import CurrentHazard, RealizedCell
from ..randomness import uniform


@dataclass(frozen=True, slots=True)
class EpisodeState:
    # The one authoritative clock. Other timestamps are derived from this value.
    sim_time: float
    pose: Point
    mode: Mode
    speed_mps: float
    energy_j: float
    delivery_hold_s: float = 0.0
    delivery_time: float | None = None
    mission_status: str = "ACTIVE"
    mission_failure: str | None = None


@dataclass(frozen=True, slots=True)
class EpisodeSnapshot:
    """Private simulator checkpoint, never a planner value or a logged artifact."""
    schema_version: str
    episode_id: str
    scenario: Scenario
    state: EpisodeState
    hazard_tick: int
    hazard_cells: tuple[RealizedCell, ...]
    forecast: ForecastSnapshot
    history: tuple[ExecutionResult, ...]
    stopped: bool
    action_replicate: int | None = None
    hazard_replicate: int | None = None

    def digest(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True, separators=(",", ":"),
                                         allow_nan=False).encode()).hexdigest()


class FastBackend:
    def __init__(self, scenario: Scenario, episode_id: str = "development"):
        self._scenario, self._episode_id = scenario, episode_id
        self._state = EpisodeState(0.0, scenario.mission.start, Mode.GROUND, 0.0,
                                   scenario.robot.energy_capacity_j)
        self._hazard = CurrentHazard(scenario.layout, scenario.hazard, scenario.seeds.hazard)
        self._history: tuple[ExecutionResult, ...] = ()
        self._stopped = False
        self._executing = False
        self._action_replicate: int | None = None
        self._forecast = self._issue()

    def reset(self, scenario: Scenario, episode_id: str = "development") -> None:
        if self._executing:
            raise RuntimeError("Cannot reset during macro execution")
        self.__init__(scenario, episode_id)

    def _issue(self) -> ForecastSnapshot:
        s = self._scenario
        observation = observe_current(self._hazard.current_cells(), self._state.sim_time,
                                      s.seeds.forecast_perception, s.forecast.perception_noise)
        return issue_forecast(observation, s.layout, s.hazard, s.forecast,
                              s.seeds.forecast_perception)

    def capabilities(self) -> BackendCapabilities:
        r = self._scenario.robot
        return BackendCapabilities(self._scenario.backend_id, r.energy_model_id,
                                   r.ground_speed_mps, r.air_speed_mps, r.ground_accel_mps2,
                                   r.air_accel_mps2, r.vertical_speed_mps, r.cruise_altitude_m,
                                   r.footprint_m, r.energy_reserve_j, True,
                                   r.vertical_accel_mps2, r.ground_power_w, r.air_power_w,
                                   r.transition_power_w, r.integration_step_s, r.ground_speed_noise)

    def _sample(self) -> StateSample:
        s = self._state
        return StateSample(s.sim_time, s.pose, s.mode, s.speed_mps, s.energy_j)

    def observe(self) -> PlannerObservation:
        s = self._state
        return PlannerObservation(self._episode_id, s.sim_time, self._scenario.mission,
                                  self._sample(), self._forecast, self._scenario.layout,
                                  self.capabilities(), self._history, s.mission_status, s.delivery_time,
                                  delivery_hold_s=s.delivery_hold_s)

    def snapshot(self) -> EpisodeSnapshot:
        if self._executing:
            raise RuntimeError("Phase 1 snapshots are permitted only at macro boundaries")
        return EpisodeSnapshot("fast-snapshot-v1", self._episode_id, self._scenario,
                               self._state, self._hazard._tick, self._hazard.current_cells(),
                               self._forecast, self._history, self._stopped,
                               self._action_replicate, self._hazard._future_replicate)

    def restore(self, snapshot: EpisodeSnapshot) -> None:
        if self._executing or snapshot.schema_version != "fast-snapshot-v1":
            raise ValueError("Invalid snapshot boundary/version")
        if snapshot.scenario != self._scenario or snapshot.episode_id != self._episode_id:
            raise ValueError("Snapshot must match episode and full scenario")
        self._state, self._forecast = snapshot.state, snapshot.forecast
        self._hazard._tick, self._hazard._cells = snapshot.hazard_tick, snapshot.hazard_cells
        self._history, self._stopped = snapshot.history, snapshot.stopped
        self._action_replicate = snapshot.action_replicate
        self._hazard._future_replicate = snapshot.hazard_replicate

    def restore_replicate(self, snapshot: EpisodeSnapshot, *, action_replicate: int,
                          hazard_replicate: int | None = None) -> None:
        """Trusted development intervention on unresolved future draws only.

        Past cells/history, issued forecast, perception seed, physical parameters
        and episode state remain exactly those of the checkpoint. No reseeding
        from episode start and no new stochastic mechanism or noise amplitude.
        None keeps the checkpoint's external realization keys unchanged.
        """
        for key in (action_replicate, hazard_replicate):
            if key is not None and (type(key) is not int or key < 0):
                raise ValueError("Replicate keys must be nonnegative integers")
        if action_replicate is None:
            raise ValueError("An explicit action replicate key is required")
        self.restore(snapshot)
        self._action_replicate = action_replicate
        if hazard_replicate is not None:
            self._hazard._future_replicate = hazard_replicate

    def _action_draw(self, *key) -> float:
        if self._action_replicate is not None:
            key += ("replicate", self._action_replicate)
        return uniform(self._scenario.seeds.action_transition, "action-transition", *key)

    def stop(self) -> None:
        self._stopped = True
        if self._state.mission_status == "ACTIVE":
            self._state = replace(self._state, speed_mps=0.0, mission_status="FAILED",
                                  mission_failure="aborted")

    def _duration(self, end_time: float, power: float) -> float:
        r, s = self._scenario.robot, self._state
        return max(0.0, min(r.integration_step_s, end_time - s.sim_time,
                            self._scenario.mission.deadline_s - s.sim_time,
                            (s.energy_j - r.energy_reserve_j) / power))

    def _limits(self, end_time: float) -> tuple[Status, str] | None:
        s = self._state
        if s.mission_status == "SUCCEEDED":
            return None
        if s.mission_status == "FAILED":
            status = Status.DEADLINE_EXPIRED if s.mission_failure == "deadline" else Status.IMMOBILIZED
            return status, s.mission_failure or "mission_failed"
        if s.energy_j <= self._scenario.robot.energy_reserve_j + 1e-7:
            self._state = replace(s, mission_status="FAILED", mission_failure="energy_reserve_exhausted", speed_mps=0.0)
            return Status.IMMOBILIZED, "energy_reserve_exhausted"
        if s.sim_time >= self._scenario.mission.deadline_s - 1e-8:
            self._state = replace(s, mission_status="FAILED", mission_failure="deadline", speed_mps=0.0)
            return Status.DEADLINE_EXPIRED, "deadline"
        if s.sim_time >= end_time - 1e-8:
            return Status.ABORTED, "segment_timeout"
        return None

    def _step(self, point: Point, speed: float, mode: Mode, dt: float,
              power: float, footprint: float, site: bool = False):
        """Advance clock exactly once, then hazard, execution, mission, forecast.

        Swept motion is checked against current hazards at both ends of the tick.
        On closure the robot remains at its previous safe pose; elapsed time and
        power are still charged. No truth at a time beyond the clock is queried.
        """
        s = self._state
        route = (s.pose, point)
        def sweep():
            max_exposure = 0.0
            for p, _ in occupancy_samples(route, 0, dt, min(self._scenario.layout.cell_m / 8, footprint / 2), dt):
                ok, reason, exposure = self._hazard.check_current(p, footprint, mode)
                max_exposure = max(max_exposure, exposure)
                if not ok:
                    return False, reason, max_exposure
                if site:
                    ok, reason, exposure = self._hazard.check_current(Point(p.x, p.y), footprint, Mode.GROUND, site=True)
                    max_exposure = max(max_exposure, exposure)
                    if not ok:
                        return False, reason, max_exposure
            return True, None, max_exposure
        before = sweep()
        _, _, exposure_at_start = self._hazard.check_current(s.pose, footprint, mode)
        now = round(s.sim_time + dt, 9)
        self._state = replace(s, sim_time=now)
        self._hazard.advance(self._state.sim_time)
        after = sweep()
        ok = before[0] and after[0]
        failure = before[1] or after[1]
        self._state = replace(s, sim_time=now, pose=point if ok else s.pose,
                              speed_mps=speed if ok else 0.0, mode=mode,
                              energy_j=max(self._scenario.robot.energy_reserve_j, s.energy_j - power * dt))
        if ok:
            m = self._scenario.mission
            delivering = (mode == Mode.GROUND and speed <= 1e-8 and s.speed_mps <= 1e-8 and
                          s.pose.distance(point) <= 1e-8 and
                          point.distance(m.delivery_target) <= m.delivery_radius_m)
            hold = s.delivery_hold_s + dt if delivering else 0.0
            self._state = replace(self._state, delivery_hold_s=hold)
            if hold >= m.delivery_hold_s - 1e-8 and now <= m.deadline_s + 1e-8:
                self._state = replace(self._state, delivery_time=now, mission_status="SUCCEEDED")
        else:
            safe_here, _, _ = self._hazard.check_current(s.pose, footprint,
                                                       Mode.GROUND if mode == Mode.GROUND else Mode.AIR)
            if site or not safe_here:
                self._state = replace(self._state, mission_status="FAILED",
                                      mission_failure="unsafe_transition" if site else "hazard_at_robot")
        # Deadline is checked after delivery, permitting confirmation at equality.
        self._limits(float("inf"))
        if now - self._forecast.issue_time >= self._scenario.forecast.issue_period_s - 1e-8:
            self._forecast = self._issue()
            self._segment_issues.append(ForecastIssue(self._forecast.forecast_id, self._forecast.issue_time,
                                                      self._forecast.model_version, self._forecast.source_observation_ids))
        _, _, exposure_at_end = self._hazard.check_current(s.pose, footprint, mode)
        exposure = max(before[2], after[2]) if ok else max(exposure_at_start, exposure_at_end)
        return ok, failure, exposure * dt

    def _transition(self, requested: Mode, end_time: float, segment: MacroSegment,
                    trace: list[StateSample]):
        start = self._state
        r = self._scenario.robot
        phase = Mode.TAKEOFF if requested == Mode.AIR else Mode.LANDING
        target_z = r.cruise_altitude_m if requested == Mode.AIR else 0.0
        ok, reason, _ = self._hazard.check_current(Point(start.pose.x, start.pose.y),
                                                   segment.footprint_m, Mode.GROUND, site=True)
        site_safe = ok
        # Estimate transition energy with acceleration and braking allowance.
        min_duration = motion_duration(abs(target_z - start.pose.z), r.vertical_speed_mps, r.vertical_accel_mps2)
        if ok and start.energy_j - r.energy_reserve_j < min_duration * r.transition_power_w:
            ok, reason = False, "insufficient_transition_energy"
        safety_permitted = ok
        if ok and self._action_draw("transition", segment.segment_id, start.sim_time,
                          start.pose.x, start.pose.y, requested.value) < r.transition_failure_probability:
            ok, reason = False, "transition_actuator_rejected"
        transition_trace = [self._sample()]
        exposure = 0.0
        status = None
        if not ok:
            status = (Status.TRANSITION_REJECTED, reason)
        else:
            self._state = replace(self._state, mode=phase, speed_mps=0.0)
            elapsed = 0.0
            distance = abs(target_z - start.pose.z)
            while abs(self._state.pose.z - target_z) > 1e-8:
                status = self._limits(end_time)
                if status:
                    break
                dt = min(self._duration(end_time, r.transition_power_w), min_duration - elapsed)
                elapsed += dt
                traveled, speed = motion_at(elapsed, distance, r.vertical_speed_mps, r.vertical_accel_mps2)
                new = Point(start.pose.x, start.pose.y,
                            start.pose.z + math.copysign(traveled, target_z - start.pose.z))
                moved, failure, e = self._step(new, speed,
                                               phase, dt, r.transition_power_w, segment.footprint_m, site=True)
                exposure += e
                transition_trace.append(self._sample())
                trace.append(self._sample())
                if not moved:
                    status = (Status.IMMOBILIZED, failure or "unsafe_transition")
                    break
            if not status:
                self._state = replace(self._state, mode=requested, speed_mps=0.0)
                transition_trace.append(self._sample())
                trace.append(self._sample())
            elif self._state.mission_status == "ACTIVE":
                # A partial transition cannot masquerade as a stable AIR/GROUND state.
                self._state = replace(self._state, mission_status="FAILED", mission_failure="unsafe_transition")
        result = TransitionResult(start.mode, requested, safety_permitted, start.sim_time, self._state.sim_time,
                                  start.energy_j - self._state.energy_j, tuple(transition_trace),
                                  "COMPLETED" if status is None else status[0].value,
                                  None if status is None else status[1], site_safe, ok)
        return result, status, exposure

    def _validate(self, segment: MacroSegment) -> None:
        s, r = self._state, self._scenario.robot
        if self._executing:
            raise RuntimeError("Only one macro owner may execute")
        if segment.frame != self._scenario.layout.frame:
            raise ValueError("Segment frame mismatch")
        if segment.plan_issue_time > s.sim_time + 1e-8:
            raise ValueError("Plan issue time cannot be in the future")
        if segment.footprint_m < r.footprint_m:
            raise ValueError("A macro cannot shrink the robot footprint")
        if math.hypot(segment.route[0].x - s.pose.x, segment.route[0].y - s.pose.y) > 1e-8:
            raise ValueError("Route must start at the actual current horizontal pose")
        expected_z = r.cruise_altitude_m if segment.desired_mode == Mode.AIR else 0.0
        if any(abs(p.z - expected_z) > 1e-8 for p in segment.route):
            raise ValueError("Phase 1 routes use ground or fixed cruise altitude")
        if any(result.segment_id == segment.segment_id for result in self._history):
            raise ValueError("Segment IDs must be unique within an episode")

    def execute_segment(self, segment: MacroSegment) -> ExecutionResult:
        self._validate(segment)
        self._executing = True
        try:
            return self._execute(segment)
        finally:
            self._executing = False

    def _execute(self, segment: MacroSegment) -> ExecutionResult:
        start = self._state
        r = self._scenario.robot
        end_time = start.sim_time + segment.max_duration_s
        trace = [self._sample()]
        transitions = []
        progress = exposure = 0.0
        status = None
        self._segment_issues: list[ForecastIssue] = []
        approved = segment.desired_mode
        if self._stopped or start.mission_status != "ACTIVE":
            status = (Status.ABORTED, "episode_terminal")
            approved = None
        if not status and self._state.mode != segment.desired_mode:
            event, status, e = self._transition(segment.desired_mode, end_time, segment, trace)
            transitions.append(event)
            exposure += e
            if not event.accepted_by_backend:
                approved = None
        max_speed = r.ground_speed_mps if segment.desired_mode == Mode.GROUND else r.air_speed_mps
        accel = r.ground_accel_mps2 if segment.desired_mode == Mode.GROUND else r.air_accel_mps2
        power = r.ground_power_w if segment.desired_mode == Mode.GROUND else r.air_power_w
        if not status:
            for leg, target in enumerate(segment.route[1:]):
                leg_start = self._state.pose
                distance = leg_start.distance(target)
                traction = 1.0
                if segment.desired_mode == Mode.GROUND:
                    traction -= r.ground_speed_noise * self._action_draw("traction",
                        segment.segment_id, self._state.sim_time, leg,
                        int(leg_start.x / self._scenario.layout.cell_m), int(leg_start.y / self._scenario.layout.cell_m))
                leg_speed = max_speed * traction
                leg_duration = motion_duration(distance, leg_speed, accel)
                elapsed = traveled_before = 0.0
                while self._state.pose.distance(target) > 1e-8:
                    status = self._limits(end_time)
                    if status or self._state.mission_status == "SUCCEEDED":
                        break
                    dt = min(self._duration(end_time, power), leg_duration - elapsed)
                    elapsed += dt
                    traveled, speed = motion_at(elapsed, distance, leg_speed, accel)
                    step = traveled - traveled_before
                    point = interpolate(leg_start, target, traveled / distance)
                    moved, failure, e = self._step(point, speed,
                                                   segment.desired_mode, dt, power, segment.footprint_m)
                    exposure += e
                    trace.append(self._sample())
                    if not moved:
                        status = (Status.IMMOBILIZED if self._state.mission_status == "FAILED" else Status.BLOCKED,
                                  failure or "blocked")
                        break
                    progress += step
                    traveled_before = traveled
                if status or self._state.mission_status == "SUCCEEDED":
                    break
        # A stationary control window is explicit, never inferred from timeout.
        hold_end = self._state.sim_time + segment.hold_duration_s
        while not status and self._state.mission_status == "ACTIVE" and self._state.sim_time < hold_end - 1e-8:
            status = self._limits(end_time)
            if status:
                break
            dt = min(self._duration(end_time, power), hold_end - self._state.sim_time)
            moved, failure, e = self._step(self._state.pose, 0.0, segment.desired_mode,
                                           dt, power, segment.footprint_m)
            exposure += e
            trace.append(self._sample())
            if not moved:
                status = (Status.IMMOBILIZED if self._state.mission_status == "FAILED" else Status.BLOCKED,
                          failure or "hold_site_unsafe")
        # Explicit stationary delivery service is charged to this macro.
        if not status and segment.desired_mode == Mode.GROUND and self._state.pose.distance(self._scenario.mission.delivery_target) <= self._scenario.mission.delivery_radius_m:
            while self._state.mission_status == "ACTIVE":
                status = self._limits(end_time)
                if status:
                    break
                dt = self._duration(end_time, power)
                moved, failure, e = self._step(self._state.pose, 0.0, Mode.GROUND,
                                               dt, power, segment.footprint_m)
                exposure += e
                trace.append(self._sample())
                if not moved:
                    status = (Status.IMMOBILIZED, failure or "delivery_site_unsafe")
                    break
        if status is None:
            status = self._limits(float("inf"))
        if status is None:
            status = (Status.COMPLETED, None)
        self._state = replace(self._state, speed_mps=0.0)
        trace.append(self._sample())
        duration = self._state.sim_time - start.sim_time
        result = ExecutionResult(self._episode_id, segment.segment_id, segment.desired_mode, approved,
                                 start.sim_time, self._state.sim_time, start.pose, self._state.pose,
                                 progress, max_speed, progress / duration if duration else 0.0,
                                 start.energy_j - self._state.energy_j, r.energy_model_id, exposure,
                                 tuple(transitions), tuple(trace), status[0], status[1],
                                 self._state.mission_status, self._state.delivery_time,
                                 tuple(self._segment_issues))
        self._history += (result,)
        return result
