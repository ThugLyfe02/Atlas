import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.resources import Resources
from atlas.governance import Governance
from atlas.cost_reconciliation import CostReconciliation
class CostTests(unittest.TestCase):
    def test_reconciliation_and_overrun(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");g=Governance(k);r=Resources(k);c=CostReconciliation(k)
            e=g.issue("e","evaluator",600,"operator");s=g.issue("s","release",600,"operator")
            m=k.submit({"goal":"fixture","tasks":[{"id":"a","title":"a","instruction":"fixture","kind":"research","effect":"read"}]},"fixture","operator")["id"]
            r.configure(m,1000,"operator")
            a=r.reserve(m,"a",100,"operator")["id"];b=r.reserve(m,"b",100,"operator")["id"]
            c.bind(a,"provider","USD","operator");c.bind(b,"provider","USD","operator")
            with self.assertRaises(Conflict):r.settle(a,20,"operator")
            g.dispatch(e,"cost_observe",dict(reservation=a,line_ref="line-1",amount=80,evidence_hash="a"*64))
            with self.assertRaises(Forbidden):c.settle(e,a)
            with self.assertRaises(Conflict):c.observe(e,b,"line-1",80,"a"*64)
            self.assertTrue(g.dispatch(s,"cost_settle",{"reservation":a})["settled"])
            c.observe(e,b,"line-2",120,"b"*64)
            self.assertTrue(c.settle(s,b)["hold_retained"])
            self.assertEqual(r.status(m,"operator")["held"],100)
            self.assertEqual(r.status(m,"operator")["spent"],80)
