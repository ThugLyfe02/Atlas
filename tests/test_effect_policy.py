import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden,digest
from atlas.effect_policy import EffectPolicy
from atlas.identity import Identities
from atlas.handoff import Handoff
class EffectPolicyTests(unittest.TestCase):
    def test_strict_effect_completion(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db")
            m=k.submit({"goal":"fixture","tasks":[{"id":"a","title":"fixture","instruction":"fixture","kind":"operations","effect":"change","target":"fixture","verify":True}]},"fixture","operator")["id"]
            EffectPolicy(k).enable(m,"operator")
            with k.tx() as db:h=k.task(db,m,"a")["hash"]
            k.decide(m,"a",h,True,"operator")
            self.assertIsNone(k.claim("rakazo","rakazo"))
            ids=Identities(k);token=ids.issue("worker","rakazo",m,600,"operator")
            j=ids.dispatch(token,"claim_task",{})
            args=dict(mission=m,task="a",lease=j["lease"],success=True,summary="fixture",evidence=[{"source":"fixture","observation":"fixture"}])
            with self.assertRaises(Conflict):ids.dispatch(token,"complete_task",args)
            hand=Handoff(k);r=hand.reserve(token,m,"a",j["lease"],"a"*64)
            hand.receipt(token,r["id"],j["lease"],"fixture","observed")
            self.assertEqual(ids.dispatch(token,"complete_task",args)["status"],"verification")
            with k.tx() as db:
                import json
                result=digest(json.loads(k.task(db,m,"a")["result"]))
            self.assertEqual(k.verify_result(m,"a",result,True,"fixture","operator observed","operator")["status"],"done")
    def test_cannot_enable_after_claim(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db")
            m=k.submit({"goal":"fixture","tasks":[{"id":"a","title":"fixture","instruction":"fixture","kind":"research","effect":"read"}]},"fixture","operator")["id"]
            k.claim("rakazo","rakazo")
            with self.assertRaises(Conflict):EffectPolicy(k).enable(m,"operator")
            with self.assertRaises(Forbidden):EffectPolicy(k).enable(m,"rakazo")
