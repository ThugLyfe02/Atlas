import tempfile
import unittest
from pathlib import Path
from atlas.core import Kernel,Conflict,digest
from atlas.governance import Governance
from atlas.sealed_evaluation import openssl,sign
from atlas.package_transparency import PackageTransparency
from atlas.transparency_consistency import prove
from atlas.transparency_witness import TransparencyWitness,statement
from atlas.witness_quorum import WitnessQuorum

class WitnessEquivocationTests(unittest.TestCase):
    def test_signed_conflict_freezes_admission(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);k=Kernel(root/"db");t=PackageTransparency(k);q=WitnessQuorum(k)
            token=Governance(k).issue("security","security",600,"operator")
            witnesses=[];publics=[]
            for n in range(3):
                private=root/("key"+str(n));openssl(["genpkey","-algorithm","ED25519","-out",str(private)])
                pub=openssl(["pkey","-in",str(private),"-pubout"]).decode();publics.append(pub)
                witnesses.append(TransparencyWitness(root/("w"+str(n)),"atlas",pub,private))
            with k.tx() as db:k.event(db,"operator","package.published",{"id":"a"})
            old=t.checkpoint("operator")
            with self.assertRaises(ValueError):q.configure(token,"atlas",publics,2,old["id"])
            q.configure(token,"atlas",publics,3,old["id"])
            first=[w.endorse(old,old["id"],initial_checkpoint=old["id"]) for w in witnesses]
            with self.assertRaises(Conflict):q.accept(old,first[:2],"operator")
            with self.assertRaises(Conflict):q.accept(old,[first[0]]*3,"operator")
            q.accept(old,first,"operator")
            with k.tx() as db:
                q.guard_publication(db,"a")
                k.event(db,"operator","package.published",{"id":"b"})
            with k.tx() as db:
                with self.assertRaises(Conflict):q.guard_publication(db,"b")
            new=t.checkpoint("operator");p=prove(k,old,new,"operator")
            next_receipts=[w.endorse(new,new["id"],proof=p) for w in witnesses]
            q.accept(new,next_receipts,"operator",proof=p)
            with k.tx() as db:q.guard_publication(db,"b")
            with self.assertRaises(Conflict):q.accept(old,first,"operator")
            changed={key:value for key,value in new.items() if key!="id"}
            changed["root"]="a"*64 if changed["root"]!="a"*64 else "b"*64
            fork={"id":digest(changed),**changed}
            body=statement("atlas",fork,old["id"],witnesses[0].key)
            signed={"statement":body,"signature":sign(root/"key0",body)}
            left={"checkpoint":new,"receipt":next_receipts[0]}
            right={"checkpoint":fork,"receipt":signed}
            with self.assertRaises(Conflict):q.report_equivocation(token,left,left)
            invalid={"checkpoint":fork,"receipt":next_receipts[0]}
            with self.assertRaises(Conflict):q.report_equivocation(token,left,invalid)
            result=q.report_equivocation(token,left,right)
            self.assertTrue(result["admission_frozen"])
            self.assertEqual(q.report_equivocation(token,right,left)["id"],result["id"])
            with k.tx() as db:
                with self.assertRaises(Conflict):q.guard_publication(db,"a")
            with self.assertRaises(Conflict):q.accept(new,next_receipts,"operator")
