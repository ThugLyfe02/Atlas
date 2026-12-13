import unittest
from scripts.compound_catastrophe import run
class CatastropheTests(unittest.TestCase):
    def test_correlated_failure(self):
        r=run();self.assertTrue(r["passed"],r);self.assertEqual(len(r["checks"]),8)
