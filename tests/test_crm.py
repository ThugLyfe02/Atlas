import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from atlas.core import Kernel,Conflict,Forbidden
from atlas.crm import CRM

class CRMTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.k=Kernel(d.name+"/db",clock=lambda:100)
        self.c=CRM(self.k)
    def put(self,oid,revision=0,**kw):
        return self.c.put(oid,revision,dict(title=oid,stage="new",objective="fixture",value_units=100,confidence=.4,due_at=None)|kw,"operator")
    def test_disabled_and_budget(self):
        self.put("a");self.put("b")
        self.assertEqual(self.c.tick("crm-scheduler")["status"],"disabled")
        self.c.configure(True,1,1,"operator")
        self.assertEqual(self.c.tick("crm-scheduler")["completed"],1)
        self.assertEqual(self.c.tick("crm-scheduler")["status"],"budget_exhausted")
    def test_revision_and_idempotency(self):
        self.put("a");self.c.configure(True,10,10,"operator")
        self.assertEqual(self.c.tick("crm-scheduler")["completed"],1)
        self.assertEqual(self.c.tick("crm-scheduler")["completed"],0)
        with self.assertRaises(Conflict):self.put("a")
        self.put("a",1,stage="active")
        self.assertEqual(self.c.tick("crm-scheduler")["completed"],1)
        self.assertEqual({x["state"] for x in self.c.inventory("operator")["work"]},{"done","superseded"})
    def test_concurrent_tick(self):
        self.put("a");self.c.configure(True,10,10,"operator")
        with ThreadPoolExecutor(4) as p:
            results=list(p.map(lambda _:self.c.tick("crm-scheduler"),range(4)))
        self.assertEqual(sum(x["completed"] for x in results),1)
    def test_scope_and_closed(self):
        self.put("a",stage="won");self.c.configure(True,10,10,"operator")
        self.assertEqual(self.c.tick("crm-scheduler")["completed"],0)
        with self.assertRaises(Forbidden):self.c.tick("rakazo")
        with self.assertRaises(Forbidden):self.c.configure(True,1,1,"crm-scheduler")
    def test_priority_and_stop(self):
        self.put("a",value_units=1000,confidence=1);self.put("b",due_at=10)
        self.c.configure(True,1,10,"operator");self.c.tick("crm-scheduler")
        self.assertEqual(self.c.inventory("operator")["work"][0]["opportunity"],"b")
        self.c.configure(False,1,10,"operator")
        self.assertEqual(self.c.tick("crm-scheduler")["status"],"disabled")
