import unittest
from atlas.evaluator_assurance import mutation_audit,calibration
class EvaluatorAssuranceTests(unittest.TestCase):
    def test_mutations(self):
        r=mutation_audit();self.assertTrue(r["passed"],r);self.assertEqual(len(r["checks"]),9)
        self.assertTrue(r["semantic_lie_detected_by_reexecution"]);self.assertFalse(r["protocol_alone_proves_truth"])
    def test_calibration(self):
        rows=[{"id":"c"+str(i),"confidence_bps":10000,"correct":i<10} for i in range(20)]
        r=calibration(rows);self.assertEqual(r["brier_score"],.5);self.assertEqual(r["expected_calibration_error"],.5)
        self.assertEqual(r,calibration(list(reversed(rows))))
        with self.assertRaises(ValueError):calibration(rows+rows)
