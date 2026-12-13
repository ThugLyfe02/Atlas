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

    def test_mandatory_quorum_and_retirement(self):
        import subprocess
        from pathlib import Path
        from atlas.sealed_evaluation import SealedEvaluation,commitment,evaluate_private
        g=Governance(self.k);security=g.issue("security","security",600,"operator");e2=g.issue("e2","evaluator",600,"operator")
        s=SealedEvaluation(self.k)
        c=Campaign(self.k).run(self.suite(300),["identity"],50,"operator")
        n=self.t.nominate(self.p,c["id"]);r=self.t.reproduce(self.e,n,self.suite(400))
        ev=Cortex(self.k).add("quorum fixture","fixture",[],600,"operator")["id"]
        s.configure(security,2)
        with self.assertRaises(Conflict):s.configure(security,1)
        with self.assertRaises(Conflict):self.t.release(self.r,r["id"],[ev])
        receipts=[];cohorts=[]
        with tempfile.TemporaryDirectory() as d:
            for j,e in enumerate((self.e,e2)):
                key=Path(d)/("private"+str(j)+".pem")
                subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(key)],check=True,capture_output=True)
                public=subprocess.check_output(["openssl","pkey","-in",str(key),"-pubout"],text=True)
                kid=s.register(security,public)
                private=[dict(id="p"+str(i),input="  SECRET "+str(j*100+i)+"  ",expected="secret "+str(j*100+i),critical=i==19) for i in range(20)]
                salt="a"*64;cohort=commitment(private,salt);cohorts.append(cohort)
                challenge=s.challenge(security,n,kid,cohort,300)
                receipts.append(s.admit(e,**evaluate_private(challenge,private,salt,key))["id"])
            with self.assertRaises(Conflict):self.t.release(self.r,r["id"],[ev],sealed_receipts=receipts[:1])
            asset=self.t.release(self.r,r["id"],[ev],sealed_receipts=receipts)
            self.assertEqual(self.t.recall(asset,"operator")["sealed_receipts"],sorted(receipts))
            s.retire_cohort(security,cohorts[0],"exposed fixture")
            with self.assertRaises(Conflict):self.t.recall(asset,"operator")

    def test_rotation_preserves_asset_identity(self):
        import subprocess
        from pathlib import Path
        from atlas.sealed_evaluation import SealedEvaluation,commitment,evaluate_private
        from atlas.qualification_renewal import QualificationRenewal
        g=Governance(self.k);security=g.issue("security","security",600,"operator")
        s=SealedEvaluation(self.k);q=QualificationRenewal(self.k)
        c=Campaign(self.k).run(self.suite(300),["identity"],50,"operator")
        n=self.t.nominate(self.p,c["id"]);r=self.t.reproduce(self.e,n,self.suite(400))
        receipts=[];keys=[]
        with tempfile.TemporaryDirectory() as d:
            for j in range(2):
                key=Path(d)/("key"+str(j))
                subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(key)],check=True,capture_output=True)
                kid=s.register(security,subprocess.check_output(["openssl","pkey","-in",str(key),"-pubout"],text=True));keys.append(kid)
                private=[dict(id="p"+str(i),input="  SECRET "+str(j*100+i)+"  ",expected="secret "+str(j*100+i),critical=i==19) for i in range(20)]
                salt="b"*64
                ch=s.challenge(security,n,kid,commitment(private,salt),300)
                receipts.append(s.admit(self.e,**evaluate_private(ch,private,salt,key))["id"])
            ev=Cortex(self.k).add("rotation fixture","fixture",[],600,"operator")["id"]
            asset=self.t.release(self.r,r["id"],[ev],sealed_receipt=receipts[0])
            s.revoke(security,keys[0])
            with self.assertRaises(Conflict):self.t.recall(asset,"operator")
            plan=q.propose(security,asset,[receipts[1]],0)
            with self.assertRaises(Forbidden):q.approve(security,plan["id"])
            q.approve(self.r,plan["id"])
            self.assertEqual(self.t.recall(asset,"operator")["id"],asset)
            with self.assertRaises(Conflict):q.approve(self.r,plan["id"])
            self.t.revoke(asset,"operator")
            with self.assertRaises(Conflict):q.propose(security,asset,[receipts[0]],1)
