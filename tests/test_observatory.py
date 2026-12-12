import tempfile
import unittest
from atlas.core import Kernel, Forbidden
from atlas.factory import Factory
from atlas.observatory import Observatory, pareto, source_overlap

class ObservatoryTests(unittest.TestCase):
    def test_pareto(self):
        rows=[dict(id="a",quality=.8,cost=2,latency=2,critical_failures=0),dict(id="b",quality=.9,cost=1,latency=1,critical_failures=0),dict(id="c",quality=1,cost=0,latency=0,critical_failures=1)]
        self.assertEqual(pareto(rows),["b"])
    def test_overlap(self):
        r=source_overlap([dict(agent="a",sources=["x","x"]),dict(agent="b",sources=["x","y"])])
        self.assertEqual(r["unique_sources"],2)
        self.assertEqual(r["shared"],[{"source":"x","agents":["a","b"]}])
        self.assertFalse(r["independence_proven"])
    def test_snapshot_and_lineage(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db"); f=Factory(k); o=Observatory(k)
            def g(name): return f.genome(name,[dict(id=name,title=name,instruction="fixture",kind="research")],2,"operator")
            a,b=g("a"),g("b"); c=f.recombine(a,b,"c","operator")
            self.assertEqual(len(o.lineage(c,"operator")["nodes"]),3)
            self.assertEqual(o.snapshot("operator")["records"]["factory_genome"],3)
            self.assertEqual(o.snapshot("operator")["id"],o.snapshot("operator")["id"])
            with self.assertRaises(Forbidden): o.snapshot("rakazo")
