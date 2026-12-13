import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.frontier import Frontier
from atlas.antibody import Antibody

class CacheTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.k=Kernel(d.name+"/db");self.t=Treasury(self.k);self.f=Frontier(self.k)
        g=Governance(self.k)
        self.p=g.issue("proposer","proposer",600,"operator")
        self.e=g.issue("evaluator","evaluator",600,"operator")
        self.r=g.issue("release","release",600,"operator")
        c=Campaign(self.k).run(self.suite(0),["identity"],50,"operator")["id"]
        n=self.t.nominate(self.p,c)
        r=self.t.reproduce(self.e,n,self.suite(100))
        ev=Cortex(self.k).add("fixture","fixture",[],600,"operator")["id"]
        self.a=self.t.release(self.r,r["id"],[ev])
    def suite(self,offset,bad=False):
        return Factory(self.k).freeze([dict(id="c"+str(i),input="  ITEM "+str(i+offset)+"  ",expected=("wrong" if bad and i==19 else "item "+str(i+offset)),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
    def test_cache_reuse_and_revocation(self):
        from atlas.interface import dispatch
        first=dispatch(self.k,"operator","cache_execute",{"asset":self.a,"inputs":["  ITEM 999  ","  ITEM 999  "]})
        self.assertEqual(first["outputs"],["item 999","item 999"])
        self.assertEqual((first["hits"],first["misses"]),(1,1))
        self.assertGreater(first["transform_steps_avoided"],0)
        second=dispatch(self.k,"operator","cache_execute",{"asset":self.a,"inputs":["  ITEM 999  "]})
        self.assertEqual(second["hits"],1)
        with self.assertRaises(Forbidden):dispatch(self.k,"rakazo","cache_execute",{"asset":self.a,"inputs":["x"]})
        self.t.revoke(self.a,"operator")
        with self.assertRaises(Conflict):dispatch(self.k,"operator","cache_execute",{"asset":self.a,"inputs":["  ITEM 999  "]})
    def test_cache_corruption(self):
        from atlas.cognitive_cache import CognitiveCache
        c=CognitiveCache(self.k);c.execute(self.a,["x"],"operator")
        with self.k.tx() as db:db.execute("UPDATE cognitive_cache SET body=?",('{"body":{},"digest":"bad"}',))
        with self.assertRaises(Conflict):c.execute(self.a,["x"],"operator")
