import tempfile
import unittest
from atlas.core import Kernel,Conflict
from atlas.cortex import Cortex
from atlas.knowledge_hygiene import inspect
from atlas.research_opportunity import discover,plan
class KnowledgeTests(unittest.TestCase):
    def test_exact_groups_preserve_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");c=Cortex(k)
            a=c.add("claim","source-a",[],600,"operator")["id"]
            b=c.add("claim","source-b",[],600,"operator")["id"]
            c.add("not claim","source-c",[],600,"operator")
            r=inspect(k,"operator")
            self.assertEqual(r["redundant_nodes"],1)
            self.assertEqual(r["unique_exact_claims"],2)
            c.revoke(a,"fixture","operator")
            self.assertEqual(inspect(k,"operator")["redundant_nodes"],0)
    def test_observed_opportunity(self):
        with tempfile.TemporaryDirectory() as d:
            now=[1000.];k=Kernel(d+"/db",lambda:now[0])
            k.submit({"goal":"fixture","tasks":[{"id":"a","title":"a","instruction":"a","kind":"research","effect":"read"}]},"fixture","operator")
            k.claim("rakazo","rakazo",10);now[0]+=11;k.missions()
            o=discover(k,"operator")[0]
            x=dict(id=o["id"],cost=1,risk=1,value=5,confidence_bps=9000)
            self.assertEqual(plan(k,[x],1,1,"operator")["selected"],[o["id"]])
            with self.assertRaises(Conflict):plan(k,[{**x,"id":"unobserved"}],1,1,"operator")
