import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.frontier import Frontier
from atlas.antibody import Antibody

class PreservationTests(unittest.TestCase):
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
    def test_usage_prioritizes_unavailable_assets(self):
        from atlas.capital_preservation import CapitalPreservation
        from atlas.cognitive_cache import CognitiveCache
        from atlas.sealed_evaluation import SealedEvaluation
        c=Campaign(self.k).run(self.suite(300),["identity"],50,"operator")
        n=self.t.nominate(self.p,c["id"]);r=self.t.reproduce(self.e,n,self.suite(400))
        ev=Cortex(self.k).add("second fixture","fixture",[],600,"operator")["id"]
        second=self.t.release(self.r,r["id"],[ev])
        CognitiveCache(self.k).execute(second,["  ITEM 1  "]*5,"operator")
        sec=Governance(self.k).issue("security","security",600,"operator")
        SealedEvaluation(self.k).configure(sec,1)
        p=CapitalPreservation(self.k)
        report=p.plan("operator")
        self.assertEqual(report["items"][0]["asset"],second)
        self.assertEqual(report["items"][0]["direct_observed_invocations"],5)
        self.assertEqual(report,p.plan("operator"))
        with self.assertRaises(Forbidden):p.plan("rakazo")
