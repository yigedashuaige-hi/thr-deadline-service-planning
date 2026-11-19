import unittest
from e1_public.analysis import paired,holm,wilson
from e1_public.preflight import runs
class StatisticsTests(unittest.TestCase):
    def test_all_paired_endpoints(self):
        z=paired([1]*8,[0]*8,draws=100)
        self.assertEqual((z['left_only'],z['right_only'],z['difference_pp'],z['ci_low_pp'],z['ci_high_pp']),(8,0,100.,100.,100.))
        self.assertAlmostEqual(z['exact_mcnemar_p'],2/256)
        r=paired([1,1,0,0],[1,0,1,0],draws=100)
        self.assertEqual((r['both_success'],r['left_only'],r['right_only'],r['neither']),(1,1,1,1))
        self.assertEqual(r['exact_mcnemar_p'],1.)
    def test_holm_original_order(self):self.assertEqual(holm([.04,.001,.02]),[.04,.003,.04])
    def test_wilson_finite_at_zero_and_one(self):
        for k in (0,5,10):
            a,b=wilson(k,10);self.assertGreaterEqual(a,-1e-15);self.assertLessEqual(b,1.+1e-15)
    def test_nonmonotone_interval_count(self):
        self.assertEqual(runs([False,True,True,False,True,False,True]),3)
if __name__=='__main__':unittest.main()
