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

class AntibodyTests(unittest.TestCase):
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
    def test_counterexample_to_repair(self):
        def cohort(offset):
            return Factory(self.k).freeze([dict(id="d"+str(i),input="  Z ITEM "+str(i+offset)+"  ",expected=str(i+offset)+" item z",critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
        trial=self.f.evaluate(self.e,self.a,cohort(200))
        with self.assertRaises(Conflict):self.t.recall(self.a,"operator")
        a=Antibody(self.k)
        cases=a.extract(self.e,trial["id"])
        self.assertEqual(cases["count"],10)
        self.assertEqual(a.extract(self.e,trial["id"]),cases)
        with self.assertRaises(Conflict):a.repair(self.e,self.a,cohort(210),258)
        result=a.repair(self.e,self.a,cohort(400),258)
        self.assertTrue(result["report"]["superiority_signal"])
        self.assertGreater(result["survivors"],0)
        self.assertFalse(result["deployment_authorized"])
        with self.assertRaises(Conflict):a.repair(self.e,self.a,cohort(400),258)
        with self.assertRaises(Forbidden):a.extract(self.p,trial["id"])
        nomination=self.t.nominate(self.p,result["id"])
        with self.assertRaises(Forbidden):self.t.reproduce(self.e,nomination,cohort(600))
        e2=Governance(self.k).issue("repair-evaluator","evaluator",600,"operator")
        with self.assertRaises(Conflict):self.t.reproduce(e2,nomination,cohort(210))
        rep=self.t.reproduce(e2,nomination,cohort(600))
        self.assertTrue(rep["report"]["superiority_signal"])
        ev=Cortex(self.k).add("repair evidence","fixture",[],600,"operator")["id"]
        child=self.t.release(self.r,rep["id"],[ev])
        self.assertEqual(self.t.recall(child,"operator")["repaired_from"],self.a)
        self.assertEqual(self.t.recall(child,"operator")["lineage"],[child])
        with self.assertRaises(Conflict):self.t.recall(self.a,"operator")
