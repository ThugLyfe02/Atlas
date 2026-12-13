import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from atlas.core import Kernel,Conflict
from atlas.workspace_budget import WorkspaceBudget
class BudgetTests(unittest.TestCase):
    def test_shared_concurrent_admission(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");w=WorkspaceBudget(k)
            for i in range(6):
                k.submit({"goal":"fixture","tasks":[{"id":"a","title":"a","instruction":"fixture","kind":"research","effect":"read"}]},str(i),"operator")
            w.configure(3,2,"operator")
            with ThreadPoolExecutor(max_workers=6) as pool:
                jobs=[j for j in pool.map(lambda _:Kernel(k.path).claim("rakazo","rakazo"),range(6)) if j]
            self.assertEqual(len(jobs),2)
            self.assertEqual(w.status("operator")["used"],2)
            for j in jobs:k.finish(j["mission"],"a",j["lease"],"rakazo",True,[{"source":"fixture","observation":"fixture"}],"fixture")
            self.assertIsNotNone(k.claim("rakazo","rakazo"))
            self.assertIsNone(k.claim("rakazo","rakazo"))
            self.assertEqual(w.status("operator")["used"],3)
            with self.assertRaises(Conflict):w.configure(4,2,"operator")
