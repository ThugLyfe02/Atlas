import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.linker import Linker

class LinkerTests(unittest.TestCase):
    def test_composition_and_revocation(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");f=Factory(k);t=Treasury(k);g=Governance(k)
            p=g.issue("p","proposer",600,"operator");e=g.issue("e","evaluator",600,"operator");r=g.issue("r","release",600,"operator")
            def suite(offset,kind):
                cases=[]
                for i in range(20):
                    value="  ITEM "+str(i+offset)+"  "
                    expected=value.strip() if kind=="strip" else value.lower() if kind=="lower" else value.strip().lower()
                    cases.append(dict(id="c"+str(i),input=value,expected=expected,critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout"))
                return f.freeze(cases,"operator")
            def asset(offset,kind):
                c=Campaign(k).run(suite(offset,kind),["identity"],6,"operator")
                n=t.nominate(p,c["id"]);rr=t.reproduce(e,n,suite(offset+100,kind))
                ev=Cortex(k).add("fixture "+kind,"fixture",[],600,"operator")["id"]
                return t.release(r,rr["id"],[ev])
            a=asset(0,"strip");b=asset(300,"lower")
            l=Linker(k);s=suite(600,"both")
            with self.assertRaises(Forbidden):l.evaluate(p,[a,b],s)
            result=l.evaluate(e,[a,b],s)
            self.assertTrue(result["research_eligible"])
            with self.assertRaises(Conflict):l.evaluate(e,[a,b],suite(610,"both"))
            n=t.nominate(p,result["id"])
            with self.assertRaises(Forbidden):t.reproduce(e,n,suite(800,"both"))
            e2=g.issue("e2","evaluator",600,"operator")
            rep=t.reproduce(e2,n,suite(800,"both"))
            self.assertTrue(rep["report"]["superiority_signal"])
            self.assertEqual(len(rep["component_comparisons"]),2)
            ev=Cortex(k).add("linked fixture","fixture",[],600,"operator")["id"]
            child=t.release(r,rep["id"],[ev])
            self.assertEqual(set(t.recall(child,"operator")["lineage"]),{a,b,child})
            t.revoke(a,"operator")
            with self.assertRaises(Conflict):t.recall(child,"operator")
            self.assertFalse(l.inspect(result["id"],"operator")["research_eligible"])
