"""THR-v3: exact-time resource labels with relaxed-graph admissible bounds.

No waiting action, interval-arrival dominance, goal change, or incumbent timeout
return. Float edge energy is accumulated as exact dyadic integers to make label
and objective comparisons independent of traversal summation order. An exhaustive
completed solve minimizes total public edge energy, then delivery nanosecond,
then original local action indices. v2's floating addition can resolve numerical
energy ties differently; v3 is an independent algorithm, not v2 trace equivalence.
"""
from dataclasses import dataclass
import heapq
import math
from hybrid_benchmark.contracts import Mode
from planners.thr.model import EPS, nanoseconds
from planners.thr.planner import _Solution, _StateLimit, PlannedStep, ViabilityLabel
from planners.thr_v2.planner import THRV2Planner

# Every finite nonnegative binary64 is an integer multiple of 2**-1074.
def energy_units(value):
    if not math.isfinite(value) or value < 0:
        raise ValueError('Nonnegative finite public edge cost required')
    n,d=value.as_integer_ratio()
    return n << (1074-(d.bit_length()-1))

@dataclass
class SearchWork:
    expanded: int = 0
    generated: int = 0
    unique_labels: int = 0
    exact_state_dominated: int = 0
    stale_queue: int = 0
    deadline_pruned: int = 0
    incumbent_pruned: int = 0
    unsafe_edges: int = 0
    uncovered_edges: int = 0
    frontier_peak: int = 0
    labels_ground: int = 0
    labels_air: int = 0
    relaxed_states: int = 0
    relaxed_edges: int = 0
    completed_witnesses: int = 0


def reverse_distances(edges,field):
    """Exact nonnegative relaxed path bounds; geometry/hazard may only remove edges."""
    reverse={}
    for src,arcs in edges.items():
        for edge,cost,ticks,index in arcs:
            target=(edge.target,edge.to_mode)
            reverse.setdefault(target,[]).append((src,cost if field=='energy' else ticks))
    end=('@delivered',Mode.GROUND)
    dist={end:0};queue=[(0,end)]
    while queue:
        cost,state=heapq.heappop(queue)
        if cost!=dist[state]:continue
        for prev,weight in reverse.get(state,()):
            new=cost+weight
            if prev not in dist or new<dist[prev]:
                dist[prev]=new;heapq.heappush(queue,(new,prev))
    return dist


class THRV3Planner(THRV2Planner):
    def __init__(self,modes=(Mode.GROUND,Mode.AIR),state_limit=3000):
        super().__init__(modes,state_limit)
        self.search_work=SearchWork()

    def plan(self,observation,graph):
        self.search_work=SearchWork()
        result=super().plan(observation,graph)
        from dataclasses import replace
        return replace(result,planner='thr_v3')

    def _backward(self,observation,model,evaluator,root):
        # Same public estimator and exact departure-window implementation as v2.
        # Relaxation includes even statically illegal transitions: a looser bound,
        # never an extra executable action. No forecast truth in the relaxation.
        work=self.search_work
        if getattr(model.graph,'execution_context',None) is not None:
            raise ValueError('v3 fast state abstraction does not certify HF heading context')
        root_key=(root,observation.robot.mode,nanoseconds(observation.sim_time))
        relaxed={}
        for vertex in model.graph.vertices:
            for mode in self.modes:
                state=(vertex.name,mode)
                arcs=model.edges(*state,0.,self.modes)
                relaxed[state]=tuple((e,energy_units(e.energy_j),nanoseconds(e.duration_s),i) for i,e in enumerate(arcs))
        h_energy=reverse_distances(relaxed,'energy')
        h_time=reverse_distances(relaxed,'time')
        work.relaxed_states=len(relaxed);work.relaxed_edges=sum(map(len,relaxed.values()))
        end=('@delivered',Mode.GROUND)
        # A root service prefix belongs only to the literal current root state.
        # Replace its bound with the remaining service, never add a second hold.
        root_arcs=None
        if observation.delivery_hold_s>0:
            arcs=model.edges(root,observation.robot.mode,observation.delivery_hold_s,self.modes)
            root_arcs=tuple((e,energy_units(e.energy_j),nanoseconds(e.duration_s),i) for i,e in enumerate(arcs))
            if root_arcs and all(e.kind=='SERVICE' for e,_,_,_ in root_arcs):
                h_energy[root_key[:2]]=min(c for e,c,t,i in root_arcs)
                h_time[root_key[:2]]=min(t for e,c,t,i in root_arcs)
        deadline=observation.mission.deadline_s
        def time_possible(tick,state):
            return state in h_time and (tick+h_time[state])/1e9<=deadline+EPS
        if not time_possible(root_key[2],root_key[:2]):
            work.deadline_pruned+=1
            return _Solution(),0,()
        # An exact key retains a single least-spent label (and action-rank tie).
        # Equal state/mode/time has identical remaining legal behavior and service
        # prefix. No statement is made about earlier/later arrival dominance.
        best={root_key:(0,())};paths={root_key:()}
        queue=[(h_energy[root_key[:2]],root_key[2]+h_time[root_key[:2]],(),0,root_key)]
        work.generated=work.unique_labels=1
        incumbent=None;solution=_Solution();uncertain=False;labels=[]
        while queue:
            work.frontier_peak=max(work.frontier_peak,len(queue))
            lower,optimistic_finish,rank,spent,key=heapq.heappop(queue)
            if best.get(key)!=(spent,rank):
                work.stale_queue+=1;continue
            if incumbent is not None and lower>incumbent[0]:
                work.incumbent_pruned+=len(queue)+1;break
            if work.expanded>=self.state_limit:raise _StateLimit()
            work.expanded+=1
            vertex,mode,tick=key;state=key[:2]
            work.labels_ground+=int(mode==Mode.GROUND);work.labels_air+=int(mode==Mode.AIR)
            path=paths[key]
            if state==end:
                candidate=(spent,tick,rank)
                if incumbent is None or candidate<incumbent:
                    incumbent=candidate
                    solution=_Solution(math.fsum(s.edge.energy_j for s in path),tick/1e9,path)
                    work.completed_witnesses+=1
                continue
            arcs=root_arcs if key==root_key and root_arcs is not None else relaxed.get(state,())
            for edge,cost,duration,index in arcs:
                arrival=tick+duration;target=(edge.target,edge.to_mode)
                if not time_possible(arrival,target):
                    work.deadline_pruned+=1;continue
                next_spent=spent+cost;bound=next_spent+h_energy[target]
                if incumbent is not None and bound>incumbent[0]:
                    work.incumbent_pruned+=1;continue
                new=(target[0],target[1],arrival);new_rank=rank+(index,)
                if new in best and best[new]<=(next_spent,new_rank):
                    work.exact_state_dominated+=1;continue
                feasible=evaluator.feasible(edge,tick/1e9)
                if feasible is None:
                    uncertain=True;work.uncovered_edges+=1;continue
                if not feasible:
                    work.unsafe_edges+=1;continue
                if new not in best:work.unique_labels+=1
                best[new]=(next_spent,new_rank)
                paths[new]=path+(PlannedStep(edge,tick/1e9,arrival/1e9),)
                heapq.heappush(queue,(bound,arrival+h_time[target],new_rank,next_spent,new))
                work.generated+=1
        # Expose prefix-label diagnostics separately: unlike v2 these are NOT
        # per-state backward cost-to-go viability certificates.
        solution=_Solution(solution.energy,solution.delivery,solution.steps,uncertain)
        return solution,work.expanded,tuple(labels)
