import importlib.util
import tempfile
import unittest
from atlas.core import Kernel,Conflict
from atlas.factory import Factory
from atlas.gepa_runtime import GEPAResearch

@unittest.skipUnless(importlib.util.find_spec("gepa"),"optional GEPA not installed")
class GEPATests(unittest.TestCase):
    def test_actual_optimizer(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db")
            cases=[dict(id="c"+str(i),input="  ITEM "+str(i)+"  ",expected="item "+str(i),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)]
            s=Factory(k).freeze(cases,"operator")
            r=GEPAResearch(k).run(s,300,"operator")
            self.assertTrue(r["report"]["superiority_signal"])
            self.assertLessEqual(r["metric_calls"],300)
            with self.assertRaises(Conflict):GEPAResearch(k).run(s,300,"operator")

    def test_optimizer_to_treasury(self):
        from atlas.governance import Governance
        from atlas.treasury import Treasury
        from atlas.cortex import Cortex
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");f=Factory(k);g=Governance(k);t=Treasury(k)
            def suite(offset):
                return f.freeze([dict(id="c"+str(i),input="  ITEM "+str(i+offset)+"  ",expected="item "+str(i+offset),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            result=GEPAResearch(k).run(suite(0),300,"operator")
            p=g.issue("gepa-proposer","proposer",600,"operator")
            e=g.issue("gepa-evaluator","evaluator",600,"operator")
            r=g.issue("gepa-release","release",600,"operator")
            n=t.nominate(p,result["id"])
            reproduction=t.reproduce(e,n,suite(100))
            self.assertTrue(reproduction["report"]["superiority_signal"])
            evidence=Cortex(k).add("fixture","fixture",[],600,"operator")["id"]
            asset=t.release(r,reproduction["id"],[evidence])
            self.assertEqual(t.recall(asset,"operator")["program"],result["candidate"])

    def test_model_proposal_path(self):
        from atlas.gepa_runtime import optimize_local
        from atlas.model_proposer import ModelProposer
        calls=[]
        def transport(url,body,**kw):
            calls.append(body)
            return {"choices":[{"message":{"content":"[\"strip\",\"lower\"]"}}]}
        p=ModelProposer("http://127.0.0.1:1234/v1","fixture",2,transport)
        cases=[dict(id="c"+str(i),input="  ITEM "+str(i)+"  ",expected="item "+str(i),critical=False,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)]
        candidate,count=optimize_local(cases,280,p)
        self.assertEqual(candidate,["strip","lower"])
        self.assertGreater(len(calls),0)
        self.assertLessEqual(len(calls),2)
        self.assertLessEqual(count,280)
        self.assertNotIn("ITEM 19",str(calls))

    def test_reservation_releases_write_lock_and_retires_failure(self):
        from unittest.mock import patch
        from atlas.campaign import Campaign
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");f=Factory(k)
            cases=[dict(id="c"+str(i),input="  ITEM "+str(i)+"  ",expected="item "+str(i),critical=False,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)]
            s=f.freeze(cases,"operator")
            def optimizer(rows,budget,proposer):
                self.assertTrue(all(c["split"]!="holdout" for c in rows))
                with k.tx() as db:
                    db.execute("CREATE TABLE unrelated_write(id INTEGER)")
                with self.assertRaises(Conflict):Campaign(k).run(s,["identity"],20,"operator")
                raise RuntimeError("simulated optimizer crash")
            with patch("atlas.gepa_runtime.optimize_local",side_effect=optimizer):
                with self.assertRaises(RuntimeError):GEPAResearch(k).run(s,300,"operator")
            with self.assertRaises(Conflict):GEPAResearch(k).run(s,300,"operator")
            with k.tx() as db:
                self.assertIn("failed",db.execute("SELECT report FROM experiment_holdout WHERE suite=?",(s,)).fetchone()[0])

    def test_parent_constrained_search_rejects_regression(self):
        from unittest.mock import patch
        from atlas.governance import Governance
        from atlas.treasury import Treasury
        from atlas.cortex import Cortex
        from atlas.campaign import Campaign
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");f=Factory(k);g=Governance(k);t=Treasury(k)
            def suite(offset):
                return f.freeze([dict(id="c"+str(i),input="  ITEM "+str(i+offset)+"  ",expected="item "+str(i+offset),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            p=g.issue("p","proposer",600,"operator");e=g.issue("e","evaluator",600,"operator");r=g.issue("r","release",600,"operator")
            c=Campaign(k).run(suite(0),["identity"],50,"operator")
            n=t.nominate(p,c["id"]);rr=t.reproduce(e,n,suite(100))
            ev=Cortex(k).add("fixture","fixture",[],600,"operator")["id"]
            a=t.release(r,rr["id"],[ev])
            def optimizer(rows,budget,proposer,baseline,regressions):
                self.assertEqual(baseline,t.recall(a,"operator")["program"])
                self.assertGreater(len(regressions),0)
                return ["identity"],10
            with patch("atlas.gepa_runtime.optimize_local",side_effect=optimizer):
                with self.assertRaises(Conflict):GEPAResearch(k).run(suite(300),300,"operator",parent=a)
            with self.assertRaises(Conflict):GEPAResearch(k).run(suite(300),300,"operator",parent=a)
