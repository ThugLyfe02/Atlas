"""Qualification of inherited local intelligence, with no automatic deployment.

This module executes only the existing allowlisted text transformation DSL.
Separate credentials are enforced transactionally; physical evaluator isolation
and model-driven research are deliberately not claimed.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .treasury import Treasury
from .governance import Governance
from .factory import Factory
from .campaign import Campaign
from .experiments import transform
from .compounding import paired_gain

class Frontier:
    def __init__(self,k): self.k=k
    def install(self,db):
        Treasury(self.k).install(db)
        Factory(self.k).install(db)
        Campaign(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS frontier_trial(id TEXT PRIMARY KEY,asset TEXT NOT NULL REFERENCES treasury_release(id),suite TEXT NOT NULL UNIQUE,body TEXT NOT NULL)")
    def _check(self,db,asset):
        return Treasury(self.k)._lineage(db,asset)
    def evaluate(self,token,asset,suite):
        g=Governance(self.k);principal,role=g.authenticate(token)
        if role!="evaluator": raise Forbidden("evaluator only")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db);self.install(db)
            ancestors=self._check(db,asset)
            t=Treasury(self.k);b,r,n=t._usable(db,asset)
            if principal in (n["proposer"],b["release_principal"]): raise Forbidden("independent evaluator required")
            f=Factory(self.k); new=f.load(db,"factory_suite",suite)["cases"]
            if any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000 for c in new): raise ValueError("bounded text corpus required")
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone(): raise Conflict("holdout consumed")
            inputs={digest(c["input"]) for c in new}
            prior=set()
            for aid in ancestors:
                _,ar,an=t._usable(db,aid)
                prior.update((ar["suite"],an["source_suite"]))
            for aid in ancestors:
                prior.update(x[0] for x in db.execute("SELECT suite FROM frontier_trial WHERE asset=?",(aid,)))
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta_ablation'").fetchone():
                    prior.update(x[0] for x in db.execute("SELECT suite FROM meta_ablation WHERE asset=?",(aid,)))
                from .cohort import linked_suites
                prior.update(linked_suites(db,aid))
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reuse_trial'").fetchone():
                    prior.update(x[0] for x in db.execute("SELECT suite FROM reuse_trial WHERE asset=?",(aid,)))
            for sid in prior:
                old=f.load(db,"factory_suite",sid)["cases"]
                if inputs & {digest(c["input"]) for c in old}: raise Conflict("cohort overlap")
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,new)
            hold=[c for c in new if c["split"]=="holdout"]
            rows=[dict(id=c["id"],baseline=transform(c["input"],n["baseline"])==c["expected"],candidate=transform(c["input"],b["program"])==c["expected"],baseline_cost=len(n["baseline"]),candidate_cost=len(b["program"]),critical=c["critical"]) for c in hold]
            report=paired_gain(rows)
            body=dict(asset=asset,suite=suite,evaluator=principal,rows=rows,report=report,scope="deterministic local longitudinal evaluation",deployment_authorized=False)
            key=digest(body)
            db.execute("INSERT INTO frontier_trial VALUES (?,?,?,?)",(key,asset,suite,canonical(body)))
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical({"id":key,"scope":body["scope"]})))
            # Fail closed on measured critical failures. Statistical inconclusiveness is not proof of degradation.
            if report["critical_failures"]:
                db.execute("INSERT OR IGNORE INTO treasury_revoked VALUES (?)",(asset,))
                self.k.event(db,principal,"frontier.quarantined",{"asset":asset,"trial":key})
            self.k.event(db,principal,"frontier.evaluated",{"asset":asset,"trial":key,"eligible":report["superiority_signal"]})
            return {"id":key,**body}
    def inventory(self,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            out=[]
            for row in db.execute("SELECT id,body FROM frontier_trial ORDER BY rowid DESC LIMIT 100"):
                b=json.loads(row["body"])
                if digest(b)!=row["id"]: raise Conflict("trial integrity")
                out.append({"id":row["id"],"asset":b["asset"],"report":b["report"],"scope":b["scope"]})
            return out
