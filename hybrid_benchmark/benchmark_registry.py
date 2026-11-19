"""Predeclared pools. No algorithm runs, outcome filtering, or test replacement."""
from dataclasses import dataclass
from enum import Enum
from .scenario import Seeds


LEGACY_BENCHMARK_VERSION = "dynamic-hybrid-rescue-v1"
BENCHMARK_VERSION = "dynamic-hybrid-rescue-v2"
BENCHMARK_VERSIONS = (LEGACY_BENCHMARK_VERSION, BENCHMARK_VERSION)
FAMILIES = ("control", "dynamic_multi_route", "cross_modal", "transition_constrained")
TOPOLOGIES = ("parallel", "ladder")
OOD_DIMENSIONS = ("topology_scale", "hazard_rate", "forecast_noise", "ground_traction", "battery_capacity")
MISSION_WINDOWS_S = (18.0, 30.0, 45.0)


class Split(str, Enum):
    DEVELOPMENT = "benchmark-development"
    FORMAL = "held-out-formal-candidate"
    OOD = "ood-candidate"


@dataclass(frozen=True, slots=True)
class BenchmarkEntry:
    instance_id: str
    split: Split
    family: str
    topology: str
    seeds: Seeds
    mission_window: int
    scale: int = 1
    ood_dimension: str | None = None
    version: str = BENCHMARK_VERSION

    def __post_init__(self):
        if (not isinstance(self.split, Split) or self.family not in FAMILIES or
            self.topology not in TOPOLOGIES or self.mission_window not in range(3) or
            self.scale not in (1, 2, 3) or self.version not in BENCHMARK_VERSIONS):
            raise ValueError("Unsupported benchmark specification")
        if (self.split == Split.OOD and self.ood_dimension not in OOD_DIMENSIONS) or (
                self.split != Split.OOD and self.ood_dimension is not None):
            raise ValueError("OOD dimensions belong only to the OOD candidate pool")


def registry(split: Split = Split.DEVELOPMENT, per_family: int | None = None, *,
             version: str = BENCHMARK_VERSION) -> tuple[BenchmarkEntry, ...]:
    """Default 16 development / 32 held-out / 20 one-axis OOD candidates.

    Scaling adds indices in the SAME fixed enumeration, never selects by outcome.
    Splits use disjoint seeds on all four axes. Up to 1000 indices per family.
    v1 is preserved exactly. v2 keeps the same seed addresses (no resampling or
    filtering), with version-qualified IDs and a physics-scaled mission window.
    """
    split = Split(split)
    if version not in BENCHMARK_VERSIONS:
        raise ValueError("Unsupported benchmark version")
    count = per_family if per_family is not None else {
        Split.DEVELOPMENT: 4, Split.FORMAL: 8, Split.OOD: 5}[split]
    if type(count) is not int or not 1 <= count <= 1000:
        raise ValueError("per_family must be in [1, 1000]")
    base = {Split.DEVELOPMENT: 100_000, Split.FORMAL: 200_000, Split.OOD: 300_000}[split]
    entries = []
    for fi, family in enumerate(FAMILIES):
        for index in range(count):
            key = base + fi * 4000 + index * 4
            dimension = OOD_DIMENSIONS[index % len(OOD_DIMENSIONS)] if split == Split.OOD else None
            name = f"{split.value}/{family}/{index:04d}"
            if version != LEGACY_BENCHMARK_VERSION:
                name = f"{version}/{name}"
            entries.append(BenchmarkEntry(
                name, split, family,
                TOPOLOGIES[index % 2], Seeds(key, key + 1, key + 2, key + 3),
                index % 3, 3 if dimension == "topology_scale" else 1, dimension, version))
    return tuple(entries)


def lookup(instance_id: str) -> BenchmarkEntry:
    for version in BENCHMARK_VERSIONS:
        for split in Split:
            for entry in registry(split, version=version):
                if entry.instance_id == instance_id:
                    return entry
    raise ValueError("Instance is outside the default registry")
