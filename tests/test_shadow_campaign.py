import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.shadow_campaign import ShadowCampaign
from atlas.promotion_gate import PromotionGate
from atlas.research_returns import report
class ShadowTests(unittest.TestCase):
    def test_frozen_execution(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");g=Governance(k);t=Treasury(k);f=Factory(k);s=ShadowCampaign(k)
            p=g.issue("p","proposer",600,"operator");e=g.issue("e","evaluator",600,"operator");r=g.issue("r","release",600,"operator")
            ev=Cortex(k).add("fixture","fixture",[],600,"operator")["id"]
            def suite(offset):
                return f.freeze([dict(id="c"+str(i),input="  ITEM "+str(offset+i)+"  ",expected="item "+str(offset+i),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            def asset(offset):
                c=Campaign(k).run(suite(offset),["identity"],50,"operator")["id"]
                n=t.nominate(p,c);rep=t.reproduce(e,n,suite(offset+100))
                return t.release(r,rep["id"],[ev])
            a=asset(0);b=asset(200)
            plan=s.freeze(p,a,b,suite(400))
            with self.assertRaises(Forbidden):s.execute(p,plan)
            result=s.execute(e,plan)
            self.assertFalse(result["research_eligible"])
            self.assertFalse(result["deployment_authorized"])
            gate=PromotionGate(k);sec=g.issue("sec","security",600,"operator")
            with self.assertRaises(Forbidden):gate.review(e,result["id"],True,[ev])
            with self.assertRaises(Conflict):gate.review(sec,result["id"],True,[ev])
            gate.review(sec,result["id"],False,[ev])
            self.assertFalse(gate.inspect(result["id"],"operator")["research_review_eligible"])
            self.assertTrue(result["conservation"]["passed"])
            returns=report(k,"operator")
            self.assertEqual(returns["campaigns"]["completed"],1)
            self.assertEqual(returns["campaigns"]["currently_eligible"],0)
            self.assertFalse(returns["monetary_roi_proven"])
            with self.assertRaises(Conflict):s.execute(e,plan)
            with self.assertRaises(Conflict):s.freeze(p,a,b,suite(0))
