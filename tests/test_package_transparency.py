import copy
import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.package_transparency import PackageTransparency,verify_inclusion

class TransparencyTests(unittest.TestCase):
    def test_odd_tree_and_pinned_historical_proof(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");t=PackageTransparency(k)
            with k.tx() as db:
                for i in range(5):
                    k.event(db,"operator","package.published",{"id":str(i)})
                    k.event(db,"operator","unrelated",{"i":i})
            c=t.checkpoint("operator")
            self.assertEqual(c["size"],5)
            for seq in (1,3,5,7,9):
                p=t.prove(c,seq,"operator")
                self.assertTrue(verify_inclusion(c,p,c["id"]))
                bad=copy.deepcopy(p);bad["record"]["seq"]+=1
                self.assertFalse(verify_inclusion(c,bad,c["id"]))
                self.assertFalse(verify_inclusion(c,p,"0"*64))
            with k.tx() as db:k.event(db,"operator","package.revoked",{"id":"0"})
            self.assertTrue(verify_inclusion(c,t.prove(c,1,"operator"),c["id"]))
            self.assertNotEqual(c["id"],t.checkpoint("operator")["id"])
            with self.assertRaises(Forbidden):t.checkpoint("worker")
            with k.tx() as db:db.execute("UPDATE event SET payload='{}' WHERE seq=1")
            with self.assertRaises(Conflict):t.checkpoint("operator")
