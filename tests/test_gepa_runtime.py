import importlib.util
import tempfile
import unittest
from atlas.core import Kernel,Conflict
from atlas.factory import Factory
from atlas.gepa_runtime import GEPAResearch

@unittest.skipUnless(importlib.util.find_spec("gepa"),"optional GEPA not installed")
class GEPATests(unittest.TestCase):
    def test_actual_optimizer(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db")
            cases=[dict(id="c"+str(i),input="  ITEM "+str(i)+"  ",expected="item "+str(i),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)]
            s=Factory(k).freeze(cases,"operator")
            r=GEPAResearch(k).run(s,300,"operator")
            self.assertTrue(r["report"]["superiority_signal"])
            self.assertLessEqual(r["metric_calls"],300)
            with self.assertRaises(Conflict):GEPAResearch(k).run(s,300,"operator")
