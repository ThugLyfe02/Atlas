import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from atlas.core import Kernel,Conflict,Forbidden,canonical
from atlas.factory import Factory
from atlas.governance import Governance
from atlas.cortex import Cortex
from atlas.methodology_registry import MethodologyRegistry
from atlas.methodology_selection import MethodologySelection
from atlas.research_admission import ResearchAdmission
from atlas.gepa_runtime import GEPAResearch
from atlas.treasury import Treasury
from atlas.allocation_trial import AllocationTrial,arm_plans
from atlas.methodology_allocation import MethodologyAllocation

class AllocationTrialTests(unittest.TestCase):
    def test_matched_actual_execution_and_deadline_receipts(self):
        with tempfile.TemporaryDirectory() as d:
            now=[1000.0];k=Kernel(d+"/db",clock=lambda:now[0]);g=Governance(k);f=Factory(k);m=MethodologyRegistry(k);t=Treasury(k)
            p=g.issue("p","proposer",1000,"operator");e=g.issue("e","evaluator",1000,"operator");e2=g.issue("e2","evaluator",1000,"operator");s=g.issue("s","security",1000,"operator");r=g.issue("r","release",1000,"operator")
            def suite(offset):
                return f.freeze([dict(id="c"+str(i),input="z a "+str(offset+i),expected=str(offset+i)+" a z",critical=i==19,split="train" if i<5 else "validation" if i<10 else "holdout") for i in range(20)],"operator")
            def optimize(rows,budget,adaptive=False):
                return (["sort_words"] if adaptive else ["identity"]),50
            ResearchAdmission(k).configure(10000,2,"operator")
            cohorts=[suite(j*100) for j in range(3)];plan=m.freeze(p,cohorts,300)["id"]
            with patch("atlas.gepa_runtime.optimize_local",side_effect=optimize):
                for i,c in enumerate(cohorts):m.evaluate(e if i<2 else e2,plan,c)
            q=m.qualify(s,plan);ev=Cortex(k).add("fixture","fixture",[],600,"operator")["id"]
            release=m.release(r,q["id"],[ev])["id"]
            MethodologySelection(k).select(r,"research",release,0)
            with patch("atlas.gepa_runtime.optimize_local",side_effect=optimize):
                seed=GEPAResearch(k).run(suite(1000),310,"operator",methodology_slot="research")
            n=t.nominate(p,seed["id"]);rep=t.reproduce(e,n,suite(1100));t.release(r,rep["id"],[ev])
            pairs=[[dict(suite=suite(2000+j*100+i*1000),slot="research",budget=310,risk=1,value=100) for i in range(2)] for j in range(2)]
            gate={"selection":"fixture","slot":"advisory","generation":1,"release":"fixture","authority":"advisory-only"}
            a=AllocationTrial(k)
            # Predictor qualification is simulated; real GEPA admission,
            # allocation binding, Treasury and journal are exercised.
            with patch("atlas.predictor_qualification.PredictorQualification.admission",return_value=gate):
                result=a.freeze(p,pairs,310,1,"advisory",60);trial=result["id"]
                plans=result["plans"]
                self.assertTrue(all(len(x["selected"])==1 for x in plans.values()))
                self.assertEqual(len({o["suite"] for arm in plans.values() for o in arm["options"]}),4)
                with self.assertRaises(Conflict):a.freeze(p,pairs,310,1,"advisory",60)
                with self.assertRaises(Conflict):a.score(e,trial)
                with self.assertRaises(Forbidden):a.score(r,trial)
                unselected=next(o["suite"] for o in plans["reference"]["options"] if o["suite"] not in plans["reference"]["selected"])
                with self.assertRaises(Conflict):GEPAResearch(k).run(unselected,310,"operator",methodology_slot="research",allocation=plans["reference"]["id"])
                with self.assertRaises(sqlite3.IntegrityError):
                    with k.tx() as db:
                        db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(plans["reference"]["selected"][0],canonical({"scope":"other engine"})))
                with patch("atlas.gepa_runtime.optimize_local",side_effect=optimize):
                    ref=GEPAResearch(k).run(plans["reference"]["selected"][0],310,"operator",methodology_slot="research",allocation=plans["reference"]["id"])
                n=t.nominate(p,ref["id"]);rep=t.reproduce(e,n,suite(5000));t.release(r,rep["id"],[ev])
                with patch("atlas.gepa_runtime.optimize_local",side_effect=RuntimeError("fixture failure")):
                    with self.assertRaises(RuntimeError):GEPAResearch(k).run(plans["predictive"]["selected"][0],310,"operator",methodology_slot="research",allocation=plans["predictive"]["id"])
                now[0]=1061
                score=a.score(e,trial)
                self.assertEqual(score["arms"]["reference"]["delivered_campaigns"],1)
                self.assertEqual(score["arms"]["reference"]["completed_calls"],70)
                self.assertEqual(score["arms"]["predictive"]["failed_cap"],310)
                self.assertEqual(score["delivery_difference"],-1)
                self.assertEqual(a.score(e,trial),score)
                with self.assertRaises(Forbidden):a.audit(e,trial)
                audit=a.audit(e2,trial)
                self.assertTrue(audit["reproduced"])
                self.assertEqual(a.audit(e2,trial),audit)
                report=a.report("operator")["groups"][0]
                self.assertTrue(report["complete"])
                self.assertEqual(report["losing_trials"],1)
                self.assertEqual(report["arms"]["predictive"]["failed_cap"],310)
                self.assertEqual(report["arms"]["reference"]["opportunities"],2)
                # The replay must ignore later events, including its own audit.
                self.assertEqual(a.score(e,trial),score)
