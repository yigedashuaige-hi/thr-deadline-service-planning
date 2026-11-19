"""Explicit nonphysics Phase8C checks; no discovery/world/native imports."""
from dataclasses import replace,asdict
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import gzip,json,math,pickle,random,tempfile,unittest

from hybrid_benchmark.contracts import Mode
from hybrid_benchmark._runtime.backend import FastBackend
from hybrid_benchmark.thr_scenarios import mechanism_scenario,route_graph
from hybrid_benchmark.phase8c_study import planner,entries,CONDITIONS,METHODS
from hybrid_benchmark.phase8c_cc_fast import run
from planners.thr_v3.planner import THRV3Planner
from planners.thr_v3_ablation import THRV3AblationPlanner
from planners.thr.model import nanoseconds
from planners.thr.planner import _StateLimit,PlanStatus
from hybrid_benchmark.planning_budget import PlanningTimeout
from tests.test_thr_v3 import Toy,edge,observation,G,A

def exhaustive(model,ev,o):
    """Independent bounded path enumeration, exact rational costs, actual root."""
    answer=[]
    root_tick=nanoseconds(o.sim_time)
    def visit(v,m,t,c,r,path):
        for i,e in enumerate(model.edges(v,m,o.delivery_hold_s if not path else 0)):
            nt=t+nanoseconds(e.duration_s)
            if nt/1e9>o.mission.deadline_s+1e-7:continue
            if ev.feasible(e,t/1e9) is not True:continue
            item=(c+Fraction.from_float(e.energy_j),nt,r+(i,),path+(e,))
            if e.kind=='SERVICE':answer.append(item)
            else:visit(e.target,e.to_mode,nt,item[0],item[2],item[3])
    visit('s',o.robot.mode,root_tick,Fraction(),(),())
    return min(answer,key=lambda x:x[:3]) if answer else None

