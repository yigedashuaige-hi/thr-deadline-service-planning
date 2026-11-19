"""Frozen25Hz development-derived transfer candidate, no actual feedback input.

Finite validation contract, not a universal NMPC/contact stability guarantee.
Both scalar upper bound and spatial occupancy project the SAME nominal trace.
"""
from dataclasses import dataclass
from .ground_envelope import GroundExecutionEnvelope,stationary_occupancy
from .nominal_ground import ground_trace,GroundLimits

MODEL_ID='hf-ddr-ground-envelope-v2'
TEMPORAL_S=.84
SPATIAL_M=.09

@dataclass(frozen=True,slots=True)
class ActuatorAwareGroundEnvelope(GroundExecutionEnvelope):
    temporal_s:float=TEMPORAL_S
    spatial_m:float=SPATIAL_M
    model_id:str=MODEL_ID

def ground_envelope_v2(route,entry_heading,limits=None):
    limits=limits or GroundLimits()
    return ActuatorAwareGroundEnvelope(ground_trace(route,entry_heading,limits),step_s=limits.step_s)

def stationary_occupancy_v2(point,duration,layout,footprint_m=.26):
    return stationary_occupancy(point,duration,layout,footprint_m,SPATIAL_M)
