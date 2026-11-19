"""Phase8C component interventions. Frozen v3 source remains unchanged.

The search body is the frozen v3 algorithm with three explicit switches. With
all switches enabled its result/work is checked against the frozen implementation.
Without dominance, each prefix has an independent id: no implicit path overwrite.
"""
import heapq,math
from hybrid_benchmark.contracts import Mode
from planners.thr.model import EPS,nanoseconds
from planners.thr.planner import _Solution,_StateLimit,PlannedStep
from planners.thr_v3.planner import THRV3Planner,energy_units,reverse_distances

class THRV3AblationPlanner(THRV3Planner):
    def __init__(self,modes=(Mode.GROUND,Mode.AIR),state_limit=3000,*,dominance=True,bounds=True,incumbent_pruning=True):
        super().__init__(modes,state_limit)
        self.dominance=dominance
        self.bounds=bounds
        self.incumbent_pruning=incumbent_pruning

    def _backward(self,observation,model,evaluator,root):
        # Same public estimator and exact departure-window implementation as v2.
        # Relaxation includes even statically illegal transitions: a looser bound,
        # never an extra executable action. No forecast truth in the relaxation.
        work=self.search_work
        if getattr(model.graph,'execution_context',None) is not None:
            raise ValueError('v3 fast state abstraction does not certify HF heading context')
        root_key=(root,observation.robot.mode,nanoseconds(observation.sim_time))
        serial=0
        if not self.dominance: root_key=root_key+(serial,)
        relaxed={}
        for vertex in model.graph.vertices:
            for mode in self.modes:
                state=(vertex.name,mode)
                arcs=model.edges(*state,0.,self.modes)
                relaxed[state]=tuple((e,energy_units(e.energy_j),nanoseconds(e.duration_s),i) for i,e in enumerate(arcs))
        end=('@delivered',Mode.GROUND)
        h_energy=reverse_distances(relaxed,'energy') if self.bounds else {s:0 for s in (*relaxed,end)}
        h_time=reverse_distances(relaxed,'time') if self.bounds else {s:0 for s in (*relaxed,end)}
        work.relaxed_states=len(relaxed);work.relaxed_edges=sum(map(len,relaxed.values()))
        end=('@delivered',Mode.GROUND)
        # A root service prefix belongs only to the literal current root state.
        # Replace its bound with the remaining service, never add a second hold.
        root_arcs=None
        if observation.delivery_hold_s>0:
            arcs=model.edges(root,observation.robot.mode,observation.delivery_hold_s,self.modes)
            root_arcs=tuple((e,energy_units(e.energy_j),nanoseconds(e.duration_s),i) for i,e in enumerate(arcs))
            if self.bounds and root_arcs and all(e.kind=='SERVICE' for e,_,_,_ in root_arcs):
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
            if self.incumbent_pruning and incumbent is not None and lower>incumbent[0]:
                work.incumbent_pruned+=len(queue)+1;break
            if work.expanded>=self.state_limit:raise _StateLimit()
            work.expanded+=1
            vertex,mode,tick=key[:3];state=key[:2]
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
                if self.incumbent_pruning and incumbent is not None and bound>incumbent[0]:
                    work.incumbent_pruned+=1;continue
                new=(target[0],target[1],arrival);new_rank=rank+(index,)
                if not self.dominance:
                    serial+=1;new=new+(serial,)
                if self.dominance and new in best and best[new]<=(next_spent,new_rank):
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
