import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.execution_trace import trace
from atlas.institutional_index import report
from atlas.cortex import Cortex
class ExecutionIndexTests(unittest.TestCase):
    def test_trace_result_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db")
            m=k.submit({"goal":"fixture","tasks":[{"id":"a","title":"a","instruction":"fixture","kind":"research","effect":"read"}]},"fixture","operator")["id"]
            j=k.claim("rakazo","rakazo")
            k.finish(m,"a",j["lease"],"rakazo",True,[{"source":"fixture","observation":"fixture"}],"fixture")
            self.assertEqual(trace(k,m,"operator")["tasks"]["a"]["attempts"],1)
            with k.tx() as db:db.execute("UPDATE task SET result='{}'")
            with self.assertRaises(Conflict):trace(k,m,"operator")
    def test_inventory_expiry(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db",lambda:1000.)
            e=Cortex(k).add("fixture","fixture",[],60,"operator")["id"]
            r=report(k,"operator")
            self.assertEqual(r["treasury"]["total"],0)
            self.assertEqual(r["evidence_expiring_within_24h"][0]["evidence"],e)
            self.assertFalse(r["production_qualified"])
            with self.assertRaises(Forbidden):report(k,"rakazo")
