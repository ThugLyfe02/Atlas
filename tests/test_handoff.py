import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.identity import Identities
from atlas.handoff import Handoff

class HandoffTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.k=Kernel(d.name+"/db");self.h=Handoff(self.k)
        self.m=self.k.submit({"goal":"fixture","tasks":[{"id":"a","title":"fixture","instruction":"fixture","kind":"operations","effect":"change","target":"fixture","verify":True}]},"fixture","operator")["id"]
        with self.k.tx() as db: h=self.k.task(db,self.m,"a")["hash"]
        self.k.decide(self.m,"a",h,True,"operator")
        self.token=Identities(self.k).issue("worker","rakazo",self.m,600,"operator")
        self.job=Identities(self.k).dispatch(self.token,"claim_task",{})
    def reserve(self):
        return self.h.reserve(self.token,self.m,"a",self.job["lease"],"a"*64)
    def test_single_handoff_and_receipt(self):
        r=self.reserve();self.assertTrue(r["dispatch_permitted"])
        self.assertFalse(self.reserve()["dispatch_permitted"])
        self.h.receipt(self.token,r["id"],self.job["lease"],"ref","observed")
        self.assertEqual(self.h.inventory("operator")[0]["receipt"]["provider_ref"],"ref")
        with self.assertRaises(Conflict):self.h.receipt(self.token,r["id"],self.job["lease"],"other","observed")
    def test_request_mutation(self):
        self.reserve()
        with self.assertRaises(Conflict):self.h.reserve(self.token,self.m,"a",self.job["lease"],"b"*64)
    def test_revocation(self):
        self.reserve();Identities(self.k).revoke("worker","operator")
        with self.assertRaises(Forbidden):self.reserve()
    def test_restart(self):
        self.reserve();self.h=Handoff(Kernel(self.k.path))
        self.assertFalse(self.reserve()["dispatch_permitted"])
        self.assertTrue(self.k.audit()["valid"])
