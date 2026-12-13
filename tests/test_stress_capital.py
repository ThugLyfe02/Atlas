import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.workspace_budget import WorkspaceBudget
from atlas.stress_capital import StressCapital
class StressCapitalTests(unittest.TestCase):
    def test_reserve_survives_ordinary_exhaustion(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");w=WorkspaceBudget(k);s=StressCapital(k)
            def submit(key,effect="read"):
                return k.submit({"goal":"fixture","tasks":[{"id":"a","title":"a","instruction":"fixture","kind":"research","effect":effect,"target":"fixture"}]},key,"operator")["id"]
            a=submit("a");b=submit("b");c=submit("c");r=submit("recovery");effect=submit("effect","change")
            w.configure(3,4,"operator");s.configure(1,"operator");s.designate(r,"operator")
            with self.assertRaises(Conflict):s.designate(effect,"operator")
            jobs=[k.claim("rakazo","rakazo") for _ in range(3)]
            self.assertEqual({j["mission"] for j in jobs},{a,b,r})
            self.assertIsNone(k.claim("rakazo","rakazo"))
            self.assertEqual(w.status("operator")["used"],3)
            with self.assertRaises(Forbidden):s.designate(c,"rakazo")
