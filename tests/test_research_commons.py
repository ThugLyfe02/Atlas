import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.research_commons import ResearchCommons
class ResearchCommonsTests(unittest.TestCase):
    def test_negative_history_and_renamed_cases(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");f=Factory(k);r=ResearchCommons(k)
            cases=[dict(id="c"+str(i),input="ITEM "+str(i),expected="impossible",critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)]
            suite=f.freeze(cases,"operator")
            result=Campaign(k).run(suite,["identity"],20,"operator")
            self.assertFalse(result["report"]["superiority_signal"])
            renamed=f.freeze([dict(c,id="other"+str(i)) for i,c in enumerate(reversed(cases))],"operator")
            out=r.lookup(renamed,"operator")
            self.assertEqual(len(out["records"]),1)
            self.assertEqual(out["records"][0]["source"],result["id"])
            self.assertFalse(out["records"][0]["eligible"])
            self.assertEqual(r.backfill("operator")["indexed"],0)
            with self.assertRaises(Forbidden):r.lookup(suite,"rakazo")
            with k.tx() as db:db.execute("DELETE FROM research_commons")
            self.assertEqual(r.backfill("operator")["indexed"],1)
            self.assertEqual(r.lookup(renamed,"operator"),out)
