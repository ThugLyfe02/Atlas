import tempfile
import unittest
from atlas.core import Kernel,Conflict
from atlas.incident_research import IncidentResearch
from atlas.research_runner import ResearchRunner
class IncidentTests(unittest.TestCase):
    def test_dedup_restart_and_triage(self):
        with tempfile.TemporaryDirectory() as d:
            now=[1000.];k=Kernel(d+"/db",lambda:now[0])
            for n in range(2):
                k.submit({"goal":"fixture","tasks":[{"id":"a","title":"a","instruction":"fixture","kind":"research","effect":"read"}]},str(n),"operator")
            jobs=[k.claim("rakazo","rakazo",10) for _ in range(2)]
            self.assertTrue(all(jobs));now[0]+=11;k.missions()
            x=IncidentResearch(k);r=x.tick(100,"operator")
            self.assertEqual(r["new_classes"],1);self.assertEqual(r["occurrences"],2)
            x=IncidentResearch(Kernel(k.path,lambda:now[0]))
            self.assertEqual(x.tick(100,"operator")["occurrences"],0)
            self.assertEqual(x.inventory("operator")[0]["occurrences"],2)
            self.assertEqual(ResearchRunner(k).tick(10,"operator")["results"][0]["status"],"triaged")
            with k.tx() as db:db.execute("UPDATE incident_research_cursor SET head='bad'")
            with self.assertRaises(Conflict):x.tick(100,"operator")
