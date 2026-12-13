import copy
import tempfile
import unittest
from atlas.core import Kernel,digest
from atlas.package_transparency import PackageTransparency,checkpoint_body
from atlas.transparency_consistency import make_proof,prove,verify_consistency

class ConsistencyTests(unittest.TestCase):
    def test_all_small_tree_sizes(self):
        records=[{"i":i} for i in range(33)]
        def cp(n):
            b=checkpoint_body(records[:n],n,"0"*64)
            return {"id":digest(b),**b}
        for n in range(34):
            for m in range(n+1):
                old,new=cp(m),cp(n);p=make_proof(records[:n],old,new)
                self.assertTrue(verify_consistency(old,new,p,old["id"],new["id"]),(m,n))
                if p["prefix"] or p["suffix"]:
                    bad=copy.deepcopy(p);field="prefix" if bad["prefix"] else "suffix";bad[field][0]="f"*64
                    self.assertFalse(verify_consistency(old,new,bad,old["id"],new["id"]))
    def test_journal_extension(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");t=PackageTransparency(k)
            with k.tx() as db:k.event(db,"operator","package.published",{"id":"a"})
            old=t.checkpoint("operator")
            with k.tx() as db:
                k.event(db,"operator","unrelated",{})
                k.event(db,"operator","package.revoked",{"id":"a"})
            new=t.checkpoint("operator");p=prove(k,old,new,"operator")
            self.assertTrue(verify_consistency(old,new,p,old["id"],new["id"]))
            self.assertFalse(verify_consistency(old,new,p,"0"*64,new["id"]))
