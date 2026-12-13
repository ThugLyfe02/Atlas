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
from atlas.flywheel import Flywheel
from atlas.research_outbox import ResearchOutbox

class FlywheelTests(unittest.TestCase):
    def test_positive_lifecycle_and_revocation(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");g=Governance(k);f=Factory(k);t=Treasury(k);c=Cortex(k)
            p=g.issue("p","proposer",600,"operator");e=g.issue("e","evaluator",600,"operator")
            s=g.issue("s","security",600,"operator");r=g.issue("r","release",600,"operator")
            ev=c.add("fixture","fixture",[],600,"operator")["id"]
            review_ev=c.add("review","fixture",[],600,"operator")["id"]
            def suite(offset,lower):
                cases=[]
                for i in range(20):
                    # Historical critical cases already lowercase: both programs preserve them.
                    text="  item "+str(offset+i)+"  " if i==19 else "  ITEM "+str(offset+i)+"  "
                    expected=text.strip().lower() if lower else text.strip()
                    cases.append(dict(id="c"+str(i),input=text,expected=expected,critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout"))
                return f.freeze(cases,"operator")
            def asset(offset,lower):
                a=Campaign(k).run(suite(offset,lower),["identity"],50,"operator")["id"]
                n=t.nominate(p,a);rep=t.reproduce(e,n,suite(offset+100,lower))
                return t.release(r,rep["id"],[ev])
            a=asset(0,False);b=asset(200,True)
            sh=ShadowCampaign(k);plan=sh.freeze(p,a,b,suite(400,True))
            result=sh.execute(e,plan)
            self.assertTrue(result["research_eligible"],result)
            PromotionGate(k).review(s,result["id"],True,[review_ev])
            fly=Flywheel(k)
            with self.assertRaises(Forbidden):fly.select(e,"slot",result["id"],0)
            receipt=fly.select(r,"slot",result["id"],0)
            self.assertFalse(receipt["deployment_authorized"])
            self.assertTrue(fly.sweep("operator")["selections"][0]["usable"])
            with self.assertRaises(Conflict):fly.select(r,"slot",result["id"],0)
            c.revoke(review_ev,"fixture","operator")
            self.assertFalse(fly.sweep("operator")["selections"][0]["usable"])
            fly.sweep("operator")
            out=ResearchOutbox(k)
            kinds=[]
            while True:
                job=out.claim(30,"operator")
                if not job:break
                kinds.append(job["body"]["kind"]);out.ack(job["id"],job["fence"],"operator")
            self.assertEqual(kinds.count("flywheel.requalification_required"),1)
            self.assertTrue(k.audit()["valid"])
