import json
import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden,digest
from atlas.effect_policy import EffectPolicy
from atlas.execution_witness import ExecutionWitness
from atlas.identity import Identities
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.handoff import Handoff
class WitnessTests(unittest.TestCase):
    def test_witness_required_and_revocation(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");w=ExecutionWitness(k)
            m=k.submit({"goal":"fixture","tasks":[{"id":"a","title":"a","instruction":"fixture","kind":"operations","effect":"change","target":"fixture","verify":True}]},"fixture","operator")["id"]
            EffectPolicy(k).enable(m,"operator");w.enable(m,"operator")
            ids=Identities(k);token=ids.issue("worker","rakazo",m,600,"operator")
            with k.tx() as db:h=k.task(db,m,"a")["hash"]
            k.decide(m,"a",h,True,"operator");j=ids.dispatch(token,"claim_task",{})
            hand=Handoff(k);r=hand.reserve(token,m,"a",j["lease"],"a"*64)
            hand.receipt(token,r["id"],j["lease"],"fixture","observed")
            ids.dispatch(token,"complete_task",dict(mission=m,task="a",lease=j["lease"],success=True,summary="fixture",evidence=[{"source":"fixture","observation":"fixture"}]))
            with k.tx() as db:rh=digest(json.loads(k.task(db,m,"a")["result"]))
            def accept():return k.verify_result(m,"a",rh,True,"fixture","operator observation","operator")
            with self.assertRaises(Conflict):accept()
            g=Governance(k);e=g.issue("evaluator","evaluator",600,"operator")
            ev=Cortex(k).add("witness","fixture",[],600,"operator")["id"]
            with self.assertRaises(Forbidden):w.attest(e,m,"a",rh,"wrong",[ev])
            w.attest(e,m,"a",rh,"fixture",[ev])
            self.assertEqual(accept()["status"],"done")
