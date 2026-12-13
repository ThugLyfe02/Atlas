"""Matched-cap actual GEPA methodology trials with permanent holdout retirement.

Neither arm receives holdout examples. Equal caps are not necessarily equal
realized computation; both are reported. No automatic methodology promotion.
"""
import json
import secrets
import time
from .core import canonical,digest,Conflict,Forbidden,Missing
from .factory import Factory
from .campaign import Campaign
from .novelty import Novelty
from .research_admission import ResearchAdmission
from .experiments import transform
from .compounding import paired_gain

METHODS={"fixed":"gepa-fixed-v1","adaptive":"gepa-visible-trace-one-edit-v1"}

class MethodologyTrial:
    def __init__(self,k):self.k=k
    def install(self,db):
        Factory(self.k).install(db);Campaign(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS methodology_trial(id TEXT PRIMARY KEY,suite TEXT UNIQUE NOT NULL,body TEXT NOT NULL)")
    def run(self,suite,budget,actor,plan=None,token=None):
        if actor!="operator":raise Forbidden("operator only")
        if type(budget) is not int or not 200<=budget<=10000:raise ValueError("per-arm evaluation cap")
        from .methodology_registry import MethodologyRegistry,runtime_manifest
        from .governance import Governance
        evaluator=None;guard=None
        if plan is not None:
            gov=Governance(self.k);evaluator,role=gov.authenticate(token)
            if role!="evaluator":raise Forbidden("evaluator required")
            guard=gov._guard(token,evaluator,role)
        elif token is not None:raise ValueError("plan required")
        with self.k.tx() as db:
            self.install(db)
            if guard:guard(db)
            MethodologyRegistry(self.k).guard(db,plan,suite,budget,evaluator)
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone():raise Conflict("holdout consumed")
            cases=Factory(self.k).load(db,"factory_suite",suite)["cases"]
            if len(cases)>100 or any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000 for c in cases):raise ValueError("bounded text cohort")
            Novelty(self.k).check(db,suite,cases,plan=plan)
            hold=[c for c in cases if c["split"]=="holdout"]
            if budget<len(hold)+4*len(cases):raise ValueError("insufficient arm budget")
            reserve={"scope":"Methodology reserved holdout","reservation":secrets.token_hex(32),"budget_each":budget}
            if plan is not None:reserve["plan"]=plan
            ResearchAdmission(self.k).reserve(db,reserve["reservation"],2*budget)
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical(reserve)))
            self.k.event(db,actor,"methodology.reserved",{"suite":suite,"reservation":reserve["reservation"]})
        try:
            from .gepa_runtime import optimize_local
            visible=[c for c in cases if c["split"]!="holdout"]
            arms={}
            # Counterbalance order using a frozen suite fingerprint, not outcomes.
            order=["fixed","adaptive"] if int(suite[-1],16)%2==0 else ["adaptive","fixed"]
            for method in order:
                start=time.thread_time_ns()
                program,calls=optimize_local(visible,budget-len(hold),adaptive=(method=="adaptive"))
                cpu=time.thread_time_ns()-start
                transform("",program)
                if type(calls) is not int or not 0<=calls<=budget-len(hold):raise Conflict("arm exceeded budget")
                arms[method]={"methodology":METHODS[method],"program":program,"search_calls":calls,"total_calls":calls+len(hold),"search_thread_cpu_ns":cpu}
            rows=[]
            for c in hold:
                a=transform(c["input"],arms["fixed"]["program"])==c["expected"]
                z=transform(c["input"],arms["adaptive"]["program"])==c["expected"]
                rows.append(dict(id=c["id"],baseline=a,candidate=z,baseline_cost=len(arms["fixed"]["program"]),candidate_cost=len(arms["adaptive"]["program"]),critical=c["critical"]))
            report=paired_gain(rows)
            body={"suite":suite,"budget_each":budget,"arms":arms,"order":order,"report":report,"correct":{"fixed":sum(r["baseline"] for r in rows),"adaptive":sum(r["candidate"] for r in rows)},"scope":"matched evaluation caps; actual calls and diagnostic search CPU separately reported","deployment_authorized":False}
            if plan is not None:body.update(plan=plan,evaluator=evaluator,runtime=runtime_manifest())
            key=digest(body)
            with self.k.tx() as db:
                if guard:guard(db)
                MethodologyRegistry(self.k).guard(db,plan,suite,budget,evaluator)
                row=db.execute("SELECT report FROM experiment_holdout WHERE suite=?",(suite,)).fetchone()
                if not row or json.loads(row[0])!=reserve:raise Conflict("methodology reservation lost")
                db.execute("INSERT INTO methodology_trial VALUES (?,?,?)",(key,suite,canonical(body)))
                db.execute("UPDATE experiment_holdout SET report=? WHERE suite=?",(canonical({"id":key,"scope":"methodology comparison"}),suite))
                ResearchAdmission(self.k).settle(db,reserve["reservation"],sum(a["total_calls"] for a in arms.values()))
                self.k.event(db,actor,"methodology.completed",{"id":key,"suite":suite})
            return {"id":key,**body}
        except BaseException:
            with self.k.tx() as db:
                row=db.execute("SELECT report FROM experiment_holdout WHERE suite=?",(suite,)).fetchone()
                if row and json.loads(row[0])==reserve:
                    db.execute("UPDATE experiment_holdout SET report=? WHERE suite=?",(canonical({**reserve,"scope":"Methodology failed; holdout retired"}),suite))
                    ResearchAdmission(self.k).fail(db,reserve["reservation"])
                    self.k.event(db,actor,"methodology.failed",{"suite":suite})
            raise
    def inspect(self,trial,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            row=db.execute("SELECT body,suite FROM methodology_trial WHERE id=?",(trial,)).fetchone()
            if not row:raise Missing("trial absent")
            b=json.loads(row["body"])
            if digest(b)!=trial or b["suite"]!=row["suite"]:raise Conflict("trial integrity")
            return {"id":trial,**b}
