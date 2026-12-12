import tempfile
import unittest
from atlas.core import Kernel, Conflict, Forbidden
from atlas.factory import Factory, prioritize

class FactoryTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup)
        self.f=Factory(Kernel(d.name+"/db"))
    def genome(self,name):
        return self.f.genome(name,[dict(id=name,title=name,instruction="fixture",kind="research")],2,"operator")
    def test_recombine(self):
        a,b=self.genome("a"),self.genome("b")
        self.assertEqual(self.f.recombine(a,b,"hybrid","operator"),self.f.recombine(b,a,"hybrid","operator"))
    def test_no_effect(self):
        with self.assertRaises(ValueError): self.f.genome("a",[dict(id="a",title="a",instruction="x",kind="research",effect="send")],2,"operator")
    def test_operator_gate(self):
        with self.assertRaises(Forbidden): self.f.genome("a",[],2,"rakazo")
    def test_overlap(self):
        a=self.genome("a")
        with self.assertRaises(Conflict): self.f.recombine(a,a,"hybrid","operator")
    def cases(self):
        return [dict(id="c"+str(i),input=i,expected=i,critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)]
    def test_frozen_holdout(self):
        a,b=self.genome("a"),self.genome("b")
        s=self.f.freeze(self.cases(),"operator")
        good={"c"+str(i):i for i in range(10,20)}
        bad={k:-1 for k in good}
        self.assertTrue(self.f.trial(a,b,s,bad,good,"operator")["eligible_for_review"])
        good["c19"]=-1
        self.assertFalse(self.f.trial(a,b,s,bad,good,"operator")["eligible_for_review"])
    def test_duplicate_inputs(self):
        c=self.cases(); c[19]["input"]=0
        with self.assertRaises(ValueError): self.f.freeze(c,"operator")
    def test_prioritize(self):
        self.assertEqual(prioritize([dict(id="a",cost=2,impact=1,confidence=1),dict(id="b",cost=3,impact=0.2,confidence=1)],3)["selected"],["a"])
