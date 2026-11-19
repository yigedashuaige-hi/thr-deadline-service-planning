"""Small exhaustive oracles and public-contract regressions, no Gazebo imports."""
from dataclasses import replace
from types import SimpleNamespace
import math,random,unittest
from fractions import Fraction
from unittest.mock import patch
from hybrid_benchmark.contracts import Mode,Point,HazardEstimate
from hybrid_benchmark._runtime.backend import FastBackend
from hybrid_benchmark.thr_scenarios import mechanism_scenario,route_graph
from planners.thr.graph import RouteGraph,RouteVertex,RouteArc
from planners.thr.model import EstimatedEdge,Occupancy,ExecutionEstimate,ForecastOccupancy,nanoseconds
from planners.thr.planner import PlanStatus,_StateLimit
from planners.thr_v2 import THRV2Planner
from planners.thr_v3 import THRV3Planner,make_thr_v3
from planners.thr_v3.planner import energy_units
from hybrid_benchmark.planning_budget import planning_budget,PlanningTimeout
from planners.thr_v2.windows import SafeWindowOccupancy

G,A=Mode.GROUND,Mode.AIR
class Toy:
    def __init__(self,edges):
        names=sorted({v for v,m in edges})
        self.graph=SimpleNamespace(vertices=tuple(SimpleNamespace(name=v) for v in names))
        self.mapping=edges
    def edges(self,v,m,hold=0,modes=(G,A)):
        es=tuple(e for e in self.mapping.get((v,m),()) if e.to_mode in modes)
        if hold:es=tuple(replace(e,duration_s=max(0,e.duration_s-hold),energy_j=max(0,e.duration_s-hold)*2) if e.kind=='SERVICE' else e for e in es)
        return es

def edge(name,v,w,d,c,m=G,n=G,kind='MOVE'):
    return EstimatedEdge(name,kind,v,w,m,n,d,c,(Occupancy(0.,Point(0,0)),Occupancy(d,Point(0,0))))

def observation(deadline=5):
    return SimpleNamespace(sim_time=0.,robot=SimpleNamespace(mode=G),mission=SimpleNamespace(deadline_s=deadline),delivery_hold_s=0.)

# Deliberately separate exhaustive path recursion, without v3 bounds/dominance.
def oracle(model,evaluator,o,root='s'):
    solutions=[];unknown=False
    def visit(v,m,t,c,rank,steps):
        nonlocal unknown
        for i,e in enumerate(model.edges(v,m,o.delivery_hold_s if not steps else 0)):
            nt=t+nanoseconds(e.duration_s)
            if nt/1e9>o.mission.deadline_s+1e-7:continue
            f=evaluator.feasible(e,t/1e9)
            if f is None:unknown=True;continue
            if not f:continue
            nc=c+Fraction.from_float(e.energy_j);r=rank+(i,);path=steps+(e,)
            if e.kind=='SERVICE':solutions.append((nc,nt,r,path))
            else:visit(e.target,e.to_mode,nt,nc,r,path)
    visit(root,G,0,0,(),())
    return min(solutions,key=lambda x:x[:3]) if solutions else None,unknown

