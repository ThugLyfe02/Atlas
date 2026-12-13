import tempfile
import unittest
from atlas.core import Kernel,Conflict
from atlas.identity import Identities
from atlas.effect_policy import EffectPolicy
from atlas.adapter_registry import AdapterRegistry,GATES
from atlas.adapter_gateway import AdapterGateway
from atlas.handoff import Handoff
class GatewayTests(unittest.TestCase):
    def test_revocation_blocks_reservation(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db")
            m=k.submit({"goal":"fixture","tasks":[{"id":"a","title":"a","instruction":"fixture","kind":"operations","effect":"change","target":"fixture","verify":True}]},"fixture","operator")["id"]
            EffectPolicy(k).enable(m,"operator")
            ids=Identities(k);token=ids.issue("worker","rakazo",m,600,"operator")
            a=AdapterRegistry(k);manifest=a.register("rakazo","a"*40,"b"*64,"author","operator")
            qual=a.attest(manifest,"reviewer",{x:True for x in GATES},"c"*64,"operator")
            AdapterGateway(k).bind(m,manifest,qual,"worker","operator")
            with k.tx() as db:h=k.task(db,m,"a")["hash"]
            k.decide(m,"a",h,True,"operator")
            j=ids.dispatch(token,"claim_task",{})
            a.revoke(manifest,"operator")
            with self.assertRaises(Conflict):Handoff(k).reserve(token,m,"a",j["lease"],"d"*64)
