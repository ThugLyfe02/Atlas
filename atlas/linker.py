"""Qualified capability composition with fresh-cohort differential evaluation.
Only the existing deterministic text DSL executes. No deployment authority.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .treasury import Treasury
from .factory import Factory
from .campaign import Campaign
from .governance import Governance
from .experiments import transform
from .compounding import paired_gain

class Linker:
    def __init__(self,k):self.k=k
    def install(self,db):
        Treasury(self.k).install(db);Factory(self.k).install(db);Campaign(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS linker_trial(id TEXT PRIMARY KEY,suite TEXT UNIQUE NOT NULL,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS linker_dependency(trial TEXT NOT NULL REFERENCES linker_trial(id),asset TEXT NOT NULL REFERENCES treasury_release(id),PRIMARY KEY(trial,asset))")
    def evaluate(self,token,assets,suite):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator only")
        if not isinstance(assets,list) or not 2<=len(assets)<=3 or any(not isinstance(a,str) for a in assets) or len(set(assets))!=len(assets):raise ValueError("2–3 distinct assets required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            t=Treasury(self.k);f=Factory(self.k)
            programs=[];ancestors=set();prior=set()
            for a in assets:
                b,r,n=t._usable(db,a)
                if p in (n["proposer"],b["release_principal"]):raise Forbidden("independent evaluator required")
                programs.append(b["program"]);ancestors.update(t._lineage(db,a))
            candidate=[step for program in programs for step in program]
            transform("",candidate)
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone():raise Conflict("holdout consumed")
            cases=f.load(db,"factory_suite",suite)["cases"]
            if any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000 for c in cases):raise ValueError("bounded text cohort")
            for a in ancestors:
                _,r,n=t._usable_single(db,a);prior.update((r["suite"],n["source_suite"]))
                for table in ("frontier_trial","meta_ablation","reuse_trial"):
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                        prior.update(x[0] for x in db.execute("SELECT suite FROM "+table+" WHERE asset=?",(a,)))
                prior.update(x[0] for x in db.execute("SELECT t.suite FROM linker_trial t JOIN linker_dependency d ON t.id=d.trial WHERE d.asset=?",(a,)))
            inputs={digest(c["input"]) for c in cases}
            for sid in prior:
                if inputs & {digest(c["input"]) for c in f.load(db,"factory_suite",sid)["cases"]}:raise Conflict("cohort overlap")
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,cases)
            hold=[c for c in cases if c["split"]=="holdout"]
            reports=[]
            for a,program in zip(assets,programs):
                rows=[dict(id=c["id"],baseline=transform(c["input"],program)==c["expected"],candidate=transform(c["input"],candidate)==c["expected"],baseline_cost=len(program),candidate_cost=len(candidate),critical=c["critical"]) for c in hold]
                report=paired_gain(rows)
                reports.append({"asset":a,"report":report})
            body={"assets":assets,"candidate":candidate,"suite":suite,"evaluator":p,"reports":reports,"research_eligible":all(x["report"]["superiority_signal"] and x["report"]["p_one_sided"]<=.05/len(assets) for x in reports),"scope":"local composition; comparisons against each component with multiplicity correction","deployment_authorized":False}
            key=digest(body)
            db.execute("INSERT INTO linker_trial VALUES (?,?,?)",(key,suite,canonical(body)))
            db.executemany("INSERT INTO linker_dependency VALUES (?,?)",[(key,a) for a in ancestors])
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical({"id":key,"scope":body["scope"]})))
            self.k.event(db,p,"linker.evaluated",{"id":key,"eligible":body["research_eligible"]})
            return {"id":key,**body}
    def inspect(self,trial,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);r=db.execute("SELECT body FROM linker_trial WHERE id=?",(trial,)).fetchone()
            if not r:raise Missing("trial absent")
            b=json.loads(r[0])
            if digest(b)!=trial:raise Conflict("trial integrity")
            try:
                for a in b["assets"]:Treasury(self.k)._usable(db,a)
                usable=True
            except (Conflict,Missing):usable=False
            return {"id":trial,**b,"dependencies_usable":usable,"research_eligible":usable and b["research_eligible"]}
