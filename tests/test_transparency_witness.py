import tempfile
import unittest
from pathlib import Path
from atlas.core import Kernel,Conflict
from atlas.sealed_evaluation import openssl
from atlas.package_transparency import PackageTransparency
from atlas.transparency_consistency import prove
from atlas.transparency_witness import TransparencyWitness,verify_witness

class WitnessTests(unittest.TestCase):
    def test_persistent_witness_rejects_rollback_and_fork(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);private=root/"key.pem"
            openssl(["genpkey","-algorithm","ED25519","-out",str(private)])
            public=openssl(["pkey","-in",str(private),"-pubout"]).decode()
            k=Kernel(root/"journal");t=PackageTransparency(k)
            with k.tx() as db:k.event(db,"operator","package.published",{"id":"a"})
            old=t.checkpoint("operator")
            w=TransparencyWitness(root/"witness","atlas",public,private)
            with self.assertRaises(Conflict):w.endorse(old,old["id"])
            first=w.endorse(old,old["id"],initial_checkpoint=old["id"])
            self.assertTrue(verify_witness(first,old,public,"atlas",None,old["id"]))
            with k.tx() as db:k.event(db,"operator","package.revoked",{"id":"a"})
            new=t.checkpoint("operator")
            proof=prove(k,old,new,"operator")
            second=w.endorse(new,new["id"],proof=proof)
            self.assertTrue(verify_witness(second,new,public,"atlas",old["id"],new["id"]))
            self.assertFalse(verify_witness(second,new,public,"other",old["id"],new["id"]))
            w=TransparencyWitness(root/"witness","atlas",public,private)
            self.assertEqual(w.endorse(new,new["id"]),second)
            with self.assertRaises(Conflict):w.endorse(old,old["id"],proof=proof)
            fork=Kernel(root/"fork")
            with fork.tx() as db:
                for i in range(3):fork.event(db,"operator","package.published",{"id":str(i)})
            other=PackageTransparency(fork).checkpoint("operator")
            with self.assertRaises(Conflict):w.endorse(other,other["id"],proof=proof)
