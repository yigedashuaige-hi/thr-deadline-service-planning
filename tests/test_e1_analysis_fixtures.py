"""Synthetic parser fixtures only; no result directory or planner execution."""
import unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from e1_public import analysis
class AnalysisFixtureTests(unittest.TestCase):
    def parsed(self,method,work,reason='ground_stationary_service_confirmed'):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);(root/'main/0000').mkdir(parents=True)
            (root/'main/complete.json').write_text(json.dumps(dict(completed=1)))
            summary=dict(delivery_before_deadline_success=True,delivery_time_s=1.,sim_time=1.,deadline_s=18.,termination='DELIVERY_SUCCESS',termination_reason=reason,
                planning_latency_total_ms=2.,planning_latency_max_ms=2.,planning_calls=1,total_paid_fee_ns=2000000,energy_used_j=2.,hazard_exposure_s=0.,
                ground_distance_m=1.,air_distance_m=0.,transition_distance_m=0.,completed_mode_transitions=0,transition_attempts=0,planning_latency_ms=[2.],planning_work=[work])
            (root/'main/0000/summary.json').write_text(json.dumps(summary));(root/'main/0000/resources.json').write_text(json.dumps(dict(whole_process_peak_rss_kib=1024,episode_wall_s=.1)))
            item=SimpleNamespace(index=0,category='UNIT_ONLY',entry=SimpleNamespace(topology='parallel',scale=1,mission_window=0),intensity='low')
            with patch.object(analysis,'R',root),patch.object(analysis,'jobs',return_value=[dict(base=0,method=method,regime='default')]),patch.object(analysis,'entries',return_value=[item]):
                return analysis.load('main')[0]
    def test_anytime_mcts_wall_cap_is_not_state_cap_or_unknown(self):
        r=self.parsed('BM-MCTS-style',dict(expanded_states=5000,budget_exhausted=True,simulations=100))
        self.assertEqual((r['wall_cap'],r['state_cap'],r['termination']),(1,0,'DELIVERY_SUCCESS'))
    def test_complete_sampling_is_not_state_cap(self):
        r=self.parsed('BM-MCTS-style',dict(expanded_states=4000,budget_exhausted=False,simulations=256))
        self.assertEqual((r['wall_cap'],r['state_cap']),(0,0))
    def test_exact_state_cap_separate_from_wall_interrupt(self):
        a=self.parsed('THR-Full',dict(expanded_states=3000,budget_exhausted=True,simulations=0),reason='state_limit_reached')
        b=self.parsed('THR-Full',dict(expanded_states=None,budget_exhausted=True,simulations=0),reason='planning_wall_time_cap')
        self.assertEqual((a['state_cap'],a['wall_cap']),(1,0));self.assertEqual((b['state_cap'],b['wall_cap']),(0,1))
if __name__=='__main__':unittest.main()
