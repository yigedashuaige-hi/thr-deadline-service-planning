"""Preformal administrative continuation; it must never repeat a claimed cell."""
import unittest,json
from e1_public.runner import jobs
from e1_public.design import entries
from e1_public.methods import METHODS
class ContinuationTests(unittest.TestCase):
    def test_unstarted_suffix_only_exact_coverage(self):
        full=jobs('development-v2');suffix=jobs('development-v2b')
        self.assertEqual(len(full),56);self.assertEqual(len(suffix),24)
        self.assertEqual(full[:32]+suffix,full)
        key=lambda j:(j['base'],j['method'],j['regime'])
        self.assertFalse(set(map(key,full[:32]))&set(map(key,suffix)))
    def test_new_candidate_seeds_and_factorial_pairing(self):
        old={s for e in entries('development') for s in vars(e.entry.seeds).values()} if hasattr(entries('development')[0].entry.seeds,'__dict__') else {s for e in entries('development') for s in (e.entry.seeds.layout,e.entry.seeds.hazard,e.entry.seeds.forecast_perception,e.entry.seeds.action_transition)}
        new={s for e in entries('development-v2') for s in (e.entry.seeds.layout,e.entry.seeds.hazard,e.entry.seeds.forecast_perception,e.entry.seeds.action_transition)}
        self.assertFalse(old&new);self.assertEqual(len(new),32)
        self.assertEqual({j['method'] for j in jobs('development-v2')},set(METHODS))
if __name__=='__main__':unittest.main()
