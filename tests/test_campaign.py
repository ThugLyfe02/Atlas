import tempfile
import unittest
from pathlib import Path
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.compounding import Compounding
from atlas.cortex import Cortex
from atlas.continuity import backup

class CampaignTests(unittest.TestCase):
    def test_closed_loop_restore_and_revoke(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db")
            cases=[dict(id="c"+str(i),input="  ITEM "+str(i)+"  ",expected="item "+str(i),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)]
            s=Factory(k).freeze(cases,"operator"); c=Campaign(k)
            r=c.run(s,["identity"],50,"operator")
            self.assertTrue(r["report"]["superiority_signal"])
            self.assertEqual(r,c.run(s,["identity"],50,"operator"))
            with self.assertRaises(Conflict): c.run(s,["lower"],50,"operator")
            e=Cortex(k).add("local fixture result","fixture",[],600,"operator")["id"]
            a=c.preserve(r["id"],[e],"operator")["asset"]
            self.assertEqual(Compounding(k).recall(a,"operator")["program"],r["candidate"])
            dest=Path(d)/"restored";backup(k,dest,"operator");clone=Kernel(dest)
            self.assertEqual(Compounding(clone).recall(a,"operator")["campaign"],r["id"])
            Cortex(clone).revoke(e,"fixture","operator")
            with self.assertRaises(Conflict): Compounding(clone).recall(a,"operator")
            with self.assertRaises(Forbidden): c.inventory("rakazo")
    def test_no_automatic_preservation(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db"); c=Campaign(k)
            cases=[dict(id="c"+str(i),input=str(i),expected=str(i),critical=False,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)]
            s=Factory(k).freeze(cases,"operator")
            r=c.run(s,["identity"],10,"operator")
            self.assertFalse(r["report"]["superiority_signal"])
            with self.assertRaises(Conflict): c.preserve(r["id"],["x"],"operator")
