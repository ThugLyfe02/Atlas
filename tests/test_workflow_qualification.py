import unittest
from scripts.workflow_qualification import run
class WorkflowQualificationTests(unittest.TestCase):
    def test_concurrent_campaign(self):
        r=run(20,4);self.assertTrue(r["passed"],r)
        self.assertEqual(r["completed"],20)
