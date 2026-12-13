"""Controlled ablations of qualified local programs on a fresh frozen cohort.
Measures component dependence, not model intelligence or financial value.
"""
import json
from .core import canonical,digest,Conflict,Forbidden
from .treasury import Treasury
from .frontier import Frontier
from .factory import Factory
from .governance import Governance
from .experiments import transform
from .compounding import paired_gain

class MetaScience:
    def __init__(self,k): self.k=k
    def install(self,db):
        Frontier(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS meta_ablation(id TEXT PRIMARY KEY,asset TEXT NOT NULL REFERENCES treasury_release(id),suite TEXT NOT NULL UNIQUE,body TEXT NOT NULL)")
    def ablate(self,token,asset,suite):
        g=Governance(self.k); principal,role=g.authenticate(token)
        if role!="evaluator": raise Forbidden("evaluator only")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db);self.install(db)
            t=Treasury(self.k); b,r,n=t._usable(db,asset)
            if principal in (n["proposer"],b["release_principal"]): raise Forbidden("independent evaluator required")
            f=Factory(self.k); cases=f.load(db,"factory_suite",suite)["cases"]
            if any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000 for c in cases): raise ValueError("bounded text corpus required")
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone(): raise Conflict("holdout consumed")
            inputs={digest(c["input"]) for c in cases}
            for ancestor in t._lineage(db,asset):
                _,ar,an=t._usable_single(db,ancestor)
                prior={ar["suite"],an["source_suite"]}
                prior.update(x[0] for x in db.execute("SELECT suite FROM frontier_trial WHERE asset=?",(ancestor,)))
                prior.update(x[0] for x in db.execute("SELECT suite FROM meta_ablation WHERE asset=?",(ancestor,)))
                from .cohort import linked_suites
                prior.update(linked_suites(db,ancestor))
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reuse_trial'").fetchone():
                    prior.update(x[0] for x in db.execute("SELECT suite FROM reuse_trial WHERE asset=?",(ancestor,)))
                for sid in prior:
                    if inputs & {digest(c["input"]) for c in f.load(db,"factory_suite",sid)["cases"]}: raise Conflict("cohort overlap")
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,cases)
            hold=[c for c in cases if c["split"]=="holdout"]
            program=b["program"]
            full=[transform(c["input"],program)==c["expected"] for c in hold]
            reports=[]
            for i,op in enumerate(program):
                reduced=program[:i]+program[i+1:] or ["identity"]
                rows=[dict(id=c["id"],baseline=transform(c["input"],reduced)==c["expected"],candidate=y,baseline_cost=len(reduced),candidate_cost=len(program),critical=c["critical"]) for c,y in zip(hold,full)]
                report=paired_gain(rows)
                reports.append({"position":i,"removed":op,"reduced":reduced,"report":report,"adjusted_signal":report["superiority_signal"] and report["p_one_sided"]<=.05/len(program)})
            body={"asset":asset,"suite":suite,"evaluator":principal,"reports":reports,"full_correct":sum(full),"cases":len(hold),"critical_failures":[c["id"] for c,y in zip(hold,full) if c["critical"] and not y],"scope":"local deterministic component ablation","deployment_authorized":False}
            key=digest(body)
            db.execute("INSERT INTO meta_ablation VALUES (?,?,?,?)",(key,asset,suite,canonical(body)))
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical({"id":key,"scope":body["scope"]})))
            if body["critical_failures"]:
                db.execute("INSERT OR IGNORE INTO treasury_revoked VALUES (?)",(asset,))
                self.k.event(db,principal,"meta.quarantined",{"asset":asset,"trial":key})
            self.k.event(db,principal,"meta.ablation",{"asset":asset,"trial":key})
            return {"id":key,**body}
    def inventory(self,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);out=[]
            for row in db.execute("SELECT id,body FROM meta_ablation ORDER BY rowid DESC LIMIT 100"):
                b=json.loads(row["body"])
                if digest(b)!=row["id"]: raise Conflict("ablation integrity")
                out.append({"id":row["id"],**b})
            return out
