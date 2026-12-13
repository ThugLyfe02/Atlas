import tempfile
import unittest
from unittest.mock import patch
from atlas.core import Kernel,Conflict,Forbidden
from atlas.factory import Factory
from atlas.governance import Governance
from atlas.methodology_registry import MethodologyRegistry
from atlas.methodology_trial import MethodologyTrial
from atlas.cortex import Cortex

class MethodologyRegistryTests(unittest.TestCase):
    def test_preregistered_complete_independent_release(self):
        with tempfile.TemporaryDirectory() as d:
            k=Kernel(d+"/db");g=Governance(k);f=Factory(k);m=MethodologyRegistry(k)
            p=g.issue("p","proposer",600,"operator");e=g.issue("e","evaluator",600,"operator");e2=g.issue("e2","evaluator",600,"operator");s=g.issue("s","security",600,"operator");r=g.issue("r","release",600,"operator")
            suites=[]
            for j in range(3):
                suites.append(f.freeze([dict(id="c"+str(i),input="z a "+str(i+j*100),expected=str(i+j*100)+" a z",critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator"))
            plan=m.freeze(p,suites,300)["id"]
            from atlas.campaign import Campaign
            from atlas.gepa_runtime import GEPAResearch
            from atlas.experiments import Experiments
            with self.assertRaises(Conflict):MethodologyTrial(k).run(suites[0],300,"operator")
            with self.assertRaises(Conflict):Campaign(k).run(suites[0],["identity"],50,"operator")
            with self.assertRaises(Conflict):GEPAResearch(k).run(suites[0],300,"operator")
            with self.assertRaises(Conflict):Experiments(k).run(suites[0],["identity"],50,"operator")
            with self.assertRaises(Conflict):m.qualify(s,plan)
            def optimize(rows,budget,adaptive=False):
                return (["sort_words"] if adaptive else ["identity"]),50
            with patch("atlas.gepa_runtime.optimize_local",side_effect=optimize):
                for i,suite in enumerate(suites):m.evaluate(e if i<2 else e2,plan,suite)
            q=m.qualify(s,plan)
            self.assertTrue(q["eligible"])
            ev=Cortex(k).add("fixture","fixture",[],600,"operator")["id"]
            with self.assertRaises(Forbidden):m.release(s,q["id"],[ev])
            release=m.release(r,q["id"],[ev])
            self.assertFalse(release["automatic_selection"])

            from atlas.methodology_selection import MethodologySelection
            selection=MethodologySelection(k)
            chosen=selection.select(r,"research",release["id"],0)
            with self.assertRaises(Conflict):selection.select(r,"research",release["id"],0)
            self.assertTrue(selection.status("research","operator")["currently_qualified"])
            fresh=f.freeze([dict(id="c"+str(i),input="z a "+str(i+900),expected=str(i+900)+" a z",critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            with patch("atlas.gepa_runtime.optimize_local",side_effect=optimize):
                with self.assertRaises(Conflict):GEPAResearch(k).run(fresh,300,"operator",methodology_slot="research")
                out=GEPAResearch(k).run(fresh,310,"operator",methodology_slot="research")
                self.assertEqual(out["methodology_selection"]["selection"],chosen["id"])
            from atlas.methodology_allocation import MethodologyAllocation
            cold=f.freeze([dict(id="c"+str(i),input="z a "+str(i+8000),expected=str(i+8000)+" a z",critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            cold_option=[dict(suite=cold,slot="research",budget=310,risk=1,value=100)]
            # One unresolved campaign, no independently released assets yet.
            allocator=MethodologyAllocation(k)
            self.assertEqual(allocator.plan(cold_option,310,1,"operator")["selected"],[])
            exploratory=allocator.plan(cold_option,310,1,"operator",exploration_budget=310,exploration_risk=1)
            self.assertEqual(exploratory["exploration"]["selected"],[cold])
            self.assertEqual(exploratory["reserved_upper_bound"],310)
            from atlas.treasury import Treasury
            from atlas.cognitive_cache import CognitiveCache
            from atlas.methodology_yield import report
            treasury=Treasury(k)
            nomination=treasury.nominate(p,out["id"])
            reproduction_suite=f.freeze([dict(id="c"+str(i),input="z a "+str(i+1900),expected=str(i+1900)+" a z",critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            reproduction=treasury.reproduce(e,nomination,reproduction_suite)
            asset=treasury.release(r,reproduction["id"],[ev])
            CognitiveCache(k).execute(asset,["z a 1","z a 2"],"operator")
            y=report(k,"operator")["methodologies"][0]
            self.assertEqual(y["direct_assets"],[asset])
            self.assertEqual(y["observed_direct_invocations"],2)
            self.assertEqual(y["evaluation_calls"],70)
            self.assertEqual(y["successful_reproductions"],1)
            from atlas.methodology_allocation import MethodologyAllocation
            a=MethodologyAllocation(k)
            upcoming=f.freeze([dict(id="c"+str(i),input="z a "+str(i+2900),expected=str(i+2900)+" a z",critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            allocation=a.plan([dict(suite=upcoming,slot="research",budget=310,risk=1,value=100)],310,1,"operator")
            self.assertEqual(allocation["selected"],[upcoming])
            self.assertEqual(allocation["options"][0]["historical"]["released"],1)
            from atlas.research_calibration import ResearchCalibration
            calibration=ResearchCalibration(k)
            forecast=calibration.freeze(allocation["id"],{upcoming:7500},60,"operator")
            with self.assertRaises(Conflict):calibration.score(forecast["id"],"operator")
            with self.assertRaises(Conflict):calibration.freeze(allocation["id"],{upcoming:5000},60,"operator")
            with patch("atlas.gepa_runtime.optimize_local",side_effect=optimize):
                result=GEPAResearch(k).run(upcoming,310,"operator",methodology_slot="research",allocation=allocation["id"])
            self.assertEqual(result["allocation"],allocation["id"])
            self.assertEqual(a.observe(allocation["id"],"operator")["completed_evaluation_calls"],70)
            failed_suite=f.freeze([dict(id="c"+str(i),input="z a "+str(i+3900),expected=str(i+3900)+" a z",critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            failed_plan=a.plan([dict(suite=failed_suite,slot="research",budget=310,risk=1,value=100)],310,1,"operator")
            with patch("atlas.gepa_runtime.optimize_local",side_effect=RuntimeError("fixture failure")):
                with self.assertRaises(RuntimeError):GEPAResearch(k).run(failed_suite,310,"operator",methodology_slot="research",allocation=failed_plan["id"])
            observed=a.observe(failed_plan["id"],"operator")
            self.assertEqual(observed["failed_reserved_cap"],310)
            self.assertEqual(observed["completed_evaluation_calls"],0)
            with k.tx() as db:
                history=a.history(db)[release["id"]]
                self.assertEqual(history["failed_attempts"],1)
                self.assertEqual(history["attempts"],3)
                self.assertEqual(history["released"],1)
            with patch.object(k,"clock",return_value=forecast["deadline"]+1):
                scored=calibration.score(forecast["id"],"operator")
                self.assertEqual(scored["brier_score"],.5625)
                self.assertEqual(scored["not_started"],0)
                self.assertEqual(calibration.score(forecast["id"],"operator"),scored)
            from atlas.research_predictor import ResearchPredictor
            predictor=ResearchPredictor(k)
            prospective=f.freeze([dict(id="c"+str(i),input="z a "+str(i+4900),expected=str(i+4900)+" a z",critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            with patch.object(k,"clock",return_value=forecast["deadline"]+2):
                next_plan=a.plan([dict(suite=prospective,slot="research",budget=310,risk=1,value=100)],310,1,"operator")
                prediction=predictor.freeze(next_plan["id"],60,"operator")
                self.assertEqual(prediction["model"]["total"],1)
                self.assertEqual(prediction["training_scores"],[scored["id"]])
                self.assertEqual(predictor.report("operator")["unscored_forecasts"],1)
                with self.assertRaises(Conflict):predictor.score(prediction["id"],"operator")
            with patch.object(k,"clock",return_value=forecast["deadline"]+63):
                evaluated=predictor.score(prediction["id"],"operator")
                self.assertLess(evaluated["candidate_brier"],evaluated["baseline_brier"])
                self.assertEqual(predictor.report("operator")["scored_suites"],1)
                self.assertEqual(predictor.score(prediction["id"],"operator"),evaluated)
                with self.assertRaises(Forbidden):predictor.audit(r,prediction["id"])
                audit=predictor.audit(e2,prediction["id"])
                self.assertTrue(audit["reproduced"])
                self.assertEqual(audit["training_scores"],[scored["id"]])
                self.assertEqual(predictor.audit(e2,prediction["id"]),audit)
                # Replay must exclude the now available outcome of this prediction.
                with k.tx() as db:
                    self.assertEqual(predictor.verify(db,prediction["id"])["model"]["total"],1)
            selection.revoke(s,release["id"])
            self.assertFalse(report(k,"operator")["methodologies"][0]["methodology_currently_qualified"])
            self.assertEqual(treasury.recall(asset,"operator")["id"],asset)
            self.assertFalse(selection.status("research","operator")["currently_qualified"])
