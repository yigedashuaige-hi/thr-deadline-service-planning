"""Planner-safe value contracts. No runtime imports, callbacks or mutable maps."""
from dataclasses import dataclass
from enum import Enum
import math
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from .scenario import Scenario


class Mode(str, Enum):
    GROUND = "GROUND"
    AIR = "AIR"
    TAKEOFF = "TAKEOFF"
    LANDING = "LANDING"


class Status(str, Enum):
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"
    TRANSITION_REJECTED = "TRANSITION_REJECTED"
    IMMOBILIZED = "IMMOBILIZED"
    DEADLINE_EXPIRED = "DEADLINE_EXPIRED"
    ABORTED = "ABORTED"


@dataclass(frozen=True, slots=True)
class Point:
    x: float
    y: float
    z: float = 0.0

    def __post_init__(self):
        if not all(math.isfinite(v) for v in (self.x, self.y, self.z)):
            raise ValueError("Coordinates must be finite SI values")

    def distance(self, other: "Point") -> float:
        return math.dist((self.x, self.y, self.z), (other.x, other.y, other.z))


@dataclass(frozen=True, slots=True)
class MissionSpec:
    start: Point
    delivery_target: Point
    deadline_s: float
    delivery_radius_m: float = 0.25
    delivery_hold_s: float = 0.5
    payload_rule: str = "ground_stationary_hold"
    success_rule: str = "delivery_confirmed_at_or_before_deadline"
    failure_rule: str = "deadline_or_energy_exhaustion_or_unsafe_transition"

    def __post_init__(self):
        values = (self.deadline_s, self.delivery_radius_m, self.delivery_hold_s)
        if not all(math.isfinite(v) and v > 0 for v in values):
            raise ValueError("Mission times/radius must be finite and positive")
        if self.start.z != 0 or self.delivery_target.z != 0:
            raise ValueError("Delivery is a ground service event")
        if (self.payload_rule, self.success_rule, self.failure_rule) != (
            "ground_stationary_hold", "delivery_confirmed_at_or_before_deadline",
            "deadline_or_energy_exhaustion_or_unsafe_transition",
        ):
            raise ValueError("Unsupported mission semantics")


@dataclass(frozen=True, slots=True)
class Obstacle:
    x_min: float
    y_min: float
    x_max: float
    y_max: float
    height_m: float

    def __post_init__(self):
        if not all(math.isfinite(v) for v in (self.x_min, self.y_min, self.x_max, self.y_max, self.height_m)):
            raise ValueError("Obstacle dimensions must be finite")
        if self.x_min >= self.x_max or self.y_min >= self.y_max or self.height_m < 0:
            raise ValueError("Invalid obstacle box")


@dataclass(frozen=True, slots=True)
class TransitionSite:
    """Public circular surface usable for both takeoff and landing."""
    center: Point
    radius_m: float

    def __post_init__(self):
        if self.center.z != 0 or not math.isfinite(self.radius_m) or self.radius_m <= 0:
            raise ValueError("Transition sites need a ground center and positive radius")


@dataclass(frozen=True, slots=True)
class Layout:
    width_m: float
    height_m: float
    cell_m: float
    obstacles: tuple[Obstacle, ...] = ()
    frame: str = "episode_map_m"
    # Empty preserves the Phase 1–3 development layouts' free-surface policy.
    transition_sites: tuple[TransitionSite, ...] = ()

    def __post_init__(self):
        if not isinstance(self.obstacles, tuple) or not all(isinstance(o, Obstacle) for o in self.obstacles):
            raise ValueError("Layout obstacles must be an immutable tuple")
        if not all(math.isfinite(v) and v > 0 for v in (self.width_m, self.height_m, self.cell_m)):
            raise ValueError("Layout dimensions must be positive")
        if not self.frame:
            raise ValueError("Layout must declare a frame")
        if not isinstance(self.transition_sites, tuple) or not all(isinstance(s, TransitionSite) for s in self.transition_sites):
            raise ValueError("Transition sites must be an immutable tuple")

    @property
    def nx(self) -> int:
        return int(round(self.width_m / self.cell_m))

    @property
    def ny(self) -> int:
        return int(round(self.height_m / self.cell_m))


