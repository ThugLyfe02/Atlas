"""Recompute stored competence outcomes using the bounded subprocess evaluator."""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .governance import Governance
from .treasury import Treasury
from .factory import Factory
from .competence_benchmark import CompetenceBenchmark
from .evaluator_process import run
from .compounding import paired_gain
from .asset_manifest import manifest_in_tx

class ReproducibilityAudit:
    def __init__(self,k):self.k=k
    def install(self,db):
        CompetenceBenchmark(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS reproducibility_audit(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
    def audit(self,token,receipt):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            row=db.execute("SELECT body,suite FROM competence_benchmark WHERE id=?",(receipt,)).fetchone()
            if not row:raise Missing("benchmark absent")
            b=json.loads(row["body"])
            if digest(b)!=receipt or row["suite"]!=b["suite"]:raise Conflict("benchmark integrity")
            a,r,n=Treasury(self.k)._usable(db,b["asset"])
            if p in (b["evaluator"],n["proposer"],a["release_principal"]):raise Forbidden("distinct audit evaluator")
            m=manifest_in_tx(self.k,db,b["asset"])
            cases=[x for x in Factory(self.k).load(db,"factory_suite",b["suite"])["cases"] if x["split"]=="holdout"]
            result=run([["identity"],a["program"]],cases)
            rows=[];counts=[0,0]
            for c,obs in zip(cases,result["results"]):
                base,cand=obs["correct"];counts[0]+=int(base);counts[1]+=int(cand)
                rows.append(dict(id=c["id"],baseline=base,candidate=cand,baseline_cost=1,candidate_cost=len(a["program"]),critical=c["critical"]))
            recomputed=paired_gain(rows)
            match=recomputed==b["report"] and dict(baseline=counts[0],candidate=counts[1])==b["correct"]
            body={"benchmark":receipt,"asset":b["asset"],"manifest":m["id"],"auditor":p,"request":result["request"],"recomputed_report":recomputed,"outcomes_reproduced":match,"scope":"separate local process and credentials; historical cohort only","fresh_qualification":False,"deployment_authorized":False}
            key=digest(body)
            if db.execute("INSERT OR IGNORE INTO reproducibility_audit VALUES (?,?)",(key,canonical(body))).rowcount:
                self.k.event(db,p,"competence.audited",{"id":key,"benchmark":receipt,"matched":match})
            return {"id":key,**body}
