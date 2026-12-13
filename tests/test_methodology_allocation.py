import unittest
from atlas.methodology_allocation import lower_bound

class MethodologyAllocationTests(unittest.TestCase):
    def test_conservative_conversion_bounds(self):
        self.assertEqual(lower_bound(0,0),0)
        self.assertEqual(lower_bound(0,10),0)
        self.assertGreater(lower_bound(10,10),lower_bound(1,1))
        self.assertLess(lower_bound(1,1),10000)
        self.assertLess(lower_bound(2,10),lower_bound(2,2))
        with self.assertRaises(ValueError):lower_bound(3,2)
