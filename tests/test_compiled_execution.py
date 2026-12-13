import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.competence_benchmark import CompetenceBenchmark

from atlas.capability_compiler import CapabilityCompiler
from atlas.compiled_execution import CompiledExecution
from atlas.identity import Identities
from atlas.core import digest,canonical
import json
class CompiledExecutionTests(unittest.TestCase):
    def test_scoped_pipeline_and_revocation(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");f=Factory(k);g=Governance(k);t=Treasury(k)
            p=g.issue("p","proposer",600,"operator");e=g.issue("e","evaluator",600,"operator");r=g.issue("r","release",600,"operator")
            ev=Cortex(k).add("fixture","fixture",[],600,"operator")["id"]
            def suite(offset):
                return f.freeze([dict(id="c"+str(i),input="  ITEM "+str(offset+i)+"  ",expected="item "+str(offset+i),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            def component(offset):
                campaign=Campaign(k).run(suite(offset),["identity"],50,"operator")["id"]
                n=t.nominate(p,campaign);rep=t.reproduce(e,n,suite(offset+100));a=t.release(r,rep["id"],[ev])
                b=CompetenceBenchmark(k).run(e,a,suite(offset+200))
                return {"asset":a,"receipt":b["id"],"min_correct_bps":10000}
            c=CapabilityCompiler(k);plan=c.compile([component(0),component(300)],"operator")
            q=c.qualify(e,plan["id"],suite(600),10000)
            self.assertTrue(q["eligible"])
            self.assertEqual(c.execute(q["id"],[" ITEM 1 "],"operator")["outputs"],["item 1"])
            with self.assertRaises(Conflict):c.qualify(e,plan["id"],suite(600),10000)
            def mission(key):
                return k.submit({"goal":"fixture","tasks":[{"id":"a","title":"a","instruction":"fixture","kind":"research","effect":"read","verify":True}]},key,"operator")["id"]
            m=mission("compiled");x=CompiledExecution(k);x.bind(m,"a",q["id"],[" ITEM 1 "],"operator")
            self.assertIsNone(k.claim("rakazo","rakazo"))
            ids=Identities(k);token=ids.issue("worker","rakazo",m,600,"operator")
            job=ids.dispatch(token,"claim_task",{})
            with self.assertRaises(Conflict):ids.dispatch(token,"complete_task",dict(mission=m,task="a",lease=job["lease"],success=True,summary="fake",evidence=[{"source":"fixture","observation":"fixture"}]))
            result=ids.dispatch(token,"compiled_execute",dict(mission=m,task="a",lease=job["lease"]))
            with k.tx() as db:
                original=json.loads(k.task(db,m,"a")["result"])
                forged={**original,"outputs":["forged"]}
                db.execute("UPDATE task SET result=? WHERE mission=? AND id=?",(canonical(forged),m,"a"))
            with self.assertRaises(Conflict):k.verify_result(m,"a",digest(forged),True,"fixture","checked","operator")
            with k.tx() as db:db.execute("UPDATE task SET result=? WHERE mission=? AND id=?",(canonical(original),m,"a"))
            self.assertEqual(k.verify_result(m,"a",result["result_hash"],True,"fixture","checked","operator")["status"],"done")
            other=mission("revoked");x.bind(other,"a",q["id"],[" ITEM 2 "],"operator")
            other_token=ids.issue("other","rakazo",other,600,"operator")
            Cortex(k).revoke(ev,"fixture","operator")
            self.assertIsNone(ids.dispatch(other_token,"claim_task",{}))
            with self.assertRaises(Conflict):c.execute(q["id"],[" ITEM 1 "],"operator")
