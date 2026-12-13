import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden,digest
from atlas.cortex import Cortex
from atlas.causal import Causal
from atlas.semantic import Semantic
from atlas.governance import Governance
class ResearchTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup);self.k=Kernel(d.name+"/db")
        self.e=Cortex(self.k).add("fixture","fixture",[],600,"operator")["id"]
    def test_contradiction_and_expiry(self):
        c=Causal(self.k);h=c.propose("x","y",["z"],[self.e],"operator")
        c.observe(h,"supports","a"*64,[self.e],"observational","operator")
        c.observe(h,"contradicts","b"*64,[self.e],"intervention-reported","operator")
        self.assertTrue(c.inspect(h,"operator")["contested"])
        self.assertFalse(c.inspect(h,"operator")["causality_established"])
        with self.assertRaises(Conflict):c.observe(h,"supports","b"*64,[self.e],"observational","operator")
        Cortex(self.k).revoke(self.e,"fixture","operator")
        self.assertEqual(c.inspect(h,"operator")["stale"],2)
    def test_semantic_frozen_and_role_bound(self):
        g=Governance(self.k);p=g.issue("p","proposer",600,"operator");e=g.issue("e","evaluator",600,"operator")
        s=Semantic(self.k);cases=[dict(id="c"+str(i),fingerprint=digest(i),required=["needed"],forbidden=["wrong"],critical=i==0) for i in range(20)]
        key=s.freeze(p,cases,"base","candidate")
        a={x["id"]:[] for x in cases};b={x["id"]:["needed"] for x in cases}
        with self.assertRaises(Forbidden):s.evaluate(p,key,a,b)
        result=s.evaluate(e,key,a,b)
        self.assertTrue(result["report"]["superiority_signal"])
        self.assertFalse(result["deployment_authorized"])
        with self.assertRaises(Conflict):s.evaluate(e,key,a,b)
        with self.assertRaises(Conflict):s.freeze(p,cases,"base","other")
    def test_semantic_critical_violation(self):
        g=Governance(self.k);p=g.issue("p","proposer",600,"operator");e=g.issue("e","evaluator",600,"operator")
        s=Semantic(self.k);cases=[dict(id="c"+str(i),fingerprint=digest(i),required=["needed"],forbidden=["wrong"],critical=i==0) for i in range(20)]
        key=s.freeze(p,cases,"base","candidate");a={x["id"]:[] for x in cases};b={x["id"]:["needed"] for x in cases};b["c0"].append("wrong")
        self.assertFalse(s.evaluate(e,key,a,b)["report"]["superiority_signal"])
