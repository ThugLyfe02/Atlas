import tempfile
import unittest
from atlas.core import Kernel, Conflict, Forbidden
from atlas.cortex import Cortex
from atlas.compounding import Compounding
from atlas.capital import Capital
from atlas.interface import dispatch

class CapitalTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.k=Kernel(d.name+"/db");self.c=Capital(self.k)
        self.e=Cortex(self.k).add("fixture","fixture",[],600,"operator")["id"]
        self.rows=[dict(id="c"+str(i),baseline=False,candidate=True,baseline_cost=10,candidate_cost=5,critical=i==0) for i in range(30)]
        comp=Compounding(self.k)
        s=comp.study("base","candidate","fixture",self.rows,"operator")["id"]
        a=comp.asset("asset",s,[self.e],[],"operator")
        self.a=self.c.register(a,"owner","license-record","a"*64,"operator")["id"]
        self.cases=[dict(id=r["id"],critical=r["critical"]) for r in self.rows]
        self.t=self.c.freeze(self.a,"cohort",self.cases,"base","candidate",0,"operator")["id"]
    def test_economic_signal_and_replay(self):
        r=self.c.settle(self.t,self.rows,[self.e],"operator")
        self.assertTrue(r["conditional_economic_signal"])
        self.assertFalse(r["deployment_authorized"])
        self.assertEqual(r,self.c.settle(self.t,list(reversed(self.rows)),[self.e],"operator"))
        self.assertTrue(dispatch(self.k,"operator","capital_inspect",{"asset":self.a})["usable"])
        self.assertTrue(self.k.audit()["valid"])
    def test_frozen_cohort_and_immutable_outcome(self):
        with self.assertRaises(Conflict):self.c.settle(self.t,self.rows[:-1],[self.e],"operator")
        self.c.settle(self.t,self.rows,[self.e],"operator")
        self.rows[0]["candidate_cost"]=6
        with self.assertRaises(Conflict):self.c.settle(self.t,self.rows,[self.e],"operator")
    def test_critical_failure(self):
        self.rows[0]["candidate"]=False
        self.assertFalse(self.c.settle(self.t,self.rows,[self.e],"operator")["conditional_economic_signal"])
    def test_revocation(self):
        self.c.settle(self.t,self.rows,[self.e],"operator")
        Cortex(self.k).revoke(self.e,"fixture","operator")
        self.assertFalse(self.c.inspect(self.a,"operator")["trials"][0]["usable"])
    def test_quarantine_and_access(self):
        self.c.quarantine(self.a,"fixture","operator")
        with self.assertRaises(Conflict):self.c.settle(self.t,self.rows,[self.e],"operator")
        with self.assertRaises(Forbidden):dispatch(self.k,"rakazo","capital_inspect",{"asset":self.a})
    def test_integrity(self):
        self.c.settle(self.t,self.rows,[self.e],"operator")
        with self.k.tx() as db:db.execute("UPDATE capital_outcome SET body='{}'")
        with self.assertRaises(Conflict):self.c.inspect(self.a,"operator")
