import tempfile
import unittest
from pathlib import Path
from atlas.core import Conflict,Forbidden
from atlas.tenant_vault import TenantVault
from atlas.tenant_quota import DEFAULTS
from atlas.tenant_checkpoint import TenantCheckpoint
class TenantResourcesTests(unittest.TestCase):
    def test_quota_and_checkpoint_noninterference(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);v=TenantVault(root/"vault")
            limits={**DEFAULTS,"missions":1,"tasks":1,"workers":1,"attempts":1,"parallel":1}
            a=v.create("a",600,"operator",limits);b=v.create("b",600,"operator",limits)
            spec={"goal":"fixture","tasks":[{"id":"r","title":"fixture","instruction":"fixture","kind":"research","effect":"read"}]}
            m=v.dispatch(a,"submit",{"spec":spec,"idem":"same"})
            self.assertEqual(v.dispatch(a,"submit",{"spec":spec,"idem":"same"})["id"],m["id"])
            with self.assertRaises(Conflict):v.dispatch(a,"submit",{"spec":spec,"idem":"new"})
            self.assertNotEqual(v.dispatch(b,"submit",{"spec":spec,"idem":"same"})["id"],m["id"])
            worker=v.dispatch(a,"worker_issue",{"principal":"worker","backend":"rakazo","mission":m["id"],"ttl":600})
            with self.assertRaises(Conflict):v.dispatch(a,"worker_issue",{"principal":"other","backend":"rakazo","mission":m["id"],"ttl":600})
            job=v.dispatch(a,"worker_dispatch",{"worker":worker,"operation":"claim_task","arguments":{}})
            self.assertEqual(job["mission"],m["id"])
            self.assertEqual(v.dispatch(a,"quota_status",{})["counts"]["attempts"],1)
            c=TenantCheckpoint(v,root/"backup");r=c.create("a",b"x"*32,"operator")
            self.assertTrue(c.rehearse("a",r,b"x"*32,"operator")["verified"])
            with self.assertRaises(Conflict):c.rehearse("b",r,b"x"*32,"operator")
            with self.assertRaises(Conflict):c.rehearse("a",r,b"y"*32,"operator")
            with self.assertRaises(Forbidden):c.create("a",b"x"*32,"tenant")
            self.assertEqual(v.dispatch(b,"quota_status",{})["counts"]["attempts"],0)
