import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.competence_benchmark import CompetenceBenchmark
from atlas.reproducibility_audit import ReproducibilityAudit

class ReproducibilityTests(unittest.TestCase):
    def test_separate_process_audit(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");f=Factory(k);g=Governance(k);t=Treasury(k)
            p=g.issue("p","proposer",600,"operator");e=g.issue("e","evaluator",600,"operator");r=g.issue("r","release",600,"operator")
            def suite(offset):
                return f.freeze([dict(id="c"+str(i),input="  ITEM "+str(offset+i)+"  ",expected="item "+str(offset+i),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            campaign=Campaign(k).run(suite(0),["identity"],50,"operator")["id"]
            nomination=t.nominate(p,campaign);rep=t.reproduce(e,nomination,suite(100))
            ev=Cortex(k).add("fixture","fixture",[],600,"operator")["id"]
            a=t.release(r,rep["id"],[ev])
            bench=CompetenceBenchmark(k);s=suite(200)
            with self.assertRaises(Forbidden):bench.run(p,a,s)
            result=bench.run(e,a,s)
            self.assertTrue(result["eligible"]);self.assertEqual(result["correct"]["candidate"],10)
            self.assertTrue(bench.inspect(result["id"],"operator")["currently_eligible"])
            with self.assertRaises(Conflict):bench.run(e,a,s)
            auditor=g.issue("auditor","evaluator",600,"operator")
            audit=ReproducibilityAudit(k)
            with self.assertRaises(Forbidden):audit.audit(e,result["id"])
            receipt=g.dispatch(auditor,"competence_audit",{"receipt":result["id"]})
            self.assertTrue(receipt["outcomes_reproduced"])
            self.assertFalse(receipt["fresh_qualification"])
            Cortex(k).revoke(ev,"fixture","operator")
            with self.assertRaises(Conflict):audit.audit(auditor,result["id"])
            self.assertFalse(bench.inspect(result["id"],"operator")["currently_eligible"])
