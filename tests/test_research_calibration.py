import unittest
from atlas.research_calibration import brier
class CalibrationTests(unittest.TestCase):
    def test_brier(self):
        self.assertIsNone(brier([]))
        self.assertEqual(brier([{"forecast_bps":10000,"released_by_deadline":True}]),0)
        self.assertEqual(brier([{"forecast_bps":7500,"released_by_deadline":False}]),.5625)
        self.assertEqual(brier([{"forecast_bps":5000,"released_by_deadline":True},{"forecast_bps":5000,"released_by_deadline":False}]),.25)
