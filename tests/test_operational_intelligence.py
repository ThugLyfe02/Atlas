import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.operational_intelligence import OperationalIntelligence,simulate_queue
from atlas.interface import dispatch

class OperationsTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup);self.k=Kernel(d.name+"/db")
    def test_snapshots_and_ancestry(self):
        o=OperationalIntelligence(self.k);a=o.snapshot("operator")
        self.assertEqual(a,o.snapshot("operator"))
        self.k.submit({"goal":"fixture","tasks":[{"id":"a","title":"fixture","instruction":"fixture","kind":"research","effect":"read"}]},"fixture","operator")
        b=dispatch(self.k,"operator","operational_snapshot",{})
        self.assertEqual(o.compare(a["id"],b["id"],"operator")["event_delta"]["mission.created"],1)
        with self.assertRaises(Conflict):o.compare(b["id"],a["id"],"operator")
        with self.assertRaises(Forbidden):o.snapshot("rakazo")
    def test_simulation(self):
        w=[{"id":"a","arrival":0,"duration":10},{"id":"b","arrival":0,"duration":10}]
        s=[{"id":"one","workers":1,"cost_per_tick":2},{"id":"two","workers":2,"cost_per_tick":2}]
        r=simulate_queue(w,s)
        self.assertEqual(r["scenarios"][0]["total_wait"],10)
        self.assertEqual(r["scenarios"][1]["total_wait"],0)
        self.assertEqual(r["scenarios"][1]["makespan"],10)
        self.assertFalse(r["deployment_authorized"])
        with self.assertRaises(ValueError):simulate_queue(w+w,s)
