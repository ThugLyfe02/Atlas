import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from atlas.core import Kernel,Forbidden,Conflict
from atlas.crm import CRM
from atlas.economy import Economy
class EconomyTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.k=Kernel(d.name+"/db");self.c=CRM(self.k);self.e=Economy(self.k)
        self.body=dict(title="fixture",stage="new",objective="fixture",value_units=100,confidence=.8,due_at=None)
        self.c.put("a",0,self.body,"operator")
        self.c.configure(True,10,100,"operator")
    def test_atomic_admission(self):
        self.e.configure(True,3,"operator")
        with ThreadPoolExecutor(4) as pool:
            rows=list(pool.map(lambda _:self.e.tick("crm-scheduler"),range(4)))
        self.assertEqual(sum(r["created"] for r in rows),1)
        self.assertEqual(self.e.inventory("operator")["policy"]["used"],3)
        self.assertEqual(len(self.k.missions()),1)
    def test_verified_pipeline(self):
        self.e.configure(True,3,"operator");mid=self.e.tick("operator")["missions"][0]
        for backend in ("rakazo","infinitary"):
            j=self.k.claim(backend,backend)
            self.k.finish(mid,j["task"]["id"],j["lease"],backend,True,[{"source":"fixture","observation":"fixture"}],"fixture")
            t=next(t for t in self.k.missions()[0]["tasks"] if t["id"]==j["task"]["id"])
            self.k.verify_result(mid,t["id"],t["result_hash"],True,"fixture","checked","operator")
        self.e.tick("operator")
        self.assertEqual(self.e.inventory("operator")["missions"][0]["state"],"verified")
    def test_stale_fencing(self):
        self.e.configure(True,6,"operator");mid=self.e.tick("operator")["missions"][0]
        j=self.k.claim("rakazo","rakazo")
        self.c.put("a",1,{**self.body,"stage":"won"},"operator")
        self.e.tick("operator")
        with self.assertRaises(Conflict):self.k.finish(mid,j["task"]["id"],j["lease"],"rakazo",True,[{"source":"fixture","observation":"fixture"}],"fixture")
        self.assertEqual(self.e.inventory("operator")["missions"][0]["state"],"superseded")
    def test_disabled_and_authority(self):
        self.assertEqual(self.e.tick("operator")["created"],0)
        with self.assertRaises(Forbidden):self.e.configure(True,10,"rakazo")
        self.e.configure(True,3,"operator");self.e.tick("operator")
        self.c.configure(False,10,100,"operator");self.e.tick("operator")
        self.assertIsNone(self.k.claim("rakazo","rakazo"))

    def test_stop_without_scheduler_tick(self):
        self.e.configure(True,3,"operator");mid=self.e.tick("operator")["missions"][0]
        j=self.k.claim("rakazo","rakazo")
        self.e.configure(False,3,"operator")
        with self.assertRaises(Conflict):
            self.k.renew(mid,j["task"]["id"],j["lease"],"rakazo")
        with self.assertRaises(Conflict):
            self.k.finish(mid,j["task"]["id"],j["lease"],"rakazo",True,[{"source":"fixture","observation":"fixture"}],"fixture")
        self.assertIsNone(self.k.claim("infinitary","infinitary"))
    def test_stale_unclaimed_without_scheduler_tick(self):
        self.e.configure(True,3,"operator");self.e.tick("operator")
        self.c.put("a",1,{**self.body,"stage":"won"},"operator")
        self.assertIsNone(self.k.claim("rakazo","rakazo"))
