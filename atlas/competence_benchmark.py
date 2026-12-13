"""Frozen, matched local competence measurement with independent evaluator credentials.
Measures exact behavior and CPU time; never authorizes deployment.
"""
import json
import time
from .core import canonical,digest,Forbidden,Conflict,Missing
from .governance import Governance
from .treasury import Treasury
from .factory import Factory
from .campaign import Campaign
from .experiments import transform
from .compounding import paired_gain
from .conservation import check

class CompetenceBenchmark:
    def __init__(self,k):self.k=k
    def install(self,db):
        Treasury(self.k).install(db);Factory(self.k).install(db);Campaign(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS competence_benchmark(id TEXT PRIMARY KEY, suite TEXT UNIQUE NOT NULL, body TEXT NOT NULL)")
    def run(self,token,asset,suite):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            t=Treasury(self.k);f=Factory(self.k)
            b,r,n=t._usable(db,asset)
            if p in (n["proposer"],b["release_principal"]):raise Forbidden("separate evaluator required")
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone():raise Conflict("holdout consumed")
            cases=f.load(db,"factory_suite",suite)["cases"]
            if any(not isinstance(x["input"],str) or not isinstance(x["expected"],str) or len(x["input"])>1000 or len(x["expected"])>3000 for x in cases):raise ValueError("bounded text cohort")
            inputs={digest(x["input"]) for x in cases}
            for row in db.execute("SELECT s.id FROM factory_suite s JOIN experiment_holdout h ON s.id=h.suite"):
                if inputs & {digest(x["input"]) for x in f.load(db,"factory_suite",row[0])["cases"]}:raise Conflict("prior exact input overlap")
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,cases)
            hold=[x for x in cases if x["split"]=="holdout"]
            if len(hold)<10:raise ValueError("at least ten holdout cases")
            rows=[];cpu=[0,0];correct=[0,0]
            programs=[["identity"],b["program"]]
            for i,x in enumerate(hold):
                result=[False,False]
                for arm in ((0,1) if i%2==0 else (1,0)):
                    start=time.thread_time_ns()
                    output=transform(x["input"],programs[arm])
                    cpu[arm]+=time.thread_time_ns()-start
                    result[arm]=output==x["expected"];correct[arm]+=int(result[arm])
                rows.append(dict(id=x["id"],baseline=result[0],candidate=result[1],baseline_cost=len(programs[0]),candidate_cost=len(programs[1]),critical=x["critical"]))
            report=paired_gain(rows);conservation=check(db,self.k,b["program"],[asset])
            body={"asset":asset,"suite":suite,"evaluator":p,"baseline":"identity","report":report,"correct":dict(baseline=correct[0],candidate=correct[1]),"thread_cpu_ns":dict(baseline=cpu[0],candidate=cpu[1]),"correct_per_cpu_second":dict(baseline=correct[0]*1e9/max(1,cpu[0]),candidate=correct[1]*1e9/max(1,cpu[1])),"conservation":conservation,"eligible":report["superiority_signal"] and conservation["passed"],"scope":"local deterministic identity comparison; diagnostic timing only","deployment_authorized":False}
            key=digest(body)
            db.execute("INSERT INTO competence_benchmark VALUES (?,?,?)",(key,suite,canonical(body)))
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical({"id":key,"scope":"competence benchmark"})))
            self.k.event(db,p,"competence.measured",{"id":key,"asset":asset,"eligible":body["eligible"]})
            return {"id":key,**body}
    def inspect(self,receipt,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);row=db.execute("SELECT body,suite FROM competence_benchmark WHERE id=?",(receipt,)).fetchone()
            if not row:raise Missing("benchmark absent")
            b=json.loads(row["body"])
            if digest(b)!=receipt or b["suite"]!=row["suite"]:raise Conflict("benchmark integrity")
            try:
                from .qualification_freshness import QualificationFreshness
                QualificationFreshness(self.k).guard(db,"competence",receipt)
                a,_,_=Treasury(self.k)._usable(db,b["asset"])
                current=check(db,self.k,a["program"],[b["asset"]])
                usable=current==b["conservation"] and current["passed"]
            except (Conflict,Missing):usable=False
            return {"id":receipt,**b,"currently_eligible":usable and b["eligible"]}
