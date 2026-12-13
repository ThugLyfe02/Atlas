import copy
import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path
from atlas.core import Conflict,Forbidden
from atlas.tenant_vault import TenantVault
from atlas.encrypted_checkpoint import EncryptedCheckpoint

@unittest.skipUnless(importlib.util.find_spec("cryptography"),"optional encrypted checkpoint dependency")
class EncryptedCheckpointTests(unittest.TestCase):
    def test_authentication_and_tenant_binding(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);v=TenantVault(root/"vault")
            a=v.create("a",600,"operator");v.create("b",600,"operator")
            v.dispatch(a,"evidence_add",{"claim":"private-marker-unique","source":"fixture","parents":[],"ttl_seconds":600})
            c=EncryptedCheckpoint(v,root/"backup")
            r=c.create("a",b"x"*32,"operator")
            path=root/"backup"/r["header"]["file"]
            self.assertNotIn(b"private-marker-unique",path.read_bytes())
            self.assertTrue(c.rehearse("a",r,b"x"*32,"operator")["verified"])
            with self.assertRaises(Conflict):c.rehearse("b",r,b"x"*32,"operator")
            with self.assertRaises(Conflict):c.rehearse("a",r,b"y"*32,"operator")
            with self.assertRaises(Forbidden):c.create("a",b"x"*32,"tenant")
            changed=copy.deepcopy(r);changed["header"]["plain_sha256"]="0"*64
            with self.assertRaises(Conflict):c.rehearse("a",changed,b"x"*32,"operator")
            data=path.read_bytes();path.write_bytes(bytes([data[0]^1])+data[1:])
            changed=copy.deepcopy(r);changed["cipher_sha256"]=hashlib.sha256(path.read_bytes()).hexdigest()
            with self.assertRaises(Conflict):c.rehearse("a",changed,b"x"*32,"operator")
