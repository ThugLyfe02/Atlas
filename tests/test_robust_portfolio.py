import unittest
from atlas.robust_portfolio import select
class RobustTests(unittest.TestCase):
    def test_shared_domain_hedge(self):
        options=[{"id":"a","cost":1,"domains":["shared"]},{"id":"b","cost":1,"domains":["shared"]},{"id":"c","cost":3,"domains":["other"]}]
        scenarios=[{"id":"loss-shared","withdraw":["shared"]},{"id":"loss-other","withdraw":["other"]}]
        r=select(options,scenarios,4,1)
        self.assertEqual(r["selected"],["a","c"]);self.assertTrue(r["feasible"])
        self.assertFalse(select(options,scenarios,2,1)["feasible"])
        self.assertEqual(r,select(list(reversed(options)),list(reversed(scenarios)),4,1))
    def test_unknown_domain(self):
        with self.assertRaises(ValueError):select([{"id":"a","cost":1,"domains":["x"]}],[{"id":"s","withdraw":["y"]}],1,1)
