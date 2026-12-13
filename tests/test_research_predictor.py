import unittest
from atlas.research_predictor import fit,predict
class PredictorTests(unittest.TestCase):
    def test_cold_start_and_shrinkage(self):
        cold=fit([])
        self.assertEqual(predict(cold,"new","exploration"),{"baseline_bps":5000,"candidate_bps":5000,"group_observations":0})
        rows=[dict(suite=str(i),release="a" if i<10 else "b",lane="exploitation",outcome=i<10) for i in range(20)]
        model=fit(rows)
        self.assertGreater(predict(model,"a","exploitation")["candidate_bps"],5000)
        self.assertLess(predict(model,"b","exploitation")["candidate_bps"],5000)
        self.assertEqual(predict(model,"new","exploration")["candidate_bps"],5000)
        with self.assertRaises(ValueError):fit(rows+rows[:1])
