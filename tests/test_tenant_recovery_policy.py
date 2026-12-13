import copy
import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path
from atlas.core import Conflict,Forbidden
from atlas.tenant_vault import TenantVault
from atlas.encrypted_checkpoint import EncryptedCheckpoint

from atlas.tenant_checkpoint import TenantCheckpoint
from atlas.tenant_recovery_policy import TenantRecoveryPolicy

@unittest.skipUnless(importlib.util.find_spec("cryptography"),"optional encrypted checkpoint dependency")
class TenantRecoveryPolicyTests(unittest.TestCase):
    def test_required_encryption_and_stale_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);now=[1000.];v=TenantVault(root/"vault",clock=lambda:now[0])
            v.create("a",600,"operator");v.create("b",600,"operator")
            p=TenantRecoveryPolicy(v);plain=TenantCheckpoint(v,root/"plain")
            old=plain.create("a",b"x"*32,"operator")
            p.configure("a",60,"operator")
            with self.assertRaises(Conflict):p.configure("a",120,"operator")
            with self.assertRaises(Forbidden):plain.create("a",b"x"*32,"operator")
            with self.assertRaises(Forbidden):plain.rehearse("a",old,b"x"*32,"operator")
            self.assertFalse(p.status("a","operator")["freshness_objective_met"])
            self.assertFalse(p.status("b","operator")["encrypted_required"])
            c=EncryptedCheckpoint(v,root/"encrypted");r=c.create("a",b"x"*32,"operator")
            c.rehearse("a",r,b"x"*32,"operator")
            self.assertTrue(p.status("a","operator")["freshness_objective_met"])
            now[0]+=60;c.rehearse("a",r,b"x"*32,"operator")
            self.assertFalse(p.status("a","operator")["freshness_objective_met"])
            fresh=c.create("a",b"x"*32,"operator");c.rehearse("a",fresh,b"x"*32,"operator")
            self.assertTrue(p.status("a","operator")["freshness_objective_met"])
