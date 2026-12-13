import os
import tempfile
import unittest
from unittest.mock import patch
from atlas.core import Kernel
from atlas.opa_runtime import claim_allowed

class OPATests(unittest.TestCase):
    def test_fail_closed_and_legacy(self):
        with patch.dict(os.environ,{},clear=True):
            self.assertTrue(claim_allowed({"effect":"read"},"rakazo",1))
        with patch.dict(os.environ,{"ATLAS_OPA_BINARY":"/missing/opa","ATLAS_OPA_POLICY":"/missing/policy"},clear=True):
            self.assertFalse(claim_allowed({"effect":"read","verify":True},"rakazo",1))
            with tempfile.TemporaryDirectory() as d:
                k=Kernel(d+"/db")
                k.submit({"goal":"fixture","tasks":[{"id":"r","title":"r","instruction":"fixture","kind":"research","effect":"read","verify":True}]},"fixture","operator")
                self.assertIsNone(k.claim("rakazo","rakazo"))
    def test_actual_opa_when_configured(self):
        if not os.environ.get("ATLAS_OPA_BINARY"):self.skipTest("real OPA binary not configured")
        self.assertTrue(claim_allowed({"effect":"read","verify":True},"rakazo",1))
        self.assertFalse(claim_allowed({"effect":"send","verify":True},"rakazo",1))
        self.assertFalse(claim_allowed({"effect":"read","verify":False},"rakazo",1))
        self.assertFalse(claim_allowed({"effect":"read","verify":True},"rakazo",4))
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db")
            k.submit({"goal":"fixture","tasks":[{"id":"r","title":"r","instruction":"fixture","kind":"research","effect":"read","verify":True}]},"fixture","operator")
            self.assertIsNotNone(k.claim("rakazo","rakazo"))
