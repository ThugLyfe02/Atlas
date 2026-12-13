import tempfile
import unittest
from atlas.core import Kernel,Forbidden
from atlas.interface import dispatch
from atlas.governance import Governance
class TreasuryGatewayTests(unittest.TestCase):
    def test_operator_and_role_boundaries(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");g=Governance(k)
            self.assertEqual(dispatch(k,"operator","treasury_inventory",{}),[])
            with self.assertRaises(Forbidden):dispatch(k,"rakazo","treasury_inventory",{})
            p=g.issue("p","proposer",600,"operator")
            with self.assertRaises(Forbidden):g.dispatch(p,"treasury_reproduce",{"nomination":"x","suite":"y"})
            with self.assertRaises(ValueError):g.dispatch(p,"treasury_nominate",{"campaign":"x","principal":"fake"})
