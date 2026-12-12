import tempfile
import unittest
from atlas.core import Kernel,Forbidden,Conflict
from atlas.adapter_registry import AdapterRegistry,GATES,CONTRACTS
class AdapterTests(unittest.TestCase):
    def test_all_engine_contracts(self):
        self.assertEqual(len(CONTRACTS),21)
        with tempfile.TemporaryDirectory() as d:
            a=AdapterRegistry(Kernel(d+"/db"))
            for engine in CONTRACTS:
                m=a.register(engine,"a"*40,"b"*64,"author","operator")
                with self.assertRaises(Forbidden): a.attest(m,"author",dict.fromkeys(GATES,True),"c"*64,"operator")
                q=a.attest(m,"reviewer",dict.fromkeys(GATES,True),"c"*64,"operator")
                self.assertTrue(a.status(m,q,"operator")["review_eligible"])
                self.assertFalse(a.status(m,q,"operator")["runtime_authorized"])
                a.revoke(m,"operator")
                self.assertFalse(a.status(m,q,"operator")["review_eligible"])
    def test_failed_gate(self):
        with tempfile.TemporaryDirectory() as d:
            a=AdapterRegistry(Kernel(d+"/db"))
            m=a.register("ray","a"*40,"b"*64,"author","operator")
            q=a.attest(m,"reviewer",{**dict.fromkeys(GATES,True),"budget":False},"c"*64,"operator")
            self.assertFalse(a.status(m,q,"operator")["review_eligible"])
