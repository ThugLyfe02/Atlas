import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.cortex import Cortex
from atlas.compounding import Compounding
from atlas.capital import Capital
from atlas.governance import Governance
from atlas.succession import Succession
class SuccessionTests(unittest.TestCase):
    def test_generation_and_invalidation(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");c=Capital(k);g=Governance(k);s=Succession(k)
            p=g.issue("p","proposer",600,"operator");r=g.issue("r","release",600,"operator")
            e=Cortex(k).add("fixture","fixture",[],600,"operator")["id"]
            rows=[dict(id="c"+str(i),baseline=False,candidate=True,baseline_cost=10,candidate_cost=5,critical=i==0) for i in range(30)]
            comp=Compounding(k);study=comp.study("base","candidate","fixture",rows,"operator")["id"]
            a=comp.asset("asset",study,[e],[],"operator");a=c.register(a,"owner","license","a"*64,"operator")["id"]
            trial=c.freeze(a,"cohort",[dict(id=x["id"],critical=x["critical"]) for x in rows],"base","candidate",0,"operator")["id"]
            c.settle(trial,rows,[e],"operator")
            plan=s.propose(p,"route","base","candidate",a,trial)
            with self.assertRaises(Forbidden):s.select(p,plan,0)
            self.assertEqual(s.select(r,plan,0)["generation"],1)
            with self.assertRaises(Conflict):s.select(r,plan,0)
            self.assertTrue(s.inspect("route","operator")["usable"])
            Cortex(k).revoke(e,"fixture","operator")
            self.assertFalse(s.inspect("route","operator")["usable"])
            with self.assertRaises(Conflict):s.select(r,plan,1)
