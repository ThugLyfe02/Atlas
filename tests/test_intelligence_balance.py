import tempfile
import unittest
from atlas.core import Kernel,Forbidden
from atlas.cortex import Cortex
from atlas.intelligence_balance import report
class BalanceTests(unittest.TestCase):
    def test_evidence_liability_and_ambiguous_effect(self):
        with tempfile.TemporaryDirectory() as d:
            now=[1000.];k=Kernel(d+"/db",lambda:now[0])
            self.assertEqual(report(k,"operator")["liability_counts"],{})
            c=Cortex(k);ev=c.add("fixture","fixture",[],60,"operator")["id"]
            m=k.submit({"goal":"fixture","tasks":[{"id":"a","title":"a","instruction":"fixture","kind":"operations","effect":"change","target":"fixture"}]},"fixture","operator")["id"]
            with k.tx() as db:h=k.task(db,m,"a")["hash"]
            k.decide(m,"a",h,True,"operator");k.claim("rakazo","rakazo",10)
            now[0]+=61;k.missions()
            r=report(k,"operator")
            self.assertEqual(r["liability_counts"],{"unreconciled_effect":1,"unavailable_evidence":1})
            k.reconcile_uncertain(m,"a",h,False,"fixture","observed","operator")
            self.assertEqual(report(k,"operator")["liability_counts"],{"unavailable_evidence":1})
            with self.assertRaises(Forbidden):report(k,"rakazo")
