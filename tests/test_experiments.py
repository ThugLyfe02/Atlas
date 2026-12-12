import tempfile
import unittest
from atlas.core import Kernel, Conflict, Forbidden
from atlas.factory import Factory
from atlas.experiments import Experiments, transform

class ExperimentTests(unittest.TestCase):
    def test_actual_search_and_single_holdout(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db")
            cases=[dict(id="c"+str(i),input="  ITEM "+str(i)+"  ",expected="item "+str(i),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)]
            s=Factory(k).freeze(cases,"operator")
            e=Experiments(k)
            with self.assertRaises(Forbidden): e.run(s,["identity"],50,"rakazo")
            r=e.run(s,["identity"],50,"operator")
            self.assertEqual(r["candidate_correct"],10)
            self.assertEqual(r["baseline_correct"],0)
            self.assertTrue(r["eligible_for_review"])
            self.assertFalse(r["deployed"])
            with self.assertRaises(Conflict): e.run(s,["identity"],50,"operator")
    def test_reject_arbitrary_code(self):
        with self.assertRaises(ValueError): transform("fixture",["exec"])
