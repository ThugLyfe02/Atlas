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

class ConservationTests(unittest.TestCase):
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
    def test_conservation_blocks_regression(self):
        def cohort(offset):
            return Factory(self.k).freeze([dict(id="d"+str(i),input="  Z ITEM "+str(i+offset)+"  ",expected=str(i+offset)+" item z",critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
        # Sorting changes the original parent's critical output "item N".
        baseline=self.t.recall(self.a,"operator")["program"]
        c=Campaign(self.k).run(cohort(300),baseline,100,"operator")
        n=self.t.nominate(self.p,c["id"],[self.a],conserve=True)
        with self.assertRaises(Conflict):self.t.reproduce(self.e,n,cohort(400))
    def test_evidence_index_tampering(self):
        node=Cortex(self.k).add("check","fixture",[],600,"operator")["id"]
        with self.k.tx() as db:db.execute("UPDATE cortex_node SET expires=expires+100 WHERE id=?",(node,))
        with self.assertRaises(Conflict):Cortex(self.k).status(node,"operator")
