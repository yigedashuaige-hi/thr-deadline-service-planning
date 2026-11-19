"""Independent temporal A* reference kernel; Generic kernel: no benchmark or THR search dependency.
No THR imports, inherited solver, forecast compiler, execution backend or RNG.
Immutable arcs represent the already shared public primitive model.
"""
from dataclasses import dataclass
from fractions import Fraction
import heapq,itertools,math
@dataclass(frozen=True)
class Arc:
    source: str
    target: str
    ticks: int
    energy: float
    rank: int
    token: str
@dataclass(frozen=True)
class Result:
    status: str
    reason: str
    cost: float | None
    finish: int | None
    tokens: tuple
    expanded: int
    work: dict | None = None

def solve(arcs,root,goal,start,deadline,budget,predicate,state_limit=3000):
    """Energy-optimal exact-time A*, then finish/rank; predicate in {True,False,None}.
    All relevant coverage and complete search are premises of a negative result.
    Quantization/tolerance must be applied by a future public-model adapter.
    """
    work=dict(generated=1,dominated=0,stale=0,point_checks=0,unsafe=0,uncovered=0,frontier_peak=1,deadline_pruned=0,energy_pruned=0)
    def result(*args): return Result(*args,work.copy())
    arcs=tuple(arcs)
    if any(a.ticks<0 or a.source==goal or (a.ticks==0 and a.target!=goal) or not math.isfinite(a.energy) or a.energy<0 for a in arcs):
        raise ValueError('Finite nonnegative costs; positive nonterminal time')
    ratios=[a.energy.as_integer_ratio() for a in arcs]
    denominator=max((d for n,d in ratios),default=1)
    costs=[n*(denominator//d) for n,d in ratios]
    out={};incoming={}
    for i,a in enumerate(arcs):out.setdefault(a.source,[]).append(i);incoming.setdefault(a.target,[]).append(i)
    def heuristic(time):
        h={goal:0};q=[(0,goal)]
        while q:
            d,v=heapq.heappop(q)
            if d!=h[v]:continue
            for i in incoming.get(v,()):
                a=arcs[i];new=d+(a.ticks if time else costs[i])
                if new<h.get(a.source,math.inf):h[a.source]=new;heapq.heappush(q,(new,a.source))
        return h
    ht,he=heuristic(True),heuristic(False)
    if root not in ht or start+ht[root]>deadline:return result('NOT_VIABLE','relaxed_deadline_or_connectivity',None,None,(),0)
    serial=itertools.count();rootkey=(root,start)
    best={rootkey:(0,())};q=[(he[root],start+ht[root],(),next(serial),root,start,0,())]
    incumbent=None;expanded=0;uncovered=False
    while q:
        bound,_,rank,_,v,t,g,path=heapq.heappop(q)
        if best.get((v,t))!=(g,rank):work["stale"]+=1;continue
        if incumbent is not None and bound>incumbent[0]:break
        if expanded>=state_limit:return result('UNKNOWN','state_limit',None,None,(),expanded)
        expanded+=1
        if v==goal:
            candidate=(g,t,rank,path)
            if incumbent is None or candidate[:3]<incumbent[:3]:incumbent=candidate
            continue
        for i in out.get(v,()):
            a=arcs[i];arrival=t+a.ticks
            if a.target not in ht or arrival+ht[a.target]>deadline:work["deadline_pruned"]+=1;continue
            if incumbent is not None and g+costs[i]+he[a.target]>incumbent[0]:continue
            ng=g+costs[i];nr=rank+(a.rank,);key=(a.target,arrival)
            if key in best and best[key]<=(ng,nr):work["dominated"]+=1;continue
            # Direct point-predicate callback: no safe-window compiler.
            work["point_checks"]+=1
            feasible=predicate(a,t)
            if feasible is None:uncovered=True;work["uncovered"]+=1;continue
            if not feasible:work["unsafe"]+=1;continue
            best[key]=(ng,nr)
            heapq.heappush(q,(ng+he[a.target],arrival+ht[a.target],nr,next(serial),a.target,arrival,ng,path+(a.token,)))
            work["generated"]+=1;work["frontier_peak"]=max(work["frontier_peak"],len(q))
    if incumbent is not None:
        g,t,rank,path=incumbent;cost=float(Fraction(g,denominator))
        if cost<=budget:return result('VIABLE','complete_sequence',cost,t,path,expanded)
    if uncovered:return result('UNKNOWN','coverage',None,None,(),expanded)
    return result('NOT_VIABLE','energy_or_no_sequence',None,None,(),expanded)
