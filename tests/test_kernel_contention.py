import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from atlas.core import Kernel
from scripts.workflow_qualification import run

class KernelContentionTests(unittest.TestCase):
    def test_concurrent_fixture(self):
        result=run(64,8)
        self.assertTrue(result["passed"],result)
        self.assertEqual(result["completed"],64)
    def test_atomic_rollback(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"db";k=Kernel(path)
            with self.assertRaises(RuntimeError):
                with k.tx() as db:
                    k.event(db,"operator","fixture",{})
                    raise RuntimeError("rollback")
            self.assertEqual(Kernel(path).audit()["events"],0)
