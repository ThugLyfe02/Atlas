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
from atlas.compiled_execution import CompiledExecution
from atlas.identity import Identities
from atlas.dependency_surveillance import DependencySurveillance
class SurveillanceTests(unittest.TestCase):
    def test_schedule_fences_invalid_ancestor(self):
        with tempfile.TemporaryDirectory() as d:
            now=[1000.];k=Kernel(d+"/db",lambda:now[0]);f=Factory(k);g=Governance(k);t=Treasury(k)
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
            spec={"goal":"fixture","tasks":[{"id":"a","title":"a","instruction":"fixture","kind":"research","effect":"read","verify":True},{"id":"b","title":"b","instruction":"fixture","kind":"research","effect":"read","depends_on":["a"]}]}
            mid=k.submit(spec,"bound","operator")["id"]
            CompiledExecution(k).bind(mid,"a",q["id"],[" ITEM 2 "],"operator")
            ids=Identities(k);token=ids.issue("worker","rakazo",mid,600,"operator")
            job=ids.dispatch(token,"claim_task",{})
            result=ids.dispatch(token,"compiled_execute",{"mission":mid,"task":"a","lease":job["lease"]})
            k.verify_result(mid,"a",result["result_hash"],True,"fixture","checked","operator")
            downstream=ids.dispatch(token,"claim_task",{})
            self.assertEqual(downstream["task"]["id"],"b")
            Cortex(k).revoke(rights,"withdrawn","operator")
            with self.assertRaises(Conflict):ids.dispatch(token,"renew_lease",{"mission":mid,"task":"b","lease":downstream["lease"]})
            s=DependencySurveillance(k);s.configure(True,10,0,"operator")
            with self.assertRaises(Conflict):s.configure(False,10,0,"operator")
            report=s.tick("operator")
            self.assertEqual([(x["task"],x["status"]) for x in report["contained"]],[("b","blocked")])
            with k.tx() as db:self.assertEqual(k.task(db,mid,"a")["status"],"done")
            s=DependencySurveillance(Kernel(d+"/db",lambda:now[0]))
            self.assertEqual(s.tick("operator")["status"],"not_due")
            now[0]+=10
            self.assertEqual(s.tick("operator")["contained"],[])
            self.assertEqual(s.status("operator")["cycles"],2)
            self.assertTrue(k.audit()["valid"])
