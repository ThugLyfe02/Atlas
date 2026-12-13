import tempfile
import unittest
from atlas.core import Kernel,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.cognitive_cache import CognitiveCache
from atlas.capital_yield import report
class YieldTests(unittest.TestCase):
    def test_usage_and_revocation(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");g=Governance(k);t=Treasury(k);f=Factory(k)
            p=g.issue("p","proposer",600,"operator");e=g.issue("e","evaluator",600,"operator");r=g.issue("r","release",600,"operator")
            def suite(offset):
                return f.freeze([dict(id="c"+str(i),input="  ITEM "+str(offset+i)+"  ",expected="item "+str(offset+i),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            c=Campaign(k).run(suite(0),["identity"],50,"operator")["id"]
            n=t.nominate(p,c);rep=t.reproduce(e,n,suite(100))
            ev=Cortex(k).add("fixture","fixture",[],600,"operator")["id"]
            a=t.release(r,rep["id"],[ev]);cache=CognitiveCache(k)
            cache.execute(a,[" ITEM 1 "],"operator");cache.execute(a,[" ITEM 1 "],"operator")
            x=report(k,"operator")["assets"][0]
            self.assertEqual(x["reuse_fraction"],.5);self.assertTrue(x["currently_usable"])
            t.revoke(a,"operator")
            x=report(k,"operator")["assets"][0]
            self.assertFalse(x["currently_usable"]);self.assertIsNotNone(x["revoked_at"])
            with self.assertRaises(Forbidden):report(k,"rakazo")
