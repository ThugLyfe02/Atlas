import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden,canonical,digest
from atlas.research_outbox import ResearchOutbox
from atlas.research_runner import ResearchRunner
from atlas.research_recovery import ResearchRecovery
from atlas.research_admission import ResearchAdmission
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.campaign import Campaign

class ResearchRunnerTests(unittest.TestCase):
    def test_poison_does_not_block_valid_delivery(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");o=ResearchOutbox(k);r=ResearchRunner(k)
            body={"report":{"superiority_signal":True}};ref=digest(body)
            with k.tx() as db:
                db.execute("CREATE TABLE gepa_campaign(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
                db.execute("INSERT INTO gepa_campaign VALUES (?,?)",(ref,canonical(body)))
                o.emit(db,"unsupported","fixture")
                o.emit(db,"gepa.completed",ref)
            self.assertEqual([x["status"] for x in r.tick(10,"operator")["results"]],["quarantined","triaged"])
            self.assertEqual(o.status("operator"),{"done":1,"quarantined":1})
            self.assertEqual(r.tick(10,"operator")["processed"],0)
            self.assertEqual(len(r.quarantine("operator")),1)
    def test_interrupted_reservation_retirement(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");a=ResearchAdmission(k);a.configure(500,1,"operator")
            with k.tx() as db:
                Campaign(k).install(db);a.reserve(db,"reservation",300)
                db.execute("INSERT INTO experiment_holdout VALUES (?,?)",("suite",canonical({"scope":"GEPA reserved holdout","reservation":"reservation"})))
            g=Governance(k);s=g.issue("security","security",600,"operator");e=g.issue("evaluator","evaluator",600,"operator")
            ev=Cortex(k).add("worker termination attestation","fixture",[],600,"operator")["id"]
            r=ResearchRecovery(k)
            with self.assertRaises(Forbidden):r.retire(e,"suite","reservation",[ev])
            with self.assertRaises(Conflict):r.retire(s,"suite","wrong",[ev])
            result=r.retire(s,"suite","reservation",[ev])
            self.assertTrue(r.retire(s,"suite","reservation",[ev])["replayed"])
            self.assertEqual(a.status("operator")["charged"],300)
            self.assertEqual(a.status("operator")["active"],0)
            self.assertEqual(ResearchRunner(k).tick(10,"operator")["results"][0]["status"],"triaged")
