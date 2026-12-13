import tempfile
import unittest
from atlas.core import Kernel,Conflict,Forbidden,canonical,digest
from atlas.governance import Governance
from atlas.predictor_qualification import PredictorQualification,metrics
from atlas.methodology_allocation import MethodologyAllocation
from atlas.research_predictor import ResearchPredictor

class PredictorQualificationTests(unittest.TestCase):
    def test_gate_is_not_survivor_only(self):
        blocks=[[dict(baseline_bps=5000,candidate_bps=8000 if i%2 else 2000,outcome=bool(i%2),started=True) for i in range(2)] for _ in range(20)]
        self.assertTrue(metrics(blocks)["eligible"])
        self.assertFalse(metrics(blocks[:19])["eligible"])
        missed=[[dict(r,started=False) for r in b] for b in blocks]
        self.assertFalse(metrics(missed)["eligible"])
        self.assertFalse(metrics([[dict(baseline_bps=5000,candidate_bps=2000,outcome=False,started=True)]*2 for _ in range(20)])["eligible"])
    def test_window_includes_every_prediction_and_requires_audit(self):
        with tempfile.TemporaryDirectory() as d:
            now=[1000.0];k=Kernel(d+"/db",clock=lambda:now[0])
            g=Governance(k);p=g.issue("p","proposer",1000,"operator");s=g.issue("s","security",1000,"operator");e=g.issue("e","evaluator",1000,"operator");r=g.issue("r","release",1000,"operator")
            q=PredictorQualification(k);pred=ResearchPredictor(k)
            def allocation(suite):
                # Minimal local planning fixture; no real research or provider calls.
                body={"selected":[suite],"options":[{"suite":suite,"binding":{"release":"fixture"} }],"exploration":{"selected":[]}}
                key=digest(body)
                with k.tx() as db:
                    MethodologyAllocation(k).install(db)
                    db.execute("INSERT INTO methodology_allocation VALUES (?,?)",(key,canonical(body)))
                return key
            window=q.freeze(p,60,60,300)["id"]
            with self.assertRaises(Conflict):q.freeze(p,60,60,300)
            first=pred.freeze(allocation("first"),60,"operator")
            second=pred.freeze(allocation("second"),60,"operator")
            with self.assertRaises(Conflict):q.qualify(s,window)
            now[0]=1121.0
            pred.score(first["id"],"operator");pred.audit(e,first["id"])
            with self.assertRaises(Conflict):q.qualify(s,window)
            pred.score(second["id"],"operator")
            with self.assertRaises(Conflict):q.qualify(s,window)
            pred.audit(e,second["id"])
            result=q.qualify(s,window)
            self.assertEqual(result["metrics"]["forecasts"],2)
            self.assertEqual(result["metrics"]["started"],0)
            self.assertFalse(result["metrics"]["eligible"])
            with self.assertRaises(Conflict):q.release(r,result["id"],["fixture"])
            with self.assertRaises(Forbidden):q.freeze(s,60,60,300)
