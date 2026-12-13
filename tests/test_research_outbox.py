import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden
from atlas.research_outbox import ResearchOutbox
class OutboxTests(unittest.TestCase):
    def test_redelivery_fencing_and_idempotency(self):
        with tempfile.TemporaryDirectory() as d:
            now=[100.]
            k=Kernel(d+"/db",clock=lambda:now[0]);o=ResearchOutbox(k)
            with k.tx() as db:
                key=o.emit(db,"gepa.completed","fixture")
                self.assertEqual(key,o.emit(db,"gepa.completed","fixture"))
            a=o.claim(5,"operator")
            self.assertIsNone(o.claim(5,"operator"))
            now[0]+=5
            b=o.claim(5,"operator")
            self.assertEqual(a["id"],b["id"])
            self.assertNotEqual(a["fence"],b["fence"])
            with self.assertRaises(Conflict):o.ack(key,a["fence"],"operator")
            self.assertTrue(o.ack(key,b["fence"],"operator")["acked"])
            self.assertTrue(o.ack(key,b["fence"],"operator")["replayed"])
            self.assertEqual(o.status("operator"),{"done":1})
            with self.assertRaises(Forbidden):o.claim(5,"rakazo")
    def test_rollback(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");o=ResearchOutbox(k)
            with self.assertRaises(RuntimeError):
                with k.tx() as db:
                    o.emit(db,"gepa.completed","fixture")
                    raise RuntimeError("abort")
            self.assertIsNone(o.claim(5,"operator"))
