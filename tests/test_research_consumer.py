import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden,canonical,digest
from atlas.research_outbox import ResearchOutbox
from atlas.research_consumer import ResearchConsumer
from atlas.research_admission import ResearchAdmission
class ResearchPipelineTests(unittest.TestCase):
    def test_atomic_consume(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");o=ResearchOutbox(k);c=ResearchConsumer(k)
            body={"report":{"superiority_signal":True}}
            ref=digest(body)
            with k.tx() as db:
                db.execute("CREATE TABLE gepa_campaign(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
                db.execute("INSERT INTO gepa_campaign VALUES (?,?)",(ref,canonical(body)))
                key=o.emit(db,"gepa.completed",ref)
            lease=o.claim(10,"operator")
            with self.assertRaises(Conflict):c.consume(key,"wrong","operator")
            r=c.consume(key,lease["fence"],"operator")
            self.assertEqual(r["action"],"consider_nomination")
            self.assertTrue(c.consume(key,lease["fence"],"operator")["replayed"])
            self.assertEqual(o.status("operator"),{"done":1})
            self.assertEqual(len(c.inventory("operator")),1)
    def test_admission(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");a=ResearchAdmission(k)
            a.configure(500,1,"operator")
            with k.tx() as db:a.reserve(db,"first",300)
            with k.tx() as db:
                with self.assertRaises(Conflict):a.reserve(db,"second",100)
                a.settle(db,"first",100)
                a.reserve(db,"second",300)
                a.fail(db,"second")
            self.assertEqual(a.status("operator")["charged"],400)
            with k.tx() as db:
                with self.assertRaises(Conflict):a.reserve(db,"third",200)
