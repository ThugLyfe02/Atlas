import tempfile
import unittest
from unittest.mock import patch
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.novelty import Novelty
from atlas.gepa_runtime import GEPAResearch

class NoveltyTests(unittest.TestCase):
    def test_renamed_cohort_and_cross_split_rejected_before_optimizer(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");f=Factory(k)
            def cases(offset):
                return [dict(id="c"+str(i),input="  ITEM "+str(i+offset)+"  ",expected="item "+str(i+offset),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)]
            a=f.freeze(cases(0),"operator")
            Campaign(k).run(a,["identity"],50,"operator")
            n=Novelty(k)
            with self.assertRaises(Forbidden):n.enable("rakazo")
            n.enable("operator")
            renamed=f.freeze([dict(c,id="r"+str(i)) for i,c in enumerate(cases(0))],"operator")
            with self.assertRaises(Conflict):Campaign(k).run(renamed,["identity"],50,"operator")
            crossed=cases(100);crossed[0]["input"]=cases(0)[19]["input"]
            s=f.freeze(crossed,"operator")
            with patch("atlas.gepa_runtime.optimize_local") as opt:
                with self.assertRaises(Conflict):GEPAResearch(k).run(s,300,"operator")
                opt.assert_not_called()
            fresh=f.freeze(cases(200),"operator")
            self.assertTrue(Campaign(k).run(fresh,["identity"],50,"operator")["report"]["superiority_signal"])
