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

class SealedEvaluationTests(unittest.TestCase):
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
    def test_signed_private_qualification(self):
        import subprocess
        from pathlib import Path
        from atlas.sealed_evaluation import SealedEvaluation,commitment,evaluate_private
        with tempfile.TemporaryDirectory() as d:
            key=Path(d)/"private.pem"
            subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(key)],check=True,capture_output=True)
            public=subprocess.check_output(["openssl","pkey","-in",str(key),"-pubout"],text=True)
            s=SealedEvaluation(self.k);security=Governance(self.k).issue("security","security",600,"operator")
            kid=s.register(security,public)
            c=Campaign(self.k).run(self.suite(300),["identity"],50,"operator")
            n=self.t.nominate(self.p,c["id"]);r=self.t.reproduce(self.e,n,self.suite(400))
            private=[dict(id="p"+str(i),input="  SECRET "+str(i)+"  ",expected="secret "+str(i),critical=i==19) for i in range(20)]
            salt="a"*64;cohort=commitment(private,salt)
            challenge=s.challenge(security,n,kid,cohort,300)
            signed=evaluate_private(challenge,private,salt,key)
            tampered=dict(signed["body"],reports=[dict(cases=20,wins=19,losses=0,critical_failures=0)])
            with self.assertRaises(Conflict):s.admit(self.e,tampered,signed["signature"])
            result=s.admit(self.e,**signed)
            self.assertTrue(result["eligible"])
            with self.assertRaises(Conflict):s.admit(self.e,**signed)
            ev=Cortex(self.k).add("private evaluation fixture","fixture",[],600,"operator")["id"]
            asset=self.t.release(self.r,r["id"],[ev],sealed_receipt=result["id"])
            self.assertEqual(self.t.recall(asset,"operator")["sealed_receipt"],result["id"])
            with self.k.tx() as db:
                self.assertNotIn("SECRET",db.execute("SELECT body FROM sealed_receipt").fetchone()[0])
            s.revoke(security,kid)
            with self.assertRaises(Conflict):self.t.recall(asset,"operator")