@dataclass(frozen=True, slots=True)
class HazardEstimate:
    fire: float
    smoke: float
    collapse_probability: float
    uncertainty: float


@dataclass(frozen=True, slots=True)
class ForecastSnapshot:
    forecast_id: str
    issue_time: float
    valid_times: tuple[float, ...]
    layout: Layout
    # Each immutable frame is row-major y * nx + x. No truth/issuer reference.
    frames: tuple[tuple[HazardEstimate, ...], ...]
    model_version: str
    source_observation_ids: tuple[str, ...]
    ground_fire_limit: float
    air_fire_limit: float
    air_smoke_limit: float
    landing_fire_limit: float
    collapse_limit: float

    def __post_init__(self):
        if (not isinstance(self.valid_times, tuple) or len(self.valid_times) < 2 or
            not isinstance(self.frames, tuple) or len(self.frames) != len(self.valid_times) or
            not isinstance(self.source_observation_ids, tuple)):
            raise ValueError("Forecast storage must be immutable and dimensionally consistent")
        if not math.isfinite(self.issue_time) or self.issue_time < 0 or self.valid_times[0] != self.issue_time:
            raise ValueError("Invalid forecast issue time")
        step = self.valid_times[1] - self.valid_times[0]
        if step <= 0 or any(not math.isfinite(t) or abs(t - (self.issue_time + k * step)) > 1e-7
                            for k, t in enumerate(self.valid_times)):
            raise ValueError("Forecast samples must be a regular increasing time grid")
        for frame in self.frames:
            if not isinstance(frame, tuple) or len(frame) != self.layout.nx * self.layout.ny:
                raise ValueError("Forecast frame must be an immutable full grid")
            if not all(isinstance(c, HazardEstimate) for c in frame):
                raise ValueError("Forecast frames contain estimate values only")

    def query(self, point: Point, time: float) -> HazardEstimate:
        if not self.valid_times[0] <= time <= self.valid_times[-1]:
            raise ValueError("Forecast query outside issued validity window")
        if not (0 <= point.x < self.layout.width_m and 0 <= point.y < self.layout.height_m):
            raise ValueError("Forecast query outside layout")
        # Use the more conservative of adjacent issued frames, never reissue.
        index = min(int((time - self.issue_time) / (self.valid_times[1] - self.valid_times[0]) + 1e-8), len(self.frames) - 1)
        cell = int(point.y / self.layout.cell_m) * self.layout.nx + int(point.x / self.layout.cell_m)
        a = self.frames[index][cell]
        b = self.frames[min(index + 1, len(self.frames) - 1)][cell]
        return HazardEstimate(max(a.fire, b.fire), max(a.smoke, b.smoke),
                              max(a.collapse_probability, b.collapse_probability),
                              max(a.uncertainty, b.uncertainty))

    def feasible(self, route: tuple[Point, ...], start_time: float, end_time: float,
                 mode: Mode, footprint_m: float = 0.15, landing: bool = False) -> bool:
        """Check swept occupancy in time; conservative raster approximation."""
        from .geometry import occupancy_samples, static_feasible, footprint_cells, transition_site_feasible
        if not route or end_time < start_time or footprint_m <= 0:
            raise ValueError("Invalid forecast occupancy request")
        if start_time < self.issue_time or end_time > self.valid_times[-1]:
            return False
        for point, time in occupancy_samples(route, start_time, end_time,
                                              min(self.layout.cell_m / 4, footprint_m / 2), 0.1):
            if not static_feasible(self.layout, point, footprint_m):
                return False
            if landing and not transition_site_feasible(self.layout, point, footprint_m):
                return False
            for cell in footprint_cells(self.layout, point, footprint_m):
                sample = Point((cell % self.layout.nx + 0.5) * self.layout.cell_m,
                               (cell // self.layout.nx + 0.5) * self.layout.cell_m, point.z)
                try:
                    h = self.query(sample, time)
                except ValueError:
                    return False
                if landing or mode == Mode.GROUND:
                    limit = self.landing_fire_limit if landing else self.ground_fire_limit
                    if h.fire >= limit or h.collapse_probability >= self.collapse_limit:
                        return False
                elif h.fire >= self.air_fire_limit or h.smoke >= self.air_smoke_limit:
                    return False
        return True


@dataclass(frozen=True, slots=True)
class MacroSegment:
    segment_id: str
    desired_mode: Mode
    route: tuple[Point, ...]
    max_duration_s: float
    plan_issue_time: float
    footprint_m: float = 0.15
    frame: str = "episode_map_m"
    hold_duration_s: float = 0.0

    def __post_init__(self):
        if self.desired_mode not in (Mode.GROUND, Mode.AIR):
            raise ValueError("Macro mode must be GROUND or AIR")
        if not self.segment_id or not isinstance(self.route, tuple) or not self.route:
            raise ValueError("A named immutable polyline is required")
        if not all(isinstance(p, Point) for p in self.route):
            raise ValueError("Polyline must contain Points")
        if not all(math.isfinite(v) for v in (self.max_duration_s, self.plan_issue_time, self.footprint_m, self.hold_duration_s)):
            raise ValueError("Segment parameters must be finite")
        if self.max_duration_s <= 0 or self.footprint_m <= 0 or self.plan_issue_time < 0 or self.hold_duration_s < 0:
            raise ValueError("Invalid segment time or footprint")


@dataclass(frozen=True, slots=True)
class StateSample:
    sim_time: float
    pose: Point
    mode: Mode
    speed_mps: float
    energy_remaining_j: float


@dataclass(frozen=True, slots=True)
class TransitionResult:
    from_mode: Mode
    to_mode: Mode
    accepted_by_safety: bool
    start_time: float
    end_time: float
    energy_used_j: float
    phase_trace: tuple[StateSample, ...]
    outcome: str
    reason: str | None
    measured_site_safe: bool
    accepted_by_backend: bool


@dataclass(frozen=True, slots=True)
class ForecastIssue:
    forecast_id: str
    issue_time: float
    model_version: str
    source_observation_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    episode_id: str
    segment_id: str
    requested_mode: Mode
    approved_mode: Mode | None
    start_time: float
    end_time: float
    start_pose: Point
    end_pose: Point
    progress_m: float
    commanded_speed_mps: float
    actual_average_speed_mps: float
    energy_used_j: float
    energy_model_id: str
    hazard_exposure: float
    transition_events: tuple[TransitionResult, ...]
    actual_mode_trace: tuple[StateSample, ...]
    terminal_status: Status
    failure_reason: str | None
    mission_status: str
    delivery_time: float | None
    forecast_issues: tuple[ForecastIssue, ...] = ()
    schema_version: str = "hybrid-benchmark-v1"


@dataclass(frozen=True, slots=True)
class BackendCapabilities:
    backend_id: str
    energy_model_id: str
    ground_speed_mps: float
    air_speed_mps: float
    ground_accel_mps2: float
    air_accel_mps2: float
    vertical_speed_mps: float
    cruise_altitude_m: float
    footprint_m: float
    energy_reserve_j: float
    snapshot_supported: bool
    vertical_accel_mps2: float = 3.0
    ground_power_w: float = 25.0
    air_power_w: float = 180.0
    transition_power_w: float = 210.0
    integration_step_s: float = 0.1
    ground_speed_noise: float = 0.1


@dataclass(frozen=True, slots=True)
class PlannerObservation:
    episode_id: str
    sim_time: float
    mission: MissionSpec
    robot: StateSample
    forecast: ForecastSnapshot
    route_layout: Layout
    backend_capabilities: BackendCapabilities
    history: tuple[ExecutionResult, ...]
    mission_status: str
    delivery_time: float | None
    schema_version: str = "hybrid-benchmark-v1"
    delivery_hold_s: float = 0.0


class ExecutionBackend(Protocol):
    """Trusted owner interface; planners consume observe() values only."""
    def reset(self, scenario: "Scenario", episode_id: str) -> None: ...
    def observe(self) -> PlannerObservation: ...
    def execute_segment(self, segment: MacroSegment) -> ExecutionResult: ...
    def capabilities(self) -> BackendCapabilities: ...
    def stop(self) -> None: ...
