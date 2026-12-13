import tempfile
import unittest
from unittest.mock import patch
from atlas.core import Kernel,Conflict
from atlas.factory import Factory
from atlas.methodology_trial import MethodologyTrial
from atlas.research_admission import ResearchAdmission

class MethodologyTrialTests(unittest.TestCase):
    def test_matched_caps_and_atomic_accounting(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");a=ResearchAdmission(k);a.configure(1000,1,"operator")
            cases=[dict(id="c"+str(i),input="z a "+str(i),expected=str(i)+" a z",critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)]
            suite=Factory(k).freeze(cases,"operator");m=MethodologyTrial(k)
            def optimize(rows,budget,adaptive=False):
                self.assertTrue(all(c["split"]!="holdout" for c in rows))
                self.assertEqual(budget,290)
                with k.tx() as db:db.execute("CREATE TABLE IF NOT EXISTS unrelated(id INTEGER)")
                return (["sort_words"] if adaptive else ["identity"]),50
            with patch("atlas.gepa_runtime.optimize_local",side_effect=optimize):
                r=m.run(suite,300,"operator")
            self.assertTrue(r["report"]["superiority_signal"])
            self.assertEqual(a.status("operator")["charged"],120)
            self.assertEqual(m.inspect(r["id"],"operator"),r)
            with self.assertRaises(Conflict):m.run(suite,300,"operator")
    def test_failure_retires_and_charges(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");a=ResearchAdmission(k);a.configure(1000,1,"operator")
            cases=[dict(id="c"+str(i),input=str(i),expected=str(i),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)]
            suite=Factory(k).freeze(cases,"operator");m=MethodologyTrial(k)
            with patch("atlas.gepa_runtime.optimize_local",side_effect=RuntimeError("failure")):
                with self.assertRaises(RuntimeError):m.run(suite,300,"operator")
            self.assertEqual(a.status("operator")["charged"],600)
            with self.assertRaises(Conflict):m.run(suite,300,"operator")

    @unittest.skipUnless(__import__("importlib").util.find_spec("gepa"),"optional GEPA runtime")
    def test_actual_gepa_comparison(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db")
            cases=[dict(id="c"+str(i),input="z a "+str(i),expected=str(i)+" a z",critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)]
            suite=Factory(k).freeze(cases,"operator")
            r=MethodologyTrial(k).run(suite,1000,"operator")
            self.assertEqual(r["correct"]["adaptive"],10)
            self.assertTrue(r["report"]["superiority_signal"])
            self.assertTrue(all(x["total_calls"]<=1000 for x in r["arms"].values()))
