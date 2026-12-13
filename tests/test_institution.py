import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from atlas.core import Kernel,Conflict,Forbidden
from atlas.institution import Institution

class InstitutionTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.k=Kernel(d.name+"/db");self.i=Institution(self.k)
        with self.k.tx() as db:
            self.k.event(db,"kernel","task.budget_exhausted",{"status":"blocked"})
    def test_disabled(self):
        self.assertEqual(self.i.tick("operator")["created"],0)
        with self.assertRaises(Forbidden):self.i.configure(True,3,"rakazo")
    def test_dedup_and_budget(self):
        self.i.configure(True,3,"operator")
        with ThreadPoolExecutor(4) as pool:
            rows=list(pool.map(lambda _:self.i.tick("crm-scheduler"),range(4)))
        self.assertEqual(sum(r["created"] for r in rows),1)
        s=self.i.snapshot("operator")
        self.assertEqual(s["research_policy"]["used"],3)
        self.assertEqual(len(s["research_proposals"]),1)
        self.assertEqual(len(s["functions"]),12)
        self.assertEqual(s["adapter_contracts"],22)
    def test_stop_guard(self):
        self.i.configure(True,3,"operator");mid=self.i.tick("operator")["missions"][0]
        self.i.configure(False,3,"operator")
        with self.k.tx() as db:
            with self.assertRaises(Conflict):self.i.guard(db,mid)
