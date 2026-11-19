"""Immutable public HF route-state metadata, never a physics certificate.

Only geometry, nominal heading/mode and the current observation binding live
here. No forecast, backend, callable, wheel/PI or future-feedback references.
Fast RouteGraph has no such metadata and retains its original interpretation.
"""
from dataclasses import dataclass
import math
from .contracts import Mode

def ground_arrival_heading_radius(length,xy_radius=.015,yaw_tolerance=.03):
    """Public geometry outer radius; not a physical transfer certificate."""
    if not all(type(x) in (int,float) and math.isfinite(x) for x in (length,xy_radius,yaw_tolerance)) or not 0<=xy_radius<length or yaw_tolerance<0:
        raise ValueError('Finite nondegenerate public geometry required')
    return yaw_tolerance+math.asin(xy_radius/length)

@dataclass(frozen=True,slots=True)
class RouteStateContext:
    vertex:str
    physical_vertex:str
    mode:Mode
    heading_rad:float
    def __post_init__(self):
        if (any(type(s) is not str or not s for s in (self.vertex,self.physical_vertex))
            or type(self.mode) is not Mode or self.mode not in (Mode.GROUND,Mode.AIR)):
            raise ValueError('Invalid public route context')
        if type(self.heading_rad) not in (int,float) or not math.isfinite(self.heading_rad):
            raise ValueError('Finite public heading required')
        if self.mode==Mode.AIR and self.heading_rad!=0.:
            raise ValueError('Frozen HF AIR reference yaw is zero')

@dataclass(frozen=True,slots=True)
class ContextTransition:
    source:str
    target:str
    from_mode:Mode
    to_mode:Mode
    def __post_init__(self):
        if (any(type(s) is not str or not s for s in (self.source,self.target))
            or any(type(m) is not Mode or m not in (Mode.GROUND,Mode.AIR) for m in (self.from_mode,self.to_mode))
            or self.from_mode==self.to_mode):
            raise ValueError('Literal public transition fields required')

@dataclass(frozen=True,slots=True)
class HFExecutionContext:
    states:tuple[RouteStateContext,...]
    transitions:tuple[ContextTransition,...]
    root:str
    episode_id:str
    observed_time_ns:int
    version:str='hf-public-heading-context-v1'
    certification:str='STRUCTURE_ONLY_NOT_PHYSICS_CERTIFIED'
    def __post_init__(self):
        if (any(type(s) is not str or not s for s in (self.root,self.episode_id))
            or type(self.version) is not str or self.version!='hf-public-heading-context-v1'
            or type(self.certification) is not str):
            raise ValueError('Literal public context fields required')
        if type(self.states) is not tuple or type(self.transitions) is not tuple:
            raise ValueError('Immutable context storage required')
        if any(type(s) is not RouteStateContext for s in self.states) or any(type(t) is not ContextTransition for t in self.transitions):
            raise ValueError('Public context must contain literal typed records only')
        names=[s.vertex for s in self.states]
        if len(set(names))!=len(names) or self.root not in names or type(self.observed_time_ns) is not int:
            raise ValueError('Unambiguous context root/time required')
        keys=[]
        for t in self.transitions:
            a,b=self.state(t.source),self.state(t.target)
            if (a.mode!=t.from_mode or b.mode!=t.to_mode or a.mode==b.mode or
                a.physical_vertex!=b.physical_vertex or
                (t.to_mode==Mode.GROUND and b.heading_rad!=0.)):
                raise ValueError('Invalid colocated takeoff/landing context mapping')
            keys.append((t.source,t.from_mode,t.to_mode))
        if len(set(keys))!=len(keys):raise ValueError('Ambiguous context transition')
        if any((s.vertex,s.mode,Mode.AIR if s.mode==Mode.GROUND else Mode.GROUND) not in keys for s in self.states):
            raise ValueError('Every public context needs its mode-transition mapping')
        if self.certification!='STRUCTURE_ONLY_NOT_PHYSICS_CERTIFIED':
            raise ValueError('Heading context cannot certify a physical envelope')
    def state(self,vertex):
        try:return next(s for s in self.states if s.vertex==vertex)
        except StopIteration:raise ValueError('Unknown public context vertex') from None
    def vertex_for(self,physical_vertex,mode,heading_rad=0.):
        found=[s.vertex for s in self.states if s.physical_vertex==physical_vertex and s.mode==mode
               and abs(math.remainder(s.heading_rad-heading_rad,2*math.pi))<=1e-12]
        if len(found)!=1:raise ValueError('Public heading context not unique')
        return found[0]
    def target(self,vertex,mode,target_mode):
        try:return next(t.target for t in self.transitions if (t.source,t.from_mode,t.to_mode)==(vertex,mode,target_mode))
        except StopIteration:raise ValueError('Missing public mode transition') from None
    def validate(self,observation,graph):
        if not hasattr(observation.backend_capabilities,'physics_model_id'):
            raise ValueError('HF execution context requires HF capabilities')
        root=self.state(self.root);p=graph.point(self.root);r=observation.robot
        if (self.episode_id!=observation.episode_id or self.observed_time_ns!=round(observation.sim_time*1e9)
            or root.mode!=r.mode or math.hypot(p.x-r.pose.x,p.y-r.pose.y)>1e-8
            or (root.mode==Mode.GROUND and abs(math.remainder(root.heading_rad-observation.backend_capabilities.ground_entry_heading_rad,2*math.pi))>1e-12)):
            raise ValueError('stale HF public execution context; rebuild from current observation')
        if {s.vertex for s in self.states}!={v.name for v in graph.vertices}:
            raise ValueError('Incomplete public route context')
        for t in self.transitions:
            if graph.point(t.source)!=graph.point(t.target):raise ValueError('Transition cannot move XY or teleport')
        for a in graph.arcs:
            source,target=self.state(a.source),self.state(a.target)
            if a.modes!=(source.mode,) or target.mode!=source.mode:
                raise ValueError('Context traversal must preserve mode')
            if source.mode==Mode.GROUND:
                p,q=graph.point(a.source),graph.point(a.target)
                bearing=math.atan2(q.y-p.y,q.x-p.x)
                if abs(math.remainder(target.heading_rad-bearing,2*math.pi))>1e-12:
                    raise ValueError('Ground traversal arrival heading disagrees with public geometry')

