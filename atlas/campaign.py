"""Bounded closed-loop research over trusted declarative transforms.
No arbitrary code, external engines, automatic deployment, or hidden-label isolation claim.
"""
import itertools
import json
from .core import canonical,digest,Forbidden,Conflict,Missing,identifier
from .factory import Factory
from .experiments import OPS,transform
from .compounding import Compounding,paired_gain
from .cortex import Cortex

class Campaign:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS closed_campaign(id TEXT PRIMARY KEY, suite TEXT UNIQUE NOT NULL, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS experiment_holdout(suite TEXT PRIMARY KEY, report TEXT NOT NULL)")
    def run(self,suite,baseline,max_candidates,actor):
        if actor!="operator": raise Forbidden("operator only")
        transform("",baseline)
        if type(max_candidates) is not int or not 1<=max_candidates<=100: raise ValueError("candidate cap")
        with self.k.tx() as db:
            self.install(db)
            old=db.execute("SELECT id,body FROM closed_campaign WHERE suite=?",(suite,)).fetchone()
            if old:
                b=json.loads(old["body"])
                if digest(b)!=old["id"]: raise Conflict("campaign corrupted")
                if b["baseline"]!=list(baseline) or b["max_candidates"]!=max_candidates: raise Conflict("suite consumed")
                return {"id":old["id"],**b}
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone(): raise Conflict("holdout consumed")
            f=Factory(self.k); f.install(db)
            cases=f.load(db,"factory_suite",suite)["cases"]
            if any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000 for c in cases): raise ValueError("bounded text corpus required")
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,cases)
            train=[c for c in cases if c["split"]=="train"]; val=[c for c in cases if c["split"]=="validation"]; hold=[c for c in cases if c["split"]=="holdout"]
            programs=list(itertools.islice((p for n in (1,2,3) for p in itertools.product(OPS,repeat=n)),max_candidates))
            def score(p,cases): return sum(transform(c["input"],p)==c["expected"] for c in cases)
            candidate=min(programs,key=lambda p:(-score(p,train),-score(p,val),len(p),p))
            rows=[dict(id=c["id"],baseline=transform(c["input"],baseline)==c["expected"],candidate=transform(c["input"],candidate)==c["expected"],baseline_cost=len(baseline),candidate_cost=len(candidate),critical=c["critical"]) for c in hold]
            report=paired_gain(rows)
            b=dict(suite=suite,baseline=list(baseline),candidate=list(candidate),max_candidates=max_candidates,executed_candidates=len(programs),evaluation_calls=len(programs)*(len(train)+len(val))+2*len(hold),rows=rows,report=report,scope="local deterministic text transforms",cost_units="transform steps, not measured compute",deployment_authorized=False)
            cid=digest(b)
            db.execute("INSERT INTO closed_campaign VALUES (?,?,?)",(cid,suite,canonical(b)))
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical({"id":cid,"scope":b["scope"]})))
            from .research_commons import ResearchCommons
            ResearchCommons(self.k).register(db,"campaign",cid,b)
            self.k.event(db,actor,"campaign.executed",{"id":cid,"suite":suite,"eligible":report["superiority_signal"]})
            return {"id":cid,**b}
    def preserve(self,campaign,evidence,actor):
        if actor!="operator": raise Forbidden("operator only")
        if not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(x,str) for x in evidence): raise ValueError("evidence required")
        with self.k.tx() as db:
            self.install(db)
            row=db.execute("SELECT body FROM closed_campaign WHERE id=?",(campaign,)).fetchone()
            if not row: raise Missing("campaign absent")
            b=json.loads(row[0])
            if digest(b)!=campaign or not b["report"]["superiority_signal"]: raise Conflict("campaign ineligible")
            c=Cortex(self.k); c.install(db)
            if not all(c.check(db,x,self.k.clock())["usable"] for x in evidence): raise Conflict("evidence unavailable")
            comp=Compounding(self.k); comp.install(db)
            # This is an executable local receipt, not an independently run model experiment.
            study=dict(baseline="local-baseline",candidate="local-candidate",cohort=b["suite"],rows=b["rows"],report=b["report"],trust="locally executed deterministic campaign",campaign=campaign,deployment_authorized=False)
            sid=digest(study)
            db.execute("INSERT OR IGNORE INTO compound_study VALUES (?,?)",(sid,canonical(study)))
            asset=dict(name="local-transform",study=sid,evidence=sorted(set(evidence)),parents=[],authority="none",trust="locally executed research asset",program=b["candidate"],campaign=campaign)
            aid=digest(asset)
            if db.execute("SELECT 1 FROM compound_retired WHERE id=?",(aid,)).fetchone(): raise Conflict("asset retired")
            cur=db.execute("INSERT OR IGNORE INTO compound_asset VALUES (?,?)",(aid,canonical(asset)))
            if cur.rowcount: self.k.event(db,actor,"campaign.preserved",{"campaign":campaign,"asset":aid})
            return {"asset":aid,"study":sid,"deployment_authorized":False}
    def inventory(self,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            out=[]
            for row in db.execute("SELECT id,body FROM closed_campaign ORDER BY rowid DESC LIMIT 100"):
                b=json.loads(row["body"])
                if digest(b)!=row["id"]: raise Conflict("campaign integrity")
                out.append({"id":row["id"],"candidate":b["candidate"],"report":b["report"],"scope":b["scope"],"evaluation_calls":b["evaluation_calls"]})
            return out
