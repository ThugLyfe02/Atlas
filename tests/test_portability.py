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

class PortabilityTests(unittest.TestCase):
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
    def test_export_replay_and_tamper(self):
        from atlas.portability import Portability
        n=self.t.nominate(self.p,self.c);s=self.suite(100)
        r=self.t.reproduce(self.e,n,s)
        ev=Cortex(self.k).add("fixture","fixture",[],600,"operator")["id"]
        a=self.t.release(self.r,r["id"],[ev])
        p=Portability(self.k);pkg=p.export(a,"operator")
        self.assertTrue(p.replay(pkg,pkg["id"],s,"operator")["reproduced"])
        self.assertNotIn("evidence",pkg["body"])
        pkg["body"]["program"]=["identity"]
        with self.assertRaises(Conflict):p.replay(pkg,pkg["id"],s,"operator")
        self.t.revoke(a,"operator")
        with self.assertRaises(Conflict):p.export(a,"operator")
    def test_matched_budget(self):
        from atlas.research_economics import ResearchEconomics
        m=ResearchEconomics(self.k);s=self.suite(200)
        r=m.compare(s,10,"operator")
        self.assertEqual(r["evaluation_calls_each"],110)
        self.assertEqual(r["candidate_budget_each"],10)
        with self.assertRaises(Conflict):m.compare(s,10,"operator")
