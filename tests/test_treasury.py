import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.continuity import backup
from pathlib import Path

class TreasuryTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup);self.path=d.name
        self.k=Kernel(d.name+"/db");self.t=Treasury(self.k);g=Governance(self.k)
        self.p=g.issue("proposer","proposer",600,"operator")
        self.e=g.issue("evaluator","evaluator",600,"operator")
        self.r=g.issue("release","release",600,"operator")
        self.s=self.suite(0)
        self.c=Campaign(self.k).run(self.s,["identity"],50,"operator")["id"]
    def suite(self,offset):
        return Factory(self.k).freeze([dict(id="c"+str(i),input="  ITEM "+str(i+offset)+"  ",expected="item "+str(i+offset),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
    def test_reproduce_preserve_recover_revoke(self):
        n=self.t.nominate(self.p,self.c)
        r=self.t.reproduce(self.e,n,self.suite(100))
        self.assertTrue(r["report"]["superiority_signal"])
        e=Cortex(self.k).add("fixture","fixture",[],600,"operator")["id"]
        a=self.t.release(self.r,r["id"],[e])
        self.assertEqual(self.t.recall(a,"operator")["authority"],"none")
        path=Path(self.path)/"copy";backup(self.k,path,"operator")
        t=Treasury(Kernel(path));self.assertEqual(t.recall(a,"operator")["program"],self.t.recall(a,"operator")["program"])
        t.revoke(a,"operator")
        with self.assertRaises(Conflict):t.recall(a,"operator")
    def test_roles_and_overlap(self):
        n=self.t.nominate(self.p,self.c)
        with self.assertRaises(Forbidden):self.t.reproduce(self.p,n,self.suite(100))
        with self.assertRaises(Conflict):self.t.reproduce(self.e,n,self.s)
        with self.assertRaises(Conflict):self.t.reproduce(self.e,n,self.suite(10))
    def test_consumed_and_revoked_credential(self):
        n=self.t.nominate(self.p,self.c);s=self.suite(100)
        self.t.reproduce(self.e,n,s)
        with self.assertRaises(Conflict):self.t.reproduce(self.e,n,self.suite(200))
        Governance(self.k).revoke("evaluator","operator")
        with self.assertRaises(Forbidden):self.t.reproduce(self.e,n,self.suite(300))
