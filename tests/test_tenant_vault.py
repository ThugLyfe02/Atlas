import tempfile
import unittest
from pathlib import Path
from atlas.core import Conflict,Forbidden,Missing
from atlas.tenant_vault import TenantVault

class TenantVaultTests(unittest.TestCase):
    def test_noninterference_and_revoke(self):
        with tempfile.TemporaryDirectory() as d:
            vault=TenantVault(Path(d));a=vault.create("a",600,"operator");b=vault.create("b",600,"operator")
            spec={"goal":"private","tasks":[{"id":"r","title":"fixture","instruction":"fixture","kind":"research","effect":"read"}]}
            x=vault.dispatch(a,"submit",{"spec":spec,"idem":"same"})["id"]
            y=vault.dispatch(b,"submit",{"spec":spec,"idem":"same"})["id"]
            self.assertNotEqual(x,y)
            self.assertEqual([m["id"] for m in vault.dispatch(a,"missions",{})],[x])
            self.assertEqual([m["id"] for m in vault.dispatch(b,"missions",{})],[y])
            node=vault.dispatch(a,"evidence_add",{"claim":"private A","source":"fixture","parents":[],"ttl_seconds":600})["id"]
            with self.assertRaises(Missing):vault.dispatch(b,"evidence_status",{"node":node})
            with self.assertRaises(Missing):vault.dispatch(b,"worker_issue",{"principal":"worker","backend":"rakazo","mission":x,"ttl":600})
            worker=vault.dispatch(a,"worker_issue",{"principal":"worker","backend":"rakazo","mission":x,"ttl":600})
            with self.assertRaises(Forbidden):vault.dispatch(b,"worker_dispatch",{"worker":worker,"operation":"claim_task","arguments":{}})
            job=vault.dispatch(a,"worker_dispatch",{"worker":worker,"operation":"claim_task","arguments":{}})
            self.assertEqual(job["mission"],x)
            with self.assertRaises(Forbidden):vault.dispatch(a,"worker_dispatch",{"worker":worker,"operation":"complete_task","arguments":{"mission":y,"task":"r","lease":job["lease"],"success":True,"summary":"fixture","evidence":[{"source":"fixture","observation":"fixture"}]}})
            effect={**spec,"tasks":[{**spec["tasks"][0],"effect":"change","target":"fixture"}]}
            with self.assertRaises(Forbidden):vault.dispatch(a,"submit",{"spec":effect,"idem":"effect"})
            with self.assertRaises(Forbidden):vault.dispatch(a,"list_events",{})
            vault.revoke("a","operator")
            with self.assertRaises(Forbidden):vault.dispatch(a,"missions",{})
            self.assertEqual(vault.dispatch(b,"missions",{})[0]["id"],y)
    def test_symlink_root_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);private=root/"private";private.mkdir(mode=0o700)
            link=root/"link";link.symlink_to(private,target_is_directory=True)
            with self.assertRaises(Forbidden):TenantVault(link)
