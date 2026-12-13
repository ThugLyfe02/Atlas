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
from atlas.compiled_build_audit import CompiledBuildAudit,reference_apply
from atlas.experiments import OPS,transform
import itertools
class BuildAuditTests(unittest.TestCase):
    def test_rebuild_and_historical_replay(self):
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
            publish("normalizer","2.0.0",a,[])
            publish("pipeline","1.0.0",b,[req("normalizer","1.0.0","2.0.0")])
            lock=pk.resolve([req("pipeline","1.0.0","2.0.0")],"operator")
            self.assertTrue(lock["resolved"]);self.assertEqual(lock["packages"][0]["id"],x["id"])
            self.assertFalse(pk.resolve([req("pipeline","2.0.0","3.0.0")],"operator")["resolved"])
            plan=pk.compile(lock["id"],"operator");c=CapabilityCompiler(k)
            q=c.qualify(e,plan["id"],suite(600),10000)
            self.assertTrue(q["eligible"])
            self.assertEqual(c.execute(q["id"],[" ITEM 1 "],"operator")["outputs"],["item 1"])
            auditor=g.issue("auditor","evaluator",600,"operator")
            audit=CompiledBuildAudit(k)
            with self.assertRaises(Forbidden):audit.audit(e,q["id"])
            result=g.dispatch(auditor,"compiled_build_audit",{"receipt":q["id"]})
            self.assertTrue(result["reproduced"])
            self.assertEqual(result["rebuilt_plan"],plan["id"])
            self.assertFalse(result["fresh_qualification"])
            self.assertEqual(audit.audit(auditor,q["id"])["id"],result["id"])
            pk.revoke(sec,x["id"])
            with self.assertRaises(Conflict):audit.audit(auditor,q["id"])
            self.assertFalse(pk.inspect(lock["id"],"operator")["currently_usable"])
            with self.assertRaises(Conflict):c.execute(q["id"],[" ITEM 1 "],"operator")

    def test_reference_interpreter_all_programs(self):
        for n in range(1,4):
            for ops in itertools.product(OPS,repeat=n):
                for value in ("","  HELLO   world ","Σ ß İ","\u2003x\u2003","a\u0301"):
                    self.assertEqual(reference_apply([list(ops)],value),transform(value,ops))
