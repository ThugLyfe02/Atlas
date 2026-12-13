import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden,digest,canonical
import json
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.competence_benchmark import CompetenceBenchmark
from atlas.qualification_lock import QualificationLock
from atlas.qualified_execution import QualifiedExecution
from atlas.identity import Identities

class QualifiedExecutionTests(unittest.TestCase):
    def test_bound_execution(self):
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
            x=QualifiedExecution(k);x.bind(m,"a",[" ITEM 1 "],"operator")
            ids=Identities(k);token=ids.issue("worker","rakazo",m,600,"operator")
            j=ids.dispatch(token,"claim_task",{})
            with self.assertRaises(Conflict):ids.dispatch(token,"complete_task",dict(mission=m,task="a",lease=j["lease"],success=True,summary="forged",evidence=[{"source":"fixture","observation":"fixture"}]))
            result=ids.dispatch(token,"qualified_execute",dict(mission=m,task="a",lease=j["lease"]))
            self.assertEqual(result["status"],"verification")
            with k.tx() as db:
                original=json.loads(k.task(db,m,"a")["result"])
                tampered={**original,"outputs":["forged"]}
                db.execute("UPDATE task SET result=? WHERE mission=? AND id=?",(canonical(tampered),m,"a"))
            with self.assertRaises(Conflict):k.verify_result(m,"a",digest(tampered),True,"fixture","checked","operator")
            with k.tx() as db:db.execute("UPDATE task SET result=? WHERE mission=? AND id=?",(canonical(original),m,"a"))
            self.assertEqual(k.verify_result(m,"a",result["result_hash"],True,"fixture","checked","operator")["status"],"done")
            self.assertEqual(k.missions()[0]["tasks"][0]["result"]["outputs"],["item 1"])
            self.assertTrue(k.audit()["valid"])
