import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.cortex import Cortex
from atlas.compounding import Compounding,paired_gain
class CompoundingTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.k=Kernel(d.name+"/db");self.c=Compounding(self.k)
        self.rows=[dict(id="c"+str(i),baseline=False,candidate=True,baseline_cost=2,candidate_cost=1,critical=i==0) for i in range(10)]
    def test_gain(self):
        r=paired_gain(self.rows)
        self.assertTrue(r["superiority_signal"]);self.assertEqual(r["cost_delta"],-10)
        self.rows[0]["candidate"]=False
        self.assertFalse(paired_gain(self.rows)["superiority_signal"])
    def test_duplicates(self):
        with self.assertRaises(ValueError): paired_gain(self.rows+[self.rows[0]])
    def test_inheritance_and_revocation(self):
        s=self.c.study("base","candidate","cohort",self.rows,"operator")["id"]
        e=Cortex(self.k).add("claim","fixture",[],600,"operator")["id"]
        a=self.c.asset("first",s,[e],[],"operator")
        b=self.c.asset("second",s,[e],[a],"operator")
        self.assertEqual(len(self.c.recall(b,"operator")["lineage"]),2)
        self.assertEqual(self.c.recall(b,"operator")["authority"],"none")
        self.c.retire(a,"operator")
        with self.assertRaises(Conflict): self.c.recall(b,"operator")
        with self.assertRaises(Forbidden): self.c.recall(b,"rakazo")
    def test_evidence_revocation(self):
        s=self.c.study("base","candidate","cohort",self.rows,"operator")["id"]
        e=Cortex(self.k).add("claim","fixture",[],600,"operator")["id"]
        a=self.c.asset("first",s,[e],[],"operator")
        Cortex(self.k).revoke(e,"fixture","operator")
        with self.assertRaises(Conflict): self.c.recall(a,"operator")