class Tests(unittest.TestCase):
    def check(self,model,evaluator,o):
        p=THRV3Planner();sol,expanded,_=p._backward(o,model,evaluator,'s')
        expected,uncertain=oracle(model,evaluator,o)
        self.assertEqual(bool(sol.steps),expected is not None)
        if expected:
            self.assertEqual(sum((Fraction.from_float(s.edge.energy_j) for s in sol.steps),Fraction()),expected[0])
            self.assertEqual(nanoseconds(sol.delivery),expected[1])
            self.assertEqual(tuple(s.edge.name for s in sol.steps),tuple(e.name for e in expected[3]))
        else:self.assertEqual(sol.unknown,uncertain)
        self.assertLessEqual(expanded,3000)
        return p,sol

    def test_random_exhaustive_hybrid_dynamic_resource_paths(self):
        rng=random.Random(9157)
        for case in range(96):
            es={}
            for v in ('s','x','g'):
                for m in (G,A):
                    arcs=[]
                    if v=='g' and m==G:arcs=[edge('service',v,'@delivered',.5,1,m,m,'SERVICE')]
                    else:
                        for w in ('s','x','g'):
                            if w!=v and rng.random()<.55:arcs.append(edge(v+w+m.value,v,w,rng.choice((.5,1.,1.5)),rng.choice((.1,.2,1.,2.)),m,m))
                        arcs.append(edge(v+m.value+'switch',v,v,.5,1,m,A if m==G else G,'TAKEOFF' if m==G else 'LAND'))
                    es[v,m]=tuple(arcs)
            allowed={(e.name,t):rng.random()>.25 for arcs in es.values() for e in arcs for t in range(9)}
            ev=SimpleNamespace(feasible=lambda e,t:allowed.get((e.name,round(t*2)),False))
            with self.subTest(case=case):self.check(Toy(es),ev,observation(3.5))

    def test_later_arrival_needed_no_free_wait_or_interval_dominance(self):
        es={('s',G):(edge('fast','s','x',1,1),edge('slow','s','x',2,2)),('x',G):(edge('window','x','g',1,1),),('g',G):(edge('service','g','@delivered',.5,1,kind='SERVICE'),)}
        ev=SimpleNamespace(feasible=lambda e,t:e.name!='window' or t>=2.)
        _,s=self.check(Toy(es),ev,observation());self.assertEqual(s.steps[0].edge.name,'slow')

    def test_same_time_lower_energy_and_mode_are_required(self):
        es={('s',G):(edge('expensive','s','x',1,7),edge('cheap','s','x',1,2),edge('air','s','x',1,1,G,A,'TAKEOFF')),('x',G):(edge('finish','x','g',1,1),),('x',A):(),('g',G):(edge('service','g','@delivered',.5,1,kind='SERVICE'),)}
        p,s=self.check(Toy(es),SimpleNamespace(feasible=lambda e,t:True),observation())
        self.assertEqual(s.steps[0].edge.name,'cheap')
        self.assertGreater(p.search_work.stale_queue,0)

    def test_deadline_equality_service_and_unknown_horizon(self):
        model=Toy({('s',G):(edge('finish','s','g',1,2),),('g',G):(edge('service','g','@delivered',.5,1,kind='SERVICE'),)})
        ev=SimpleNamespace(feasible=lambda e,t:True)
        self.check(model,ev,observation(1.5));p,s=self.check(model,ev,observation(1.49));self.assertFalse(s.steps)
        self.check(model,SimpleNamespace(feasible=lambda e,t:None),observation(3))

    def test_energy_units_exact_nonnegative_subnormal(self):
        self.assertEqual(energy_units(0.),0);self.assertEqual(energy_units(5e-324),1)
        self.assertEqual(energy_units(.5)*2,energy_units(1.))
        for x in (-1.,math.inf,math.nan):
            with self.assertRaises(ValueError):energy_units(x)

    def test_exact_energy_roundoff_rank_and_delivery_ties(self):
        es={('s',G):(edge('rounded_early','s','x',.5,.1),edge('exact_lower','s','g',1.5,.3)),('x',G):(edge('fraction','x','g',.5,.2),),('g',G):(edge('service','g','@delivered',.5,0,kind='SERVICE'),)}
        _,sol=self.check(Toy(es),SimpleNamespace(feasible=lambda e,t:True),observation())
        self.assertEqual(sol.steps[0].edge.name,'exact_lower')
        es['s',G]=(edge('slow_first','s','g',2,1),edge('fast_second','s','g',1,1))
        _,sol=self.check(Toy(es),SimpleNamespace(feasible=lambda e,t:True),observation())
        self.assertEqual(sol.steps[0].edge.name,'fast_second')
        es['s',G]=(edge('rank_first','s','g',1,1),edge('rank_second','s','g',1,1))
        _,sol=self.check(Toy(es),SimpleNamespace(feasible=lambda e,t:True),observation())
        self.assertEqual(sol.steps[0].edge.name,'rank_first')

    def test_incumbent_does_not_escape_cap_or_timeout(self):
        es={('s',G):(edge('quick_service','s','@delivered',1,1,kind='SERVICE'),edge('later_path','s','x',1.5,0)),('x',G):(edge('late_service','x','@delivered',1,1,kind='SERVICE'),)}
        p=THRV3Planner(state_limit=2)
        with self.assertRaises(_StateLimit):p._backward(observation(),Toy(es),SimpleNamespace(feasible=lambda e,t:True),'s')
        self.assertEqual(p.search_work.completed_witnesses,1)
        p=THRV3Planner()
        def feasible(e,t):
            if p.search_work.completed_witnesses:raise PlanningTimeout('after_incumbent')
            return True
        with self.assertRaises(PlanningTimeout):p._backward(observation(),Toy(es),SimpleNamespace(feasible=feasible),'s')
        self.assertEqual(p.search_work.completed_witnesses,1)
        o=FastBackend(mechanism_scenario('short_ground')).observe();g=route_graph(o)
        with patch.object(p,'_backward',side_effect=_StateLimit):
            r=p.plan(o,g)
        self.assertEqual(r.status,PlanStatus.UNKNOWN);self.assertFalse(r.steps);self.assertIsNone(r.required_energy_j)

    def test_none_on_proven_deadline_impossible_branch_is_not_false_unknown(self):
        model=Toy({('s',G):(edge('too_late','s','g',2,1),),('g',G):(edge('service','g','@delivered',1,1,kind='SERVICE'),)})
        p=THRV3Planner();s,_,_=p._backward(observation(2),model,SimpleNamespace(feasible=lambda e,t:None),'s')
        self.assertFalse(s.steps);self.assertFalse(s.unknown)
        s,_,_=p._backward(observation(4),model,SimpleNamespace(feasible=lambda e,t:None),'s')
        self.assertTrue(s.unknown)

    def test_nonzero_clock_partial_service_and_float_budget_eps(self):
        o=FastBackend(mechanism_scenario('short_ground')).observe();g=route_graph(o)
        goal=replace(o,sim_time=5.,robot=replace(o.robot,sim_time=5.,pose=o.mission.delivery_target),delivery_hold_s=.25)
        need=.25*goal.backend_capabilities.ground_power_w;reserve=goal.backend_capabilities.energy_reserve_j
        for delta,viable in ((0.,True),(-.5e-7,True),(-2e-7,False)):
            changed=replace(goal,robot=replace(goal.robot,energy_remaining_j=reserve+need+delta))
            r=THRV3Planner().plan(changed,g)
            self.assertEqual(r.status==PlanStatus.VIABLE,viable)
            if viable:self.assertEqual(r.delivery_time,5.25)

    def test_resource_exhaustion_remains_unknown_not_incumbent_success(self):
        b=FastBackend(mechanism_scenario('short_ground'));o=b.observe();g=route_graph(o)
        result=THRV3Planner(state_limit=1).plan(o,g)
        self.assertEqual((result.status,result.reason),(PlanStatus.UNKNOWN,'state_limit_reached'))

    def test_mechanisms_objective_and_full_witness_match_v2_when_comparable(self):
        for name in ('short_ground','closing_corridor','fire_airspace','landing_closes','static_multi_route','arrival_time_reversal','cross_modal_restoration'):
            with self.subTest(case=name):
                o=FastBackend(mechanism_scenario(name)).observe();g=route_graph(o)
                a=THRV2Planner().plan(o,g);b=THRV3Planner().plan(o,g)
                if a.reason=='state_limit_reached':continue
                self.assertEqual(a.status,b.status)
                if a.steps:
                    self.assertAlmostEqual(a.required_energy_j,b.required_energy_j,places=6)
                    self.assertAlmostEqual(a.delivery_time,b.delivery_time,places=7)
                    ev=ForecastOccupancy(o)
                    self.assertTrue(all(ev.feasible(s.edge,s.departure_time) for s in b.steps))

    def test_partial_service_energy_failure_terminal_unknown_and_forecast_invalidation(self):
        o=FastBackend(mechanism_scenario('short_ground')).observe();g=route_graph(o)
        p=THRV3Planner();r=p.plan(o,g);previous=p.evaluator
        goal=replace(o,robot=replace(o.robot,pose=o.mission.delivery_target),delivery_hold_s=.25)
        a=THRV2Planner().plan(goal,g);b=p.plan(goal,g)
        self.assertEqual(a.required_energy_j,b.required_energy_j);self.assertEqual(a.delivery_time,b.delivery_time)
        low=replace(o,robot=replace(o.robot,energy_remaining_j=1.))
        self.assertEqual(p.plan(low,g).reason,'energy_insufficient')
        self.assertEqual(p.plan(replace(o,mission_status='FAILED'),g).status,PlanStatus.NOT_VIABLE)
        self.assertEqual(p.plan(replace(o,robot=replace(o.robot,speed_mps=1.)),g).status,PlanStatus.UNKNOWN)
        closed=tuple(HazardEstimate(1,1,1,0) for _ in o.forecast.frames[0]);changed=replace(o,forecast=replace(o.forecast,frames=(closed,)*len(o.forecast.frames)))
        self.assertEqual(p.plan(changed,g).status,PlanStatus.NOT_VIABLE);self.assertIsNot(p.evaluator,previous)

    def test_timeout_cleanup_and_truth_isolation(self):
        b=FastBackend(mechanism_scenario('short_ground'));o=b.observe();g=route_graph(o);p=THRV3Planner()
        with patch.object(SafeWindowOccupancy,'_build',side_effect=PlanningTimeout('injected')):
            with self.assertRaises(PlanningTimeout),planning_budget():p.plan(o,g)
        with patch.object(b._hazard,'current_cells',side_effect=AssertionError('truth')),patch.object(b,'execute_segment',side_effect=AssertionError('action')):
            self.assertEqual(make_thr_v3().decide(o,g,'test').status.value,'ACTION')
        self.assertEqual(p.plan(o,g).status,PlanStatus.VIABLE)

if __name__=='__main__':unittest.main()
