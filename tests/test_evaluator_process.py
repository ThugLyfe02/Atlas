import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.campaign import Campaign
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.treasury import Treasury
from atlas.frontier import Frontier
from atlas.antibody import Antibody

class EvaluatorProcessTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.k=Kernel(d.name+"/db");self.t=Treasury(self.k);self.f=Frontier(self.k)
        g=Governance(self.k)
        self.p=g.issue("proposer","proposer",600,"operator")
        self.e=g.issue("evaluator","evaluator",600,"operator")
        self.r=g.issue("release","release",600,"operator")
        c=Campaign(self.k).run(self.suite(0),["identity"],50,"operator")["id"]
        n=self.t.nominate(self.p,c)
        r=self.t.reproduce(self.e,n,self.suite(100))
        ev=Cortex(self.k).add("fixture","fixture",[],600,"operator")["id"]
        self.a=self.t.release(self.r,r["id"],[ev])
    def suite(self,offset,bad=False):
        return Factory(self.k).freeze([dict(id="c"+str(i),input="  ITEM "+str(i+offset)+"  ",expected=("wrong" if bad and i==19 else "item "+str(i+offset)),critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
    def test_subprocess_reproduction(self):
        from atlas.evaluator_process import run
        receipt=run([["identity"],["strip","lower"]],[{"id":"a","input":"  A  ","expected":"a","critical":True}])
        self.assertEqual(receipt["results"][0]["correct"],[False,True])
        c=Campaign(self.k).run(self.suite(300),["identity"],50,"operator")
        n=self.t.nominate(self.p,c["id"])
        r=Governance(self.k).dispatch(self.e,"treasury_reproduce",{"nomination":n,"suite":self.suite(400),"isolated":True})
        self.assertTrue(r["report"]["superiority_signal"])
        self.assertIn("process_reproduction",r)
    def test_process_disagreement_fails_closed(self):
        from unittest.mock import patch
        c=Campaign(self.k).run(self.suite(300),["identity"],50,"operator")
        n=self.t.nominate(self.p,c["id"])
        suite=self.suite(400)
        from atlas.evaluator_process import run
        def wrong(programs,cases):
            result=run(programs,cases)
            result["results"][0]["correct"][1]=False
            return result
        with patch("atlas.evaluator_process.run",side_effect=wrong):
            with self.assertRaises(Conflict):self.t.reproduce(self.e,n,suite,isolated=True)
        with self.assertRaises(Conflict):self.t.reproduce(self.e,n,suite,isolated=True)
        self.assertTrue(self.t.reproduce(self.e,n,self.suite(500),isolated=True)["report"]["superiority_signal"])

    def test_subprocess_does_not_hold_writer_lock(self):
        from unittest.mock import patch
        from atlas.evaluator_process import run
        c=Campaign(self.k).run(self.suite(300),["identity"],50,"operator")
        n=self.t.nominate(self.p,c["id"]);suite=self.suite(400)
        def check(programs,cases):
            with self.k.tx() as db:
                db.execute("CREATE TABLE fixture_concurrent_write(id INTEGER)")
            with self.assertRaises(Conflict):self.t.reproduce(self.e,n,self.suite(500))
            return run(programs,cases)
        with patch("atlas.evaluator_process.run",side_effect=check):
            self.assertTrue(self.t.reproduce(self.e,n,suite,isolated=True)["report"]["superiority_signal"])

    def test_interrupted_evaluation_retirement(self):
        from unittest.mock import patch
        from atlas.research_recovery import ResearchRecovery
        from atlas.research_runner import ResearchRunner
        from atlas.evaluator_process import run
        import json
        c=Campaign(self.k).run(self.suite(300),["identity"],50,"operator")
        n=self.t.nominate(self.p,c["id"]);suite=self.suite(400)
        security=Governance(self.k).issue("security","security",600,"operator")
        ev=Cortex(self.k).add("termination attestation","fixture",[],600,"operator")["id"]
        # Simulate a supervisor fencing a stopped evaluation before its stale result arrives.
        def stale_result(programs,cases):
            with self.k.tx() as db:
                reserved=json.loads(db.execute("SELECT report FROM experiment_holdout WHERE suite=?",(suite,)).fetchone()[0])
            rec=ResearchRecovery(self.k)
            with self.assertRaises(Forbidden):rec.retire(self.e,suite,reserved["reservation"],[ev])
            rec.retire(security,suite,reserved["reservation"],[ev])
            return run(programs,cases)
        with patch("atlas.evaluator_process.run",side_effect=stale_result):
            with self.assertRaises(Conflict):self.t.reproduce(self.e,n,suite,isolated=True)
        with self.assertRaises(Conflict):self.t.reproduce(self.e,n,suite,isolated=True)
        self.assertTrue(self.t.reproduce(self.e,n,self.suite(500),isolated=True)["report"]["superiority_signal"])
        self.assertEqual(ResearchRunner(self.k).tick(10,"operator")["results"][0]["status"],"triaged")
