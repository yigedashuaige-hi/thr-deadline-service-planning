"""Small exposed-input correctness checks, outside new timed measurements."""
import json,math,unittest
import streams
from hybrid_benchmark.planning_budget import planning_budget,PlanningTimeout

class Tests(unittest.TestCase):
    def test_exact_design(self):
        x=streams.jobs();self.assertEqual(len(x),240)
        self.assertEqual(len({json.dumps(a,sort_keys=True) for a in x}),240)
    def test_no_one_query_refresh_duplicate(self):
        self.assertTrue(all(not x['refresh'] for x in streams.jobs() if x['queries']==1))
    def test_immutable_inputs_and_unique_objects(self):
        inputs=streams.load(0);es=streams.pool(*inputs[0],'short_ground')
        self.assertEqual(len({id(x) for x in es}),4)
        self.assertEqual(inputs[0][1],inputs[1][1])
        self.assertNotEqual(inputs[0][0].forecast.forecast_id,inputs[1][0].forecast.forecast_id)
    def test_predicates_and_instrumentation(self):
        inputs=streams.load(0)
        for family in streams.FAMILIES:
            es=streams.pool(*inputs[0],family)
            for arithmetic in ('canonical','fractional_nextafter'):
                spec=dict(queries=3,unique=1,refresh=True,arithmetic=arithmetic)
                values=[streams.execute(spec,m,inputs,es,k) for m in ('Direct','Windows') for k in (False,True)]
                self.assertTrue(all(v['error'] is None for v in values))
                self.assertTrue(all(v['answers']==values[0]['answers'] for v in values))
                for v in values:
                    self.assertEqual(len(v['phases']),2)
                    self.assertTrue(all(q['total_ns']==q['build_ns']+q['nonbuild_ns'] for q in v['query_measurements']))
    def test_fallback_is_preserved(self):
        inputs=streams.load(0);es=streams.pool(*inputs[0],'short_ground')
        r=streams.execute(dict(queries=3,unique=1,refresh=False,arithmetic='fractional_nextafter'),'Windows',inputs,es,True)
        self.assertEqual(r['phases'][0]['work']['general_fallbacks'],3)
        self.assertEqual(r['phases'][0]['work']['window_misses'],0)
    def test_unknown_coverage(self):
        inputs=streams.load(0);edge=streams.pool(*inputs[0],'short_ground')[0]
        self.assertIsNone(streams.Direct(inputs[0][0]).feasible(edge,1000.))
        self.assertIsNone(streams.Windows(inputs[0][0]).feasible(edge,1000.))
    def test_guard_is_failure_not_success(self):
        with self.assertRaises(PlanningTimeout):
            with planning_budget(.00001):
                while True:pass

if __name__=='__main__':
    run=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    streams.exclusive(streams.ROOT/'test-results.json',dict(status='PASSED' if run.wasSuccessful() else 'FAILED',tests=run.testsRun))
    if not run.wasSuccessful():raise SystemExit(1)