class Tests(unittest.TestCase):
    def test_all_switches_match_frozen_result_and_work(self):
        for name in ('short_ground','arrival_time_reversal','cross_modal_restoration','landing_closes'):
            o=FastBackend(mechanism_scenario(name)).observe();g=route_graph(o)
            p=THRV3Planner();q=THRV3AblationPlanner()
            a=p.plan(o,g);b=q.plan(o,g)
            self.assertEqual(replace(a,latency_ms=0),replace(b,latency_ms=0))
            self.assertEqual(p.search_work,q.search_work)

    def test_variant_exhaustive_oracle_dynamic_mode_time_and_exact_energy(self):
        rng=random.Random(823015)
        for case in range(96):
            edges={}
            for v in ('s','x','g'):
                for m in (G,A):
                    if v=='g' and m==G:
                        es=[edge('service',v,'@delivered',.5,.1,m,m,'SERVICE')]
                    else:
                        es=[edge(v+w+m.value,v,w,rng.choice((.5,1,1.5)),rng.choice((0.,.1,.2,1.)),m,m)
                            for w in ('s','x','g') if w!=v and rng.random()<.5]
                        es.append(edge(v+m.value+'transition',v,v,.5,.2,m,A if m==G else G,'TAKEOFF' if m==G else 'LAND'))
                    edges[v,m]=tuple(es)
            o=observation(4);o.sim_time=.5;o.robot.mode=G if case%2 else A
            table={(e.name,t):rng.random()>.3 for es in edges.values() for e in es for t in range(9)}
            ev=SimpleNamespace(feasible=lambda e,t:table.get((e.name,round(t*2)),False))
            expected=exhaustive(Toy(edges),ev,o)
            for flags in ({'dominance':False},{'bounds':False},{'incumbent_pruning':False},{}):
                p=THRV3AblationPlanner(**flags)
                with self.subTest(case=case,flags=flags):
                    sol,_,_=p._backward(o,Toy(edges),ev,'s')
                    self.assertEqual(bool(sol.steps),expected is not None)
                    if expected:
                        self.assertEqual(sum((Fraction.from_float(s.edge.energy_j) for s in sol.steps),Fraction()),expected[0])
                        self.assertEqual(nanoseconds(sol.delivery),expected[1])
                        self.assertEqual(tuple(s.edge.name for s in sol.steps),tuple(e.name for e in expected[3]))

    def test_no_dominance_retains_distinct_same_time_prefixes(self):
        model=Toy({('s',G):(edge('expensive','s','x',1,2),edge('cheap','s','x',1,1)),
                   ('x',G):(edge('service','x','@delivered',1,0,kind='SERVICE'),)})
        ev=SimpleNamespace(feasible=lambda e,t:True)
        p=THRV3AblationPlanner(dominance=False,incumbent_pruning=False)
        s,n,_=p._backward(observation(),model,ev,'s')
        self.assertEqual(s.steps[0].edge.name,'cheap');self.assertEqual(n,5)
        self.assertEqual(p.search_work.exact_state_dominated,0);self.assertEqual(p.search_work.stale_queue,0)

    def test_no_bounds_does_not_run_reverse_dijkstra(self):
        model=Toy({('s',G):(edge('late','s','g',2,1),),('g',G):(edge('service','g','@delivered',2,1,kind='SERVICE'),)})
        p=THRV3AblationPlanner(bounds=False)
        with patch('planners.thr_v3_ablation.planner.reverse_distances',side_effect=AssertionError('bound')):
            s,_,_=p._backward(observation(3),model,SimpleNamespace(feasible=lambda e,t:None),'s')
        self.assertTrue(s.unknown) # Less pruning can conservatively expose None.
        q=THRV3Planner();s,_,_=q._backward(observation(3),model,SimpleNamespace(feasible=lambda e,t:None),'s')
        self.assertFalse(s.unknown)

    def test_no_incumbent_runs_remaining_labels_keeps_final_optimum(self):
        model=Toy({('s',G):(edge('service','s','@delivered',1,1,kind='SERVICE'),edge('worse','s','x',1,2)),
                   ('x',G):(edge('finish','x','@delivered',1,1,kind='SERVICE'),)})
        p=THRV3AblationPlanner(incumbent_pruning=False)
        s,_,_=p._backward(observation(),model,SimpleNamespace(feasible=lambda e,t:True),'s')
        self.assertEqual(s.energy,1);self.assertEqual(p.search_work.incumbent_pruned,0)
        self.assertGreater(p.search_work.expanded,2)

    def test_partial_service_eps_forecast_and_caps_all_interventions(self):
        o=FastBackend(mechanism_scenario('short_ground')).observe();g=route_graph(o)
        goal=replace(o,sim_time=5,robot=replace(o.robot,pose=o.mission.delivery_target,sim_time=5),delivery_hold_s=.25)
        for method in METHODS[5:]:
            p=planner(method)
            r=p._planner.plan(goal,g);self.assertEqual(r.delivery_time,5.25)
            self.assertEqual(len(r.steps),1)
            p._planner.state_limit=1;r=p._planner.plan(o,g)
            self.assertEqual(r.status,PlanStatus.UNKNOWN);self.assertFalse(r.steps)
        for flags in ({'dominance':False},{'bounds':False},{'incumbent_pruning':False}):
            p=THRV3AblationPlanner(**flags)
            with self.assertRaises(PlanningTimeout):
                p._backward(observation(),Toy({('s',G):(edge('go','s','g',1,1),),('g',G):(edge('service','g','@delivered',1,1,kind='SERVICE'),)}),
                    SimpleNamespace(feasible=lambda e,t:(_ for _ in ()).throw(PlanningTimeout('injected'))),'s')

    def test_air_disabled_uses_frozen_core_no_air_or_transition_actions(self):
        from planners.thr_v3.planner import THRV3Planner
        o=FastBackend(mechanism_scenario('short_ground')).observe();g=route_graph(o)
        p=planner('thr_v3_air_disabled');self.assertIs(type(p._planner),THRV3Planner)
        self.assertEqual(p.configuration.modes,(G,))
        r=p._planner.plan(o,g)
        self.assertTrue(r.steps)
        self.assertTrue(all(s.edge.to_mode==G and s.edge.kind not in ('TAKEOFF','LAND') for s in r.steps))

    def test_registry_all_configs_same_budget_and_seeds(self):
        self.assertEqual(len(CONDITIONS),9);self.assertEqual(len(entries()),480)
        self.assertEqual(len(entries(True)),8)
        seeds=[s for _,e in entries()+entries(True) for s in asdict(e.seeds).values()]
        self.assertEqual(len(seeds),len(set(seeds)))
        for name in METHODS:
            p=planner(name);self.assertEqual(p.configuration.wall_time_cap_s,5.)
            self.assertEqual(p.configuration.state_limit,None if name=='bm_mcts' else 3000)
        p=planner('bm_mcts');self.assertEqual((p.configuration.simulations,p.configuration.max_depth,p.configuration.search_seed),(256,64,1729))

    def test_every_component_cap_and_wall_after_incumbent(self):
        model=Toy({('s',G):(edge('early','s','@delivered',1,1,kind='SERVICE'),edge('later','s','x',1.5,1)),
                   ('x',G):(edge('finish','x','@delivered',1,0,kind='SERVICE'),)})
        for flags in ({'dominance':False},{'bounds':False},{'incumbent_pruning':False}):
            p=THRV3AblationPlanner(state_limit=2,**flags)
            with self.assertRaises(_StateLimit):p._backward(observation(),model,SimpleNamespace(feasible=lambda e,t:True),'s')
            self.assertEqual(p.search_work.completed_witnesses,1)
            p=THRV3AblationPlanner(**flags)
            def feasible(e,t):
                if p.search_work.completed_witnesses:raise PlanningTimeout('after certified incumbent')
                return True
            with self.assertRaises(PlanningTimeout):p._backward(observation(),model,SimpleNamespace(feasible=feasible),'s')
            self.assertEqual(p.search_work.completed_witnesses,1)

    def test_zero_remaining_service_truth_isolation_and_air_root(self):
        backend=FastBackend(mechanism_scenario('short_ground'));o=backend.observe();g=route_graph(o)
        goal=replace(o,robot=replace(o.robot,pose=o.mission.delivery_target),delivery_hold_s=o.mission.delivery_hold_s)
        for method in METHODS[5:]:
            p=planner(method)
            r=p._planner.plan(goal,g)
            self.assertEqual(r.status,PlanStatus.VIABLE);self.assertEqual(r.delivery_time,o.sim_time)
            with patch.object(backend._hazard,'current_cells',side_effect=AssertionError('truth')),patch.object(backend,'execute_segment',side_effect=AssertionError('execution')):
                p.decide(o,g,'independent-test')
        air=replace(o,robot=replace(o.robot,mode=A))
        self.assertEqual(planner('thr_v3_air_disabled')._planner.plan(air,g).status,PlanStatus.UNKNOWN)

    def test_public_ground_bound_includes_service_and_refuses_air_root(self):
        import importlib.util
        spec=importlib.util.spec_from_file_location('public_ground_math',Path('results/paper1-thr-v3-adoption-v1/mechanisms.py'))
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        backend=FastBackend(mechanism_scenario('short_ground'));o=backend.observe();g=route_graph(o)
        with patch.object(backend._hazard,'current_cells',side_effect=AssertionError('truth')),patch.object(backend,'execute_segment',side_effect=AssertionError('execution')):
            value,scope=module.ground_relaxed(o,g)
        self.assertGreater(value,0);self.assertEqual(scope,'PUBLIC_MODEL_OPTIMISTIC_TIME_ONLY')
        goal=replace(o,robot=replace(o.robot,pose=o.mission.delivery_target),delivery_hold_s=.25)
        self.assertEqual(module.ground_relaxed(goal,g)[0],250000000)
        air=replace(o,robot=replace(o.robot,mode=A))
        self.assertEqual(module.ground_relaxed(air,g),(None,'NON_GROUND_ROOT'))

    def test_exception_persists_public_inputs_and_paid_planning_before_abort(self):
        p=planner('thr_v3')
        p.decide=lambda *a:(_ for _ in ()).throw(RuntimeError('controlled'))
        with tempfile.TemporaryDirectory(dir='results',prefix='phase8c-unit-') as d,patch('hybrid_benchmark.phase8c_study.planner',return_value=p):
            out=Path(d)/'raw'
            with self.assertRaisesRegex(RuntimeError,'controlled'):run(entries(True)[0][1],'charged-thr_v3',out)
            with gzip.open(out/'public_inputs.pkl.gz','rb') as f:self.assertEqual(len(pickle.load(f)),1)
            rows=[json.loads(s) for s in (out/'events.jsonl').read_text().splitlines()]
            self.assertTrue(any(r['event_type']=='exception' for r in rows))
            fees=[r['payload'] for r in rows if r['event_type']=='fee']
            self.assertIn('PLANNING',[r['category'] for r in fees])
            self.assertTrue(all(r['measured_ns']==r['paid_ns'] for r in fees))

if __name__=='__main__':unittest.main()
