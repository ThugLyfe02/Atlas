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
from atlas.capability_frontier import CapabilityFrontier,pareto
class FrontierTests(unittest.TestCase):
    def test_matched_comparison_and_revocation(self):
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
            c=CapabilityCompiler(k);a,b=component(0),component(300)
            plan=c.compile([a,b],"operator")
            q=c.qualify(e,plan["id"],suite(600),10000)
            self.assertTrue(q["eligible"])
            self.assertEqual(c.execute(q["id"],[" ITEM 1 "],"operator")["outputs"],["item 1"])
            with self.assertRaises(Conflict):c.qualify(e,plan["id"],suite(600),10000)
            alternative=c.compile([b,a],"operator")
            q2=c.qualify(e,alternative["id"],suite(700),10000)
            self.assertTrue(q2["eligible"])
            auditor=g.issue("auditor","evaluator",600,"operator");frontier=CapabilityFrontier(k)
            with self.assertRaises(Forbidden):frontier.compare(e,q["id"],[q2["id"]],suite(800),10000)
            result=frontier.compare(auditor,q["id"],[q2["id"]],suite(800),10000)
            self.assertEqual(result["selected"],q["id"])
            self.assertEqual(len(result["pareto"]),2)
            self.assertEqual(frontier.select(result["id"],"operator")["selected"],q["id"])
            with self.assertRaises(Conflict):frontier.compare(auditor,q["id"],[q2["id"]],suite(800),10000)
            Cortex(k).revoke(ev,"fixture","operator")
            with self.assertRaises(Conflict):frontier.select(result["id"],"operator")
            with self.assertRaises(Conflict):c.execute(q["id"],[" ITEM 1 "],"operator")

    def test_pareto_dominance(self):
        rows=[{"receipt":"a","correct":10,"steps_per_input":5},{"receipt":"b","correct":10,"steps_per_input":4},{"receipt":"c","correct":9,"steps_per_input":3}]
        self.assertEqual(pareto(rows),["b","c"])
