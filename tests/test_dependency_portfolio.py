import tempfile
import unittest
from atlas.core import Kernel,Forbidden
from atlas.cortex import Cortex
from atlas.compounding import Compounding
from atlas.dependency_intelligence import impact
from atlas.research_portfolio import allocate

class DependencyPortfolioTests(unittest.TestCase):
    def test_transitive_impact(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");c=Cortex(k);comp=Compounding(k)
            e=c.add("root","fixture",[],600,"operator")["id"]
            f=c.add("child","fixture",[e],600,"operator")["id"]
            rows=[dict(id="c"+str(i),baseline=False,candidate=True,baseline_cost=2,candidate_cost=1,critical=False) for i in range(10)]
            s=comp.study("base","candidate","cohort",rows,"operator")["id"]
            a=comp.asset("first",s,[f],[],"operator");b=comp.asset("second",s,[f],[a],"operator")
            r=impact(k,e,"operator")
            self.assertEqual(r["counts"],{"evidence":1,"treasury":0,"compound":2})
            self.assertFalse(r["mutated"]);self.assertEqual(r,impact(k,e,"operator"))
            with self.assertRaises(Forbidden):impact(k,e,"rakazo")
    def test_exact_beats_greedy(self):
        items=[dict(id=i,cost=c,risk=r,value=v,confidence_bps=10000) for i,c,r,v in [("a",6,1,13),("b",5,1,10),("c",5,1,10)]]
        r=allocate(items,10,2)
        self.assertEqual(r["selected"],["b","c"])
        self.assertEqual(r["expected_value_units"],20)
        self.assertEqual(r,allocate(list(reversed(items)),10,2))
        self.assertEqual(allocate(items,10,1)["selected"],["a"])
        with self.assertRaises(ValueError):allocate(items+items,10,2)
