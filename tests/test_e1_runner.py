"""Pure coordinator/fee fault fixtures. No performance or physics invocation."""
import unittest,tempfile,json,os
from pathlib import Path
from unittest.mock import patch
from dataclasses import replace
from e1_public import runner
from e1_public.design import entries,generate
from e1_public.environment import Backend
from e1_public.methods import Method
from e1_public.runtime import departure_certificate,certificate_guard,dispatch_edges
from hybrid_benchmark.contracts import Mode
from hybrid_benchmark.benchmark_runner import DecisionStatus
from hybrid_benchmark.planning_budget import planning_budget

class RunnerTests(unittest.TestCase):
    def fixture(self,root):
        p=root/'development';p.mkdir();job={'base':0,'method':'THR-Full'}
        obj=dict(index=0,job=job,source={},token='fixture',owner=os.getpid())
        claim=p/'0000.claim.json';claim.write_text(json.dumps(obj))
        (p/'batch.json').write_text(json.dumps(dict(source={},jobs=[job])))
        (p/'ledger.jsonl').write_text(json.dumps(dict(event='STARTED',index=0,job=job,token='fixture'))+'\n')
        return p,claim,obj
    def test_exclusive_claim_no_replacement(self):
        with tempfile.TemporaryDirectory() as t,patch.object(runner,'R',Path(t)):
            p,c,obj=self.fixture(Path(t))
            with patch.dict(os.environ,E1_CLAIM_TOKEN='fixture'):runner.consume(c)
            c.write_text(json.dumps(obj))
            with patch.dict(os.environ,E1_CLAIM_TOKEN='fixture'),self.assertRaises(FileExistsError):runner.consume(c)
    def test_stale_bad_nonce_closed_batch_rejected(self):
        for condition in ('nonce','closed','ledger','job','name'):
            with tempfile.TemporaryDirectory() as t,patch.object(runner,'R',Path(t)):
                p,c,obj=self.fixture(Path(t));token='fixture'
                if condition=='nonce':token='bad'
                elif condition=='closed':(p/'complete.json').write_text('{}')
                elif condition=='ledger':(p/'ledger.jsonl').write_text(json.dumps(dict(event='CLOSED')))
                elif condition=='name':n=p/'0001.claim.json';c.rename(n);c=n
                else:obj['job']={'base':1};c.write_text(json.dumps(obj))
                with patch.dict(os.environ,E1_CLAIM_TOKEN=token),self.assertRaises((AssertionError,KeyError)):runner.consume(c)
    def test_design_order_and_complete_matrix(self):
        from collections import Counter
        for suite,n in [('development',56),('main',4032),('degradation',576)]:
            jobs=runner.jobs(suite);self.assertEqual(len(jobs),n)
            keys=[(j['base'],j['method'],j['regime']) for j in jobs];self.assertEqual(len(set(keys)),n)
            if suite=='degradation':self.assertEqual(set(Counter((j['method'],j['regime']) for j in jobs).values()),{96})
    def test_charge_full_payment_no_refund_or_service(self):
        g=generate(entries('development')[0]);b=Backend(g.scenario)
        b._state=replace(b._state,pose=g.scenario.mission.delivery_target)
        a=b.pay(123456789);c=b.pay(987654321)
        self.assertEqual(a['paid_ns']+c['paid_ns'],1111111110)
        self.assertAlmostEqual(b.observe().sim_time,1.11111111,places=9)
        self.assertEqual(b.observe().delivery_hold_s,0.)
        with self.assertRaises(ValueError):b.pay(-1)
    def test_paid_dispatch_deadline_and_forecast_recheck(self):
        g=generate(entries('development')[0]);b=Backend(g.scenario);o=b.observe();p=Method('THR-Full')
        with planning_budget():d=p.decide(o,g.graph,'fixture')
        self.assertEqual(d.status,DecisionStatus.ACTION)
        edges,error=dispatch_edges(o,g.graph,d.macro);self.assertIsNone(error)
        cert=departure_certificate(o,edges);self.assertIsNone(certificate_guard(o,cert))
        late=replace(o,sim_time=o.mission.deadline_s-.001)
        self.assertEqual(certificate_guard(late,cert),'dispatch_deadline')
        low=replace(o,robot=replace(o.robot,energy_remaining_j=0.))
        self.assertEqual(certificate_guard(low,cert),'dispatch_energy')
        outside=replace(o,sim_time=cert['horizon']+1,mission=replace(o.mission,deadline_s=1000.))
        self.assertEqual(certificate_guard(outside,cert),'dispatch_forecast_unknown')
    def test_setup_exception_saves_measured_unapplied_fee(self):
        from e1_public import runtime
        # Setup fault saves raw before raising; no model/planner call is allowed.
        p=Path('results/phase9-e1-public-v1/unit-fixture-setup')
        import shutil
        if p.exists():shutil.rmtree(p)
        try:
            with patch.object(runtime,'generate',side_effect=ValueError('synthetic setup fault')):
                with self.assertRaises(ValueError):runtime.run(entries('development')[0],'THR-Full',p)
            raw=json.loads((p/'setup-failure.json').read_text())
            self.assertGreater(raw['measured_unapplied_ns'],0)
            self.assertEqual(raw['status'],'INFRASTRUCTURE_FAILURE_NO_VALID_EXECUTION_STATE')
        finally:
            if p.exists():shutil.rmtree(p)

if __name__=='__main__':unittest.main()
