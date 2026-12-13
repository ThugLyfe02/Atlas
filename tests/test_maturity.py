import tempfile
import unittest
from atlas.core import Kernel,Forbidden
from atlas.maturity import maturity
class MaturityTests(unittest.TestCase):
    def test_no_false_credit(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");r=maturity(k,"operator")
            self.assertTrue(all(x["activity_coverage_percent"]==0 for x in r["components"].values()))
            k.submit({"goal":"fixture","tasks":[{"id":"a","title":"a","instruction":"a","kind":"research","effect":"read"}]},"fixture","operator")
            r=maturity(k,"operator")
            self.assertEqual(r["components"]["durability"]["activity_coverage_percent"],33.3)
            self.assertFalse(r["components"]["durability"]["production_qualified"])
            with self.assertRaises(Forbidden):maturity(k,"rakazo")
