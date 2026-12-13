import unittest
from atlas.information_value import evaluate
class InformationTests(unittest.TestCase):
    def test_informative_and_uninformative(self):
        p={"a":5000,"b":5000}
        x=[{"id":"perfect","cost":2,"likelihood":{"a":10000,"b":0}},{"id":"noise","cost":1,"likelihood":{"a":5000,"b":5000}}]
        r=evaluate(p,x)
        self.assertEqual(r["ranked"][0]["id"],"perfect")
        self.assertAlmostEqual(r["ranked"][0]["expected_information_bits"],1)
        self.assertAlmostEqual(r["ranked"][1]["expected_information_bits"],0)
        with self.assertRaises(ValueError):evaluate({"a":1,"b":2},x)
