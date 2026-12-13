import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.frontier import Frontier
from atlas.meta_science import MetaScience

class MetaTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.k=Kernel(d.name+"/db");self.t=Treasury(self.k);self.f=Frontier(self.k)
        g=Governance(self.k)
        self.p=g.issue("proposer","proposer",600,"operator")
        self.e=g.issue("evaluator","evaluator",600,"operator")
        self.r=g.issue("release","release",600,"operator")
        c=Campaign(self.k).run(self.suite(0),["identity"],50,"operator")["id"]
        n=self.t.nominate(self.p,c)
        r=self.t.reproduce(self.e,n,self.suite(100))
        ev=Cortex(self.k).add("fixture","fixture",[],600,"operator")["id"]
        self.a=self.t.release(self.r,r["id"],[ev])
    def suite(self,offset,bad=False):
        return Factory(self.k).freeze([dict(id="c"+str(i),input="  ITEM "+str(i+offset)+"  ",expected=("wrong" if bad and i==19 else "item "+str(i+offset)),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
    def test_ablation_and_reuse(self):
        m=MetaScience(self.k)
        r=m.ablate(self.e,self.a,self.suite(200))
        self.assertEqual(len(r["reports"]),len(self.t.recall(self.a,"operator")["program"]))
        self.assertEqual(r["full_correct"],r["cases"])
        with self.assertRaises(Conflict):m.ablate(self.e,self.a,self.suite(210))
        with self.assertRaises(Forbidden):m.ablate(self.p,self.a,self.suite(300))
    def test_quarantine(self):
        m=MetaScience(self.k)
        m.ablate(self.e,self.a,self.suite(200,True))
        with self.assertRaises(Conflict):self.t.recall(self.a,"operator")

    def test_cross_engine_cohort_exclusion(self):
        MetaScience(self.k).ablate(self.e,self.a,self.suite(200))
        with self.assertRaises(Conflict):
            self.f.evaluate(self.e,self.a,self.suite(210))
