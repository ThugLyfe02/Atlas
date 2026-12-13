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

class MutationTests(unittest.TestCase):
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
    def test_mutation_audit(self):
        from atlas.mutation_lab import MutationLab
        from atlas.interface import dispatch
        lab=MutationLab(self.k)
        r=Governance(self.k).dispatch(self.e,"mutation_audit",{"asset":self.a})
        self.assertGreater(r["detected"],0)
        self.assertEqual(r["detected"]+r["survived"],len(r["mutants"]))
        self.assertEqual(r,lab.audit(self.e,self.a))
        self.assertTrue(dispatch(self.k,"operator","mutation_inspect",{"audit":r["id"]})["current"])
        with self.assertRaises(Forbidden):lab.audit(self.p,self.a)
        self.t.revoke(self.a,"operator")
        self.assertFalse(lab.inspect(r["id"],"operator")["current"])
