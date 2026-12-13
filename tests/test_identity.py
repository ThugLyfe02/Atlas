import tempfile
import unittest
from pathlib import Path
from atlas.core import Kernel, Forbidden, Conflict
from atlas.identity import Identities

class IdentityTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup)
        self.k=Kernel(Path(d.name)/"db")
        self.i=Identities(self.k)
        self.m=self.mission("one")
        self.n=self.mission("two")
        self.a=self.i.issue("worker-a","rakazo",self.m,600,"operator")
        self.b=self.i.issue("worker-b","rakazo",self.m,600,"operator")
    def mission(self,key):
        return self.k.submit({"goal":key,"tasks":[{"id":"r","title":"Research","instruction":"fixture","kind":"research","effect":"read","verify":True}]},key,"operator")["id"]
    def test_scoped_claim(self):
        self.assertEqual(self.i.dispatch(self.a,"claim_task",{})["mission"],self.m)
        self.assertEqual(self.k.claim("rakazo","rakazo")["mission"],self.n)
    def test_legacy_cannot_bypass_scope(self):
        self.assertEqual(self.k.claim("rakazo","rakazo")["mission"],self.n)
        self.assertIsNone(self.k.claim("rakazo","rakazo"))
    def test_peer_cannot_renew(self):
        j=self.i.dispatch(self.a,"claim_task",{})
        args={"mission":self.m,"task":"r","lease":j["lease"]}
        with self.assertRaises(Forbidden): self.i.dispatch(self.b,"renew_lease",args)
        with self.assertRaises(Forbidden): self.k.renew(self.m,"r",j["lease"],"rakazo")
        self.assertIn("expires",self.i.dispatch(self.a,"renew_lease",args))
    def test_revocation_fences(self):
        j=self.i.dispatch(self.a,"claim_task",{})
        self.i.revoke("worker-a","operator")
        with self.assertRaises(Forbidden): self.i.dispatch(self.a,"claim_task",{})
        replacement=self.i.dispatch(self.b,"claim_task",{})
        self.assertNotEqual(j["lease"],replacement["lease"])
    def test_operator_tools_denied(self):
        with self.assertRaises(Forbidden): self.i.dispatch(self.a,"list_missions",{})
        with self.assertRaises(Forbidden): self.i.issue("bad","rakazo",self.m,600,"rakazo")
    def test_completion(self):
        j=self.i.dispatch(self.a,"claim_task",{})
        out=self.i.dispatch(self.a,"complete_task",{"mission":self.m,"task":"r","lease":j["lease"],"success":True,"summary":"fixture","evidence":[{"source":"fixture","observation":"checked"}]})
        self.assertEqual(out["status"],"verification")
