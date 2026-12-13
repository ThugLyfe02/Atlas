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
from atlas.pipeline_cache import PipelineCache
from atlas.pipeline_economics import PipelineEconomics
from atlas.adaptive_pipeline import AdaptivePipeline,prefer_cache
class AdaptivePipelineTests(unittest.TestCase):
    def test_routing_binding_and_revocation(self):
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
            cache=PipelineCache(k)
            first=cache.execute(q["id"],[" ITEM 1 "," item 1 "],"operator")
            self.assertEqual(first["misses"],2)
            second=cache.execute(q["id"],[" ITEM 1 "," item 1 "],"operator")
            self.assertEqual(second["hits"],2)
            self.assertEqual(second["outputs"],first["outputs"])
            self.assertGreater(second["dsl_steps_avoided"],0)
            self.assertEqual(cache.purge("operator")["entries_removed"],2)
            cache.execute(q["id"],[" ITEM 1 "],"operator")
            econ=PipelineEconomics(k)
            result=econ.measure(q["id"],[" ITEM 1 "," ITEM 2 "],3,"operator")
            self.assertEqual(len(result["rows"]),3)
            self.assertEqual(result["batch_size"],2)
            self.assertEqual(result["wall"]["net_saved_after_full_setup"],result["wall"]["direct_total"]-result["wall"]["cached_total"]-result["wall"]["setup"])
            self.assertTrue(all(r["cached"]["hits"]==2 for r in result["rows"]))
            self.assertFalse(result["fresh_qualification"])
            with self.assertRaises(Forbidden):econ.measure(q["id"],["x"],3,"worker")
            route=AdaptivePipeline(k);inputs=[" ITEM 1 "," ITEM 2 "]
            selected=route.execute(q["id"],inputs,"operator",economics=result["id"])
            self.assertEqual(selected["outputs"],["item 1","item 2"])
            self.assertEqual(selected["route"],"cached" if prefer_cache(result) else "direct")
            cache.purge("operator")
            self.assertEqual(route.execute(q["id"],inputs,"operator",economics=result["id"])["route"],"direct")
            with self.assertRaises(Conflict):route.execute(q["id"],["different"],"operator",economics=result["id"])
            pk.revoke(sec,x["id"])
            with self.assertRaises(Conflict):route.execute(q["id"],inputs,"operator",economics=result["id"])
            with self.assertRaises(Conflict):econ.measure(q["id"],[" ITEM 1 "],3,"operator")
            with self.assertRaises(Conflict):cache.execute(q["id"],[" ITEM 1 "],"operator")
            self.assertFalse(pk.inspect(lock["id"],"operator")["currently_usable"])
            with self.assertRaises(Conflict):c.execute(q["id"],[" ITEM 1 "],"operator")

    def test_conservative_decision(self):
        row={"direct":{"wall_ns":100},"cached":{"wall_ns":50,"hits":2,"misses":0}}
        report={"rows":[row]*3,"batch_size":2,"repetitions":3,"wall":{"setup":100}}
        self.assertTrue(prefer_cache(report))
        self.assertFalse(prefer_cache({**report,"wall":{"setup":200}}))
        worse={"direct":{"wall_ns":100},"cached":{"wall_ns":110,"hits":2,"misses":0}}
        self.assertFalse(prefer_cache({**report,"rows":[row,row,worse]}))
