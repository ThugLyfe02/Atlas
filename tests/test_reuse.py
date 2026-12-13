import tempfile
import unittest
from atlas.core import Kernel,Forbidden,Missing
from atlas.reuse import Reuse
from atlas.governance import Governance
class ReuseTests(unittest.TestCase):
    def test_authority_and_missing(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");r=Reuse(k);g=Governance(k)
            p=g.issue("p","proposer",600,"operator")
            with self.assertRaises(Forbidden):r.compress(p,"absent","absent")
            with self.assertRaises(Missing):r.inspect("absent","operator")
            with self.assertRaises(Forbidden):r.inspect("absent","rakazo")
