"""E1 independent synthetic/development correctness; no formal performance inputs."""
import unittest,random,inspect,math
from dataclasses import replace,asdict
from unittest.mock import patch
from e1_public.design import entries,generate
from e1_public.environment import Backend,Hazard,issue,Estimate,Snapshot,Region,Spec,Prediction
from e1_public.occupancy import Direct,Windows,allowed
from e1_public.methods import Method,clone
from hybrid_benchmark.contracts import Point,Mode
from hybrid_benchmark.scenario import Seeds
from planners.thr.model import ExecutionEstimate
from planners.temporal_astar.search import Arc,solve

class EnvironmentTests(unittest.TestCase):
    def test_matrix_independent_streams_and_balance(self):
        pools=[entries(s) for s in ('main','degradation','development','mechanism')]
        self.assertEqual(list(map(len,pools)),[576,96,8,24])
        seeds=[v for es in pools for e in es for v in asdict(e.entry.seeds).values()]
        self.assertEqual(len(seeds),len(set(seeds)))
        from collections import Counter
        self.assertEqual(set(Counter((x.category,x.entry.topology,x.entry.mission_window,x.entry.scale,x.intensity) for x in pools[0]).values()),{4})
    def test_intensity_changes_process_not_only_unused_amplitude(self):
        for x in entries('development-v2'):
            a=generate(replace(x,intensity='low')).scenario.hazard.regions
            b=generate(replace(x,intensity='high')).scenario.hazard.regions
            self.assertEqual(len(a),len(b))
            for lo,hi in zip(a,b):
                self.assertLess(lo.active_s,hi.active_s)
                self.assertEqual(lo.period_s,hi.period_s)
                self.assertLess(hi.active_s,hi.period_s)
                self.assertLess(lo.intensity,hi.intensity)
                self.assertEqual(lo.onset_s,hi.onset_s)
    def test_generator_replay_and_truth_forecast_split(self):
        for x in entries('development'):
            a=generate(x);b=generate(x);self.assertEqual(a,b)
            c=generate(x,'degraded');self.assertEqual(a.scenario.hazard,c.scenario.hazard)
            self.assertEqual(a.scenario.robot,c.scenario.robot);self.assertEqual(a.graph,c.graph)
            h=Hazard(a.scenario.layout,a.scenario.hazard,1);h.advance(3)
            # For fixed observations, truth seed cannot enter issue().
            f=issue(h.current_cells(),3,a.scenario.layout,a.scenario.hazard,a.scenario.forecast,99)
            h._seed=100000000
            q=issue(h.current_cells(),3,a.scenario.layout,a.scenario.hazard,a.scenario.forecast,99)
            self.assertEqual(f,q);self.assertFalse(hasattr(f,'_hazard'));self.assertFalse(hasattr(f,'seed'))
            self.assertNotIn('hazard_seed',inspect.getsource(issue))
    def test_temporal_recovery_and_permanent_collapse(self):
        x=entries('development')[4];g=generate(x);h=Hazard(g.scenario.layout,g.scenario.hazard,2)
        phases=[];ever=set()
        for tick in range(1,601):
            h.advance(tick*.1)
            now={i for i,c in enumerate(h.current_cells()) if c.collapsed}
            self.assertTrue(ever<=now);ever=now
            phases.append(any(c.road_closed for c in h.current_cells()))
        self.assertTrue(any(phases));self.assertTrue(any(a and not b for a,b in zip(phases,phases[1:])))
        with self.assertRaises(ValueError):h.advance(0)
    def test_spatial_regional_correlation(self):
        x=entries('development')[2];g=generate(x);h=Hazard(g.scenario.layout,g.scenario.hazard,11)
        r=g.scenario.hazard.regions[0]
        # Same x/region/front level, distinct adjacent y cells: exact common multiplier.
        h.advance(r.onset_s+3)
        a=[(i,c) for i,c in enumerate(h.current_cells()) if c.fire>0 and int(i%g.scenario.layout.nx)==int((r.x_min+r.x_max)/2)]
        self.assertGreaterEqual(len(a),2);self.assertEqual(a[0][1].fire,a[1][1].fire)
    def test_default_and_degraded_same_truth_initial_public_shared(self):
        for x in entries('development'):
            a,b=Backend(generate(x).scenario),Backend(generate(x,'degraded').scenario)
            for t in (0.,4.,13.):
                a._hazard.advance(t);b._hazard.advance(t)
                self.assertEqual(a._hazard.current_cells(),b._hazard.current_cells())
            o=a.observe()
            for name in ('THR-Full','THR-Direct','TD-Astar-Direct','TD-Astar-Windows','BM-MCTS-style','Forward','Ground-only-THR'):
                # Creating adapters cannot mutate their shared observation.
                Method(name);self.assertIs(o.forecast,a.observe().forecast)
    def test_current_checks_extended_channels_and_mode(self):
        x=entries('development')[4];g=generate(x);b=Backend(g.scenario);h=b._hazard
        from e1_public.environment import Cell
        r=g.scenario.hazard.regions[0];p=Point(r.x_min+.5,7)
        c=int(p.y)*h._layout.nx+int(p.x)
        for field,mode,site,reason in [('road_closed',Mode.GROUND,False,'temporary_road_closure'),('airspace_closed',Mode.AIR,False,'temporary_airspace_closure')]:
            cells=list(h._cells);cells[c]=replace(Cell(),**{field:True});h._cells=tuple(cells)
            self.assertEqual(h.check_current(p,.15,mode,site)[1],reason)
        est=Estimate(0,0,0,0,0,0,1)
        self.assertFalse(allowed(est,b.observe().forecast,Mode.GROUND,True));self.assertTrue(allowed(est,b.observe().forecast,Mode.GROUND,False))
    def test_direct_window_nonmonotone_boundaries_alias_and_all_channels(self):
        x=entries('development')[0];g=generate(x);o=Backend(g.scenario).observe();f=o.forecast
        times=tuple(k*.5 for k in range(41))
        fields=('fire','smoke','collapse_probability','road_probability','airspace_probability','site_probability')
        rng=random.Random(5991729)
        for field in fields:
            frames=tuple(tuple(replace(Estimate(0,0,0,0),**{field:1. if k%9 in (3,4,7) else 0.}) for _ in f.frames[0]) for k in range(len(times)))
            q=replace(o,forecast=replace(f,forecast_id='same-id',valid_times=times,frames=frames))
            direct,windows=Direct(q),Windows(q);model=ExecutionEstimate(q,g.graph)
            edges=list(model.edges('start',Mode.GROUND))+list(model.edges('start',Mode.AIR))+list(model.edges('goal',Mode.GROUND,.25))
            departures=[-.000000101,-.0000001,0.,.12345678912,19.999999999,20.,20.000000101]+[round(rng.uniform(0,12),9) for _ in range(12)]
            for e in edges:
                for off in (e.occupancy[0].offset_s,e.occupancy[-1].offset_s):
                    for t in (1.5,2.5,3.5,4.,9.):
                        z=round((t-.5e-8-off)*1e9)
                        departures.extend((z+d)/1e9 for d in (-2,-1,0,1,2))
            for t in departures:
                for e in edges:self.assertEqual(direct.feasible(e,t),windows.feasible(e,t),(field,e.name,t))
            self.assertGreater(windows.work.general_fallbacks,0)
    def test_e1_search_mechanism_same_path_and_work(self):
        # Both topologies, C0–C3. All are development, never formal entries.
        for x in entries('development'):
            g=generate(x);b=Backend(g.scenario)
            # Frozen algorithms must always run inside the same5s public budget.
            from hybrid_benchmark.planning_budget import planning_budget
            for a,c in [('THR-Full','THR-Direct'),('TD-Astar-Direct','TD-Astar-Windows')]:
                p,q=Method(a),Method(c)
                with planning_budget():d=p.decide(b.observe(),g.graph,'test')
                with planning_budget():e=q.decide(b.observe(),g.graph,'test')
                self.assertEqual(p.signature(d),q.signature(e),(x.category,x.entry.topology,a))
    def test_frozen_objects_unchanged_and_no_wait(self):
        from planners.thr_v2.planner import THRV2Planner
        from planners.thr_v2.windows import SafeWindowOccupancy
        from planners.temporal_astar import TemporalAStar
        from planners.thr.model import ForecastOccupancy
        for name in ('THR-Direct','TD-Astar-Windows','Forward','BM-MCTS-style'):Method(name)
        self.assertIs(THRV2Planner.plan.__globals__['SafeWindowOccupancy'],SafeWindowOccupancy)
        self.assertIs(TemporalAStar.decide.__globals__['ForecastOccupancy'],ForecastOccupancy)
        g=generate(entries('development')[0]);o=Backend(g.scenario).observe();m=ExecutionEstimate(o,g.graph)
        self.assertNotIn('WAIT',{e.kind for v in g.graph.vertices for mode in (Mode.GROUND,Mode.AIR) for e in m.edges(v.name,mode)})
    def test_independent_small_graph_exhaustive_oracle(self):
        # Public nonmonotone time predicates: earlier arrival cannot stand in for waiting.
        import itertools
        for seed in range(20):
            rng=random.Random(seed);arcs=[]
            for s in range(4):
                for t in range(s+1,5):
                    arcs.append(Arc(str(s),str(t),rng.randint(1,4),float(rng.randint(1,5)),len(arcs),str(len(arcs))))
            def valid(a,t):return (t+int(a.token))%5 not in (1,2)
            paths=[]
            def enum(v,t,g,rank,tokens):
                if v=='4':paths.append((g,t,rank,tokens));return
                for a in arcs:
                    if a.source==v and t+a.ticks<=12 and valid(a,t):enum(a.target,t+a.ticks,g+a.energy,rank+(a.rank,),tokens+(a.token,))
            enum('0',0,0.,(),())
            r=solve(arcs,'0','4',0,12,100.,valid)
            if paths:
                best=min(paths);self.assertEqual((r.cost,r.finish,r.tokens),(best[0],best[1],best[3]))
            else:self.assertEqual(r.status,'NOT_VIABLE')
    def test_compute_fee_not_free_service(self):
        x=entries('development')[0];g=generate(x);b=Backend(g.scenario)
        b._state=replace(b._state,pose=g.scenario.mission.delivery_target)
        e=b.pay(200_000_000)
        self.assertAlmostEqual(b.observe().sim_time,.2);self.assertEqual(b.observe().delivery_hold_s,0)
        self.assertEqual(e['paid_ns'],200_000_000)
    def test_forecast_reissue_immutable_version_and_cache_invalidation(self):
        g=generate(entries('development')[2]);b=Backend(g.scenario);o=b.observe();before=o.forecast
        b.pay(1_100_000_000);after=b.observe()
        self.assertNotEqual(before.forecast_id,after.forecast.forecast_id);self.assertEqual(o.forecast,before)
        p=Method('THR-Full');p.decide(o,g.graph,'a');e=p.evaluator
        p.decide(after,g.graph,'b');self.assertIsNot(p.evaluator,e);self.assertIs(p.evaluator.forecast,after.forecast)

if __name__=='__main__':unittest.main()
