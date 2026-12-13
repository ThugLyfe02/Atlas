import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.circuit_breaker import CircuitBreaker
from atlas.governance import Governance
from atlas.cortex import Cortex
class CircuitTests(unittest.TestCase):
    def test_isolation_and_fencing(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db",lambda:1000.);c=CircuitBreaker(k)
            def submit(key,effect):
                return k.submit({"goal":"fixture","tasks":[{"id":"a","title":"a","instruction":"fixture","kind":"research","effect":effect,"target":"fixture"}]},key,"operator")["id"]
            m=submit("effect","change")
            with k.tx() as db:h=k.task(db,m,"a")["hash"]
            k.decide(m,"a",h,True,"operator");job=k.claim("rakazo","rakazo")
            c.trip(m,0,"fixture","operator")
            with self.assertRaises(Conflict):k.renew(m,"a",job["lease"],"rakazo")
            other=submit("unaffected","read")
            self.assertEqual(k.claim("rakazo","rakazo")["mission"],other)
            s=Governance(k).issue("security","security",600,"operator")
            ev=Cortex(k).add("fixture","fixture",[],600,"operator")["id"]
            with self.assertRaises(Conflict):c.reset(s,m,1,[ev])
            k.reconcile_uncertain(m,"a",h,False,"fixture","operator observation","operator")
            self.assertFalse(c.reset(s,m,1,[ev])["open"])
            with self.assertRaises(Conflict):c.trip(m,0,"stale","operator")
            self.assertTrue(k.audit()["valid"])
