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
from atlas.qualification_freshness import QualificationFreshness
from atlas.pipeline_cache import PipelineCache
class FreshnessTests(unittest.TestCase):
    def test_age_blocks_warm_cache_and_execution(self):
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
            c=CapabilityCompiler(k);plan=c.compile([component(0),component(300)],"operator")
            q=c.qualify(e,plan["id"],suite(600),10000)
            self.assertTrue(q["eligible"])
            self.assertEqual(c.execute(q["id"],[" ITEM 1 "],"operator")["outputs"],["item 1"])
            with self.assertRaises(Conflict):c.qualify(e,plan["id"],suite(600),10000)
            security=g.issue("security","security",600,"operator")
            policy=QualificationFreshness(k)
            policy.configure(security,"competence",300)
            policy.configure(security,"composition",60)
            with self.assertRaises(Conflict):policy.configure(security,"composition",120)
            cache=PipelineCache(k);cache.execute(q["id"],[" ITEM 1 "],"operator")
            now[0]+=60
            with self.assertRaises(Conflict):cache.execute(q["id"],[" ITEM 1 "],"operator")
            with self.assertRaises(Conflict):c.execute(q["id"],[" ITEM 1 "],"operator")
