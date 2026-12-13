import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.competence_benchmark import CompetenceBenchmark

from atlas.capability_compiler import CapabilityCompiler
from atlas.intelligence_packages import IntelligencePackages
class RepairTests(unittest.TestCase):
    def test_minimum_change_resolution(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");f=Factory(k);g=Governance(k);t=Treasury(k)
            p=g.issue("p","proposer",600,"operator");e=g.issue("e","evaluator",600,"operator");r=g.issue("r","release",600,"operator")
            ev=Cortex(k).add("fixture","fixture",[],600,"operator")["id"]
            def suite(offset):
                return f.freeze([dict(id="c"+str(i),input="  ITEM "+str(offset+i)+"  ",expected="item "+str(offset+i),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            def component(offset):
                campaign=Campaign(k).run(suite(offset),["identity"],50,"operator")["id"]
                n=t.nominate(p,campaign);rep=t.reproduce(e,n,suite(offset+100));a=t.release(r,rep["id"],[ev])
                b=CompetenceBenchmark(k).run(e,a,suite(offset+200))
                return {"asset":a,"receipt":b["id"],"min_correct_bps":10000}
            pk=IntelligencePackages(k);sec=g.issue("sec","security",600,"operator")
            rights=Cortex(k).add("local reuse approved","fixture",[],600,"operator")["id"]
            a=component(0);b=component(300)
            req=lambda name,lo,hi:{"name":name,"minimum":lo,"maximum":hi}
            def publish(name,v,comp,deps):
                return pk.publish(r,name,v,comp["asset"],comp["receipt"],10000,deps,[rights])
            x=publish("normalizer","1.0.0",a,[])
            y=publish("pipeline","1.0.0",b,[req("normalizer","1.0.0","2.0.0")])
            roots=[req("pipeline","1.0.0","2.0.0")]
            lock=pk.resolve(roots,"operator")
            self.assertTrue(lock["resolved"])
            x2=publish("normalizer","1.1.0",a,[])
            y2=publish("pipeline","1.1.0",b,[req("normalizer","1.0.0","2.0.0")])
            latest=pk.resolve(roots,"operator");self.assertNotEqual(latest["id"],lock["id"])
            unchanged=pk.resolve(roots,"operator",previous_lock=lock["id"])
            self.assertEqual(unchanged["id"],lock["id"]);self.assertEqual(unchanged["changed_packages"],0)
            pk.revoke(sec,x["id"])
            repaired=pk.resolve(roots,"operator",previous_lock=lock["id"])
            self.assertTrue(repaired["resolved"]);self.assertEqual(repaired["changed_packages"],1)
            self.assertTrue(repaired["minimum_change_proven"])
            self.assertTrue(repaired["requalification_required"])
            self.assertEqual([p["id"] for p in repaired["packages"]],[x2["id"],y["id"]])
            self.assertFalse(pk.inspect(lock["id"],"operator")["currently_usable"])
            with self.assertRaises(Conflict):pk.resolve([req("pipeline","1.0.0","3.0.0")],"operator",previous_lock=lock["id"])
