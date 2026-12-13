"""Bounded capability reuse and compression; fresh evidence required, no external authority."""
import itertools
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .treasury import Treasury
from .factory import Factory
from .campaign import Campaign
from .experiments import transform
from .governance import Governance
from .compounding import paired_gain

class Reuse:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS reuse_trial(id TEXT PRIMARY KEY,asset TEXT NOT NULL REFERENCES treasury_release(id),suite TEXT NOT NULL UNIQUE,body TEXT NOT NULL)")
    def compress(self,token,asset,suite):
        g=Governance(self.k);principal,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator only")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db)
            t=Treasury(self.k);t.install(db);self.install(db)
            b,r,n=t._usable(db,asset)
            if principal in (n["proposer"],b["release_principal"]):raise Forbidden("independent evaluator required")
            f=Factory(self.k);f.install(db);Campaign(self.k).install(db)
            cases=f.load(db,"factory_suite",suite)["cases"]
            if any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000 for c in cases):raise ValueError("bounded text cases required")
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone():raise Conflict("holdout consumed")
            inputs={digest(c["input"]) for c in cases}
            for ancestor in t._lineage(db,asset):
                _,ar,an=t._usable_single(db,ancestor)
                prior={ar["suite"],an["source_suite"]}
                for table in ("frontier_trial","meta_ablation","reuse_trial"):
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                        prior.update(x[0] for x in db.execute("SELECT suite FROM "+table+" WHERE asset=?",(ancestor,)))
                from .cohort import linked_suites
                prior.update(linked_suites(db,ancestor))
                for sid in prior:
                    if inputs & {digest(c["input"]) for c in f.load(db,"factory_suite",sid)["cases"]}:raise Conflict("cohort overlap")
            program=b["program"]
            candidates=sorted({tuple(program[i] for i in ix) for size in range(1,len(program)) for ix in itertools.combinations(range(len(program)),size)},key=lambda p:(len(p),p))
            if not candidates:raise Conflict("no shorter subsequence")
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,cases)
            train=[c for c in cases if c["split"]=="train"];val=[c for c in cases if c["split"]=="validation"];hold=[c for c in cases if c["split"]=="holdout"]
            def matches(p,rows):return all(transform(c["input"],p)==transform(c["input"],program) for c in rows)
            candidate=next((p for p in candidates if matches(p,train) and matches(p,val)),None)
            if candidate is None:raise Conflict("no matching shorter candidate")
            rows=[dict(id=c["id"],baseline=transform(c["input"],program)==c["expected"],candidate=transform(c["input"],candidate)==c["expected"],baseline_cost=len(program),candidate_cost=len(candidate),critical=c["critical"]) for c in hold]
            report=paired_gain(rows);equivalent=matches(candidate,hold)
            body=dict(asset=asset,suite=suite,evaluator=principal,program=program,candidate=list(candidate),report=report,exact_holdout_equivalence=equivalent,research_eligible=equivalent and not report["critical_failures"],scope="bounded local subsequence compression; transform steps only",deployment_authorized=False)
            key=digest(body)
            db.execute("INSERT INTO reuse_trial VALUES (?,?,?,?)",(key,asset,suite,canonical(body)))
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical({"id":key,"scope":body["scope"]})))
            self.k.event(db,principal,"reuse.compared",{"id":key,"asset":asset,"eligible":body["research_eligible"]})
            return {"id":key,**body}
    def inspect(self,trial,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            t=Treasury(self.k);t.install(db);self.install(db)
            r=db.execute("SELECT body FROM reuse_trial WHERE id=?",(trial,)).fetchone()
            if not r:raise Missing("trial absent")
            b=json.loads(r[0])
            if digest(b)!=trial:raise Conflict("trial integrity")
            try:t._usable(db,b["asset"]);usable=True
            except (Conflict,Missing):usable=False
            return {"id":trial,**b,"source_usable":usable,"research_eligible":usable and b["research_eligible"]}
