import tempfile
import unittest
from pathlib import Path
from atlas.core import Kernel, Conflict, Forbidden
from atlas.tribunal import Tribunal

class TribunalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.t=Tribunal(Kernel(Path(self.tmp.name)/"atlas.db"))
        self.c=self.t.propose("author","a"*64,"b"*64,"recovery")
    def review(self):
        self.t.review(self.c,"test","evaluator",True,"fixture")
        self.t.review(self.c,"audit","security",True,"fixture")
    def test_independent_activation(self):
        self.review()
        self.assertEqual(self.t.activate(self.c,"captain",0,"operator")["generation"],1)
        with self.assertRaises(Conflict): self.t.activate(self.c,"captain",0,"operator")
    def test_no_self_review(self):
        with self.assertRaises(Forbidden): self.t.review(self.c,"author","evaluator",True,"fixture")
    def test_no_dual_role(self):
        self.t.review(self.c,"test","evaluator",True,"fixture")
        with self.assertRaises(Forbidden): self.t.review(self.c,"test","security",True,"fixture")
    def test_no_self_activation(self):
        self.review()
        for principal in ("author","test","audit"):
            with self.assertRaises(Forbidden): self.t.activate(self.c,principal,0,"operator")
    def test_missing_review(self):
        with self.assertRaises(Conflict): self.t.activate(self.c,"captain",0,"operator")
    def test_negative_review(self):
        self.t.review(self.c,"test","evaluator",True,"fixture")
        self.t.review(self.c,"audit","security",False,"fixture")
        with self.assertRaises(Conflict): self.t.activate(self.c,"captain",0,"operator")
    def test_worker_denied(self):
        self.review()
        with self.assertRaises(Forbidden): self.t.activate(self.c,"captain",0,"rakazo")
