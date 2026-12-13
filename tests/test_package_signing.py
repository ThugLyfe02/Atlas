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
from atlas.intelligence_packages import IntelligencePackages
from atlas.package_signing import PackageSigning,statement
from atlas.sealed_evaluation import openssl,sign
from pathlib import Path
class SigningTests(unittest.TestCase):
    def test_signed_dependency_admission(self):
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
            pk=IntelligencePackages(k);sec=g.issue("sec","security",600,"operator")
            rights=Cortex(k).add("local reuse approved","fixture",[],600,"operator")["id"]
            a=component(0);b=component(300)
            req=lambda name,lo,hi:{"name":name,"minimum":lo,"maximum":hi}
            def publish(name,v,comp,deps):
                return pk.publish(r,name,v,comp["asset"],comp["receipt"],10000,deps,[rights])
            x=publish("normalizer","1.0.0",a,[])
            y=publish("pipeline","1.0.0",b,[req("normalizer","1.0.0","2.0.0")])
            s=PackageSigning(k);s.enable(sec)
            roots=[req("pipeline","1.0.0","2.0.0")]
            self.assertFalse(pk.resolve(roots,"operator")["resolved"])
            keyfile=Path(d)/"private.pem"
            openssl(["genpkey","-algorithm","ED25519","-out",str(keyfile)])
            public=openssl(["pkey","-in",str(keyfile),"-pubout"]).decode()
            key=s.register(sec,"r",public)
            signature=sign(keyfile,statement(x["id"],"r",key))
            with self.assertRaises(Conflict):s.attest(r,y["id"],key,signature)
            s.attest(r,x["id"],key,signature)
            self.assertFalse(pk.resolve(roots,"operator")["resolved"])
            s.attest(r,y["id"],key,sign(keyfile,statement(y["id"],"r",key)))
            lock=pk.resolve(roots,"operator");self.assertTrue(lock["resolved"])
            plan=pk.compile(lock["id"],"operator");c=CapabilityCompiler(k)
            q=c.qualify(e,plan["id"],suite(600),10000)
            self.assertEqual(c.execute(q["id"],[" ITEM 1 "],"operator")["outputs"],["item 1"])
            s.revoke(sec,key)
            self.assertFalse(pk.inspect(lock["id"],"operator")["currently_usable"])
            with self.assertRaises(Conflict):c.execute(q["id"],[" ITEM 1 "],"operator")
