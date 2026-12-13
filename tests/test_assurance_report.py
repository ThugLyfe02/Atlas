import tempfile
import unittest
from atlas.core import Kernel,Forbidden
from atlas.cortex import Cortex
from atlas.assurance_report import report
class AssuranceTests(unittest.TestCase):
    def test_observed_not_certified(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db")
            self.assertFalse(report(k,"operator")["controls"]["evidence_lifecycle"]["observed"])
            Cortex(k).add("fixture","fixture",[],600,"operator")
            r=report(k,"operator")
            self.assertTrue(r["controls"]["evidence_lifecycle"]["observed"])
            self.assertFalse(r["controls"]["evidence_lifecycle"]["control_effectiveness_proven"])
            self.assertFalse(r["certified"])
            self.assertEqual(r,report(k,"operator"))
            with self.assertRaises(Forbidden):report(k,"rakazo")
