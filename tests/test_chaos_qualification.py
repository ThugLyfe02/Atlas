import unittest
from scripts.chaos_qualification import run
class ChaosTests(unittest.TestCase):
    def test_isolated_crash(self):
        result=run()
        self.assertTrue(result["passed"],result)
        self.assertEqual(len(result["checks"]),6)
