import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.competence_benchmark import CompetenceBenchmark
from atlas.qualification_lock import QualificationLock

class QualificationLockTests(unittest.TestCase):
    def test_runtime_lock_invalidation(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");f=Factory(k);g=Governance(k);t=Treasury(k)
            p=g.issue("p","proposer",600,"operator");e=g.issue("e","evaluator",600,"operator");r=g.issue("r","release",600,"operator")
            def suite(offset):
                return f.freeze([dict(id="c"+str(i),input="  ITEM "+str(offset+i)+"  ",expected="item "+str(offset+i),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            campaign=Campaign(k).run(suite(0),["identity"],50,"operator")["id"]
            nomination=t.nominate(p,campaign);rep=t.reproduce(e,nomination,suite(100))
            ev=Cortex(k).add("fixture","fixture",[],600,"operator")["id"]
            a=t.release(r,rep["id"],[ev])
            bench=CompetenceBenchmark(k);s=suite(200)
            with self.assertRaises(Forbidden):bench.run(p,a,s)
            result=bench.run(e,a,s)
            self.assertTrue(result["eligible"]);self.assertEqual(result["correct"]["candidate"],10)
            self.assertTrue(bench.inspect(result["id"],"operator")["currently_eligible"])
            with self.assertRaises(Conflict):bench.run(e,a,s)
            def mission(key):
                return k.submit({"goal":"fixture","tasks":[{"id":"a","title":"a","instruction":"fixture","kind":"research","effect":"read","verify":True}]},key,"operator")["id"]
            m=mission("locked");q=QualificationLock(k);q.bind(m,a,result["id"],10000,"operator")
            self.assertTrue(q.status(m,"operator")["currently_qualified"])
            j=k.claim("rakazo","rakazo");self.assertEqual(j["mission"],m)
            Cortex(k).revoke(ev,"fixture","operator")
            self.assertFalse(q.status(m,"operator")["currently_qualified"])
            with self.assertRaises(Conflict):k.renew(m,"a",j["lease"],"rakazo")
            other=mission("unbound");self.assertEqual(k.claim("rakazo","rakazo")["mission"],other)
            self.assertFalse(bench.inspect(result["id"],"operator")["currently_eligible"])
