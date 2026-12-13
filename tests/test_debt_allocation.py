import unittest
from atlas.debt_allocation import allocate
from atlas.core import Conflict

class DebtAllocationTests(unittest.TestCase):
    def test_shared_dependency_and_no_double_count(self):
        nodes={"root":{"state":"unavailable","parents":[],"usage":1},"left":{"state":"unavailable","parents":["root"],"usage":2},"right":{"state":"qualified","parents":["root"],"usage":3},"leaf":{"state":"qualified","parents":["left","right"],"usage":100},"other":{"state":"unavailable","parents":[],"usage":20}}
        r=allocate(nodes,{"root":2,"left":2,"other":3},4)
        self.assertEqual(r["selected"],["root","left"])
        self.assertEqual(r["historical_invocations_exposed"],106)
        self.assertEqual(r["hypothetical_restored"],["leaf","left","right","root"])
    def test_revoked_parent_cannot_be_bypassed(self):
        nodes={"root":{"state":"revoked","parents":[],"usage":1},"child":{"state":"unavailable","parents":["root"],"usage":100}}
        self.assertEqual(allocate(nodes,{"child":1},1)["selected"],[])
        with self.assertRaises(Conflict):allocate(nodes,{"root":1},1)
    def test_cycle_fails_closed(self):
        nodes={"a":{"state":"unavailable","parents":["b"],"usage":1},"b":{"state":"qualified","parents":["a"],"usage":1}}
        with self.assertRaises(Conflict):allocate(nodes,{"a":1},1)
