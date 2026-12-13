import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.frontier import Frontier

class FrontierTests(unittest.TestCase):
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
    def test_fresh_requalification(self):
        s=self.suite(200)
        r=self.f.evaluate(self.e,self.a,s)
        self.assertTrue(r["report"]["superiority_signal"])
        with self.assertRaises(Conflict):self.f.evaluate(self.e,self.a,s)
        with self.assertRaises(Conflict):self.f.evaluate(self.e,self.a,self.suite(210))
    def test_critical_quarantine(self):
        r=self.f.evaluate(self.e,self.a,self.suite(200,True))
        self.assertTrue(r["report"]["critical_failures"])
        with self.assertRaises(Conflict):self.t.recall(self.a,"operator")
    def test_role(self):
        with self.assertRaises(Forbidden):self.f.evaluate(self.p,self.a,self.suite(200))
