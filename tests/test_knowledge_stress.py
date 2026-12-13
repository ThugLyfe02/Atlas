import unittest
from scripts.knowledge_stress import run
class KnowledgeStressTests(unittest.TestCase):
    def test_cross_subsystem_invalidation(self):
        r=run();self.assertTrue(r["passed"],r);self.assertEqual(len(r["checks"]),7)
