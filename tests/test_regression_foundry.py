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

class FoundryTests(unittest.TestCase):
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
    def test_mutation_to_approved_constraints(self):
        from atlas.mutation_lab import MutationLab
        from atlas.regression_foundry import RegressionFoundry
        from atlas.conservation import constraints
        lab=MutationLab(self.k);a=lab.audit(self.e,self.a)
        f=RegressionFoundry(self.k);p=f.propose(self.e,a["id"])
        self.assertTrue(p["probes"])
        with self.k.tx() as db:before=len(constraints(db,self.k,[self.a]))
        ev=Cortex(self.k).add("reviewed synthetic behavior","fixture",[],600,"operator")["id"]
        with self.assertRaises(Forbidden):f.approve(self.e,p["id"],[0],[ev])
        f.approve(self.r,p["id"],[0],[ev])
        with self.k.tx() as db:after=len(constraints(db,self.k,[self.a]))
        self.assertGreater(after,before)
        self.assertFalse(lab.inspect(a["id"],"operator")["current"])
        Cortex(self.k).revoke(ev,"review invalid","operator")
        with self.k.tx() as db:
            with self.assertRaises(Conflict):constraints(db,self.k,[self.a])
