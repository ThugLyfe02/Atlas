"""Bounded intelligence measurement and evidence-linked capability inheritance."""
import json
import math
from .core import canonical,digest,identifier,Forbidden,Conflict,Missing
from .cortex import Cortex
from .lab import verified_events

def operator(actor):
    if actor!="operator": raise Forbidden("operator only")

def paired_gain(rows):
    """Matched observations, not a causal proof unless the study is controlled."""
    if not isinstance(rows,list) or not 1<=len(rows)<=2000: raise ValueError("bounded paired cases required")
    seen=set(); wins=losses=0; base_cost=trial_cost=0; critical=[]
    for r in rows:
        if set(r)!={"id","baseline","candidate","baseline_cost","candidate_cost","critical"}: raise ValueError("case schema")
        i=identifier(r["id"])
        if i in seen: raise ValueError("duplicate case")
        seen.add(i)
        if any(type(r[k]) is not bool for k in ("baseline","candidate","critical")): raise ValueError("boolean outcome required")
        for k in ("baseline_cost","candidate_cost"):
            if type(r[k]) is not int or not 0<=r[k]<=10**9: raise ValueError("integer accounting units required")
        wins+=int(r["candidate"] and not r["baseline"]); losses+=int(r["baseline"] and not r["candidate"])
        base_cost+=r["baseline_cost"]; trial_cost+=r["candidate_cost"]
        if r["critical"] and not r["candidate"]: critical.append(i)
    n=wins+losses
    p=sum(math.comb(n,i) for i in range(wins,n+1))/2**n if n else 1.0
    return {"cases":len(rows),"wins":wins,"losses":losses,"quality_delta":(wins-losses)/len(rows),"p_one_sided":p,"critical_failures":sorted(critical),"baseline_cost":base_cost,"candidate_cost":trial_cost,"cost_delta":trial_cost-base_cost,"superiority_signal":not critical and wins>losses and p<=.05,"noninferiority_proven":False}

class Compounding:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS compound_study(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS compound_asset(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS compound_retired(id TEXT PRIMARY KEY REFERENCES compound_asset(id))")
    def load(self,db,table,key):
        if table not in ("compound_study","compound_asset"): raise ValueError("table")
        r=db.execute("SELECT body FROM "+table+" WHERE id=?",(key,)).fetchone()
        if not r: raise Missing("record absent")
        b=json.loads(r[0])
        if digest(b)!=key: raise Conflict("record integrity")
        return b
    def study(self,baseline,candidate,cohort,rows,actor):
        operator(actor)
        for v in (baseline,candidate,cohort): identifier(v)
        if baseline==candidate: raise ValueError("distinct arms")
        report=paired_gain(rows)
        body=dict(baseline=baseline,candidate=candidate,cohort=cohort,rows=sorted(rows,key=lambda x:x["id"]),report=report,trust="operator-attested",deployment_authorized=False)
        key=digest(body)
        with self.k.tx() as db:
            self.install(db)
            cur=db.execute("INSERT OR IGNORE INTO compound_study VALUES (?,?)",(key,canonical(body)))
            if cur.rowcount: self.k.event(db,actor,"compound.study",{"id":key,"cohort":cohort})
        return {"id":key,**report}
    def asset(self,name,study,evidence,parents,actor):
        operator(actor); identifier(name)
        if not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(x,str) for x in evidence): raise ValueError("evidence required")
        if not isinstance(parents,list) or len(parents)>16 or any(not isinstance(x,str) for x in parents): raise ValueError("parents")
        with self.k.tx() as db:
            self.install(db)
            s=self.load(db,"compound_study",study)
            if not s["report"]["superiority_signal"]: raise Conflict("study not eligible")
            c=Cortex(self.k); c.install(db)
            for e in evidence:
                if not c.check(db,e,self.k.clock())["usable"]: raise Conflict("evidence unavailable")
            for p in parents: self._check(db,p)
            body=dict(name=name,study=study,evidence=sorted(set(evidence)),parents=sorted(set(parents)),authority="none",trust="operator-attested research asset")
            key=digest(body)
            cur=db.execute("INSERT OR IGNORE INTO compound_asset VALUES (?,?)",(key,canonical(body)))
            if cur.rowcount: self.k.event(db,actor,"compound.asset",{"id":key,"study":study})
            return key
    def _check(self,db,asset):
        c=Cortex(self.k); c.install(db); stack=[asset]; seen=set()
        while stack:
            a=stack.pop()
            if a in seen: continue
            if len(seen)>=1000: raise Conflict("lineage bound")
            seen.add(a); b=self.load(db,"compound_asset",a)
            self.load(db,"compound_study",b["study"])
            if db.execute("SELECT 1 FROM compound_retired WHERE id=?",(a,)).fetchone(): raise Conflict("retired ancestor")
            if not all(c.check(db,e,self.k.clock())["usable"] for e in b["evidence"]): raise Conflict("invalid supporting evidence")
            stack.extend(b["parents"])
        return sorted(seen)
    def recall(self,asset,actor):
        operator(actor)
        with self.k.tx() as db:
            self.install(db); lineage=self._check(db,asset)
            return {"id":asset,**self.load(db,"compound_asset",asset),"lineage":lineage}
    def retire(self,asset,actor):
        operator(actor)
        with self.k.tx() as db:
            self.install(db); self.load(db,"compound_asset",asset)
            cur=db.execute("INSERT OR IGNORE INTO compound_retired VALUES (?)",(asset,))
            if cur.rowcount: self.k.event(db,actor,"compound.retired",{"id":asset})
        return {"retired":True}
    def failures(self,actor):
        operator(actor)
        with self.k.tx() as db:
            out={}
            for row,p in verified_events(db):
                if row["kind"] not in ("lease.expired","task.evidence_invalidated","task.budget_exhausted","task.inference_budget_exhausted"): continue
                key=digest([row["kind"],p.get("effect"),p.get("status")])
                r=out.setdefault(key,dict(kind=row["kind"],effect=p.get("effect"),status=p.get("status"),count=0,first=row["hash"]))
                r["count"]+=1
            return sorted(out.values(),key=lambda r:(-r["count"],r["first"]))[:100]
