"""Evidence-bound intellectual capital ledger. Research only; no deployment authority."""
import json
import math
from .core import canonical, digest, identifier, require_text, Forbidden, Conflict, Missing
from .compounding import Compounding, paired_gain
from .cortex import Cortex

def operator(actor):
    if actor != "operator": raise Forbidden("operator only")

class Capital:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS capital_asset(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS capital_trial(id TEXT PRIMARY KEY, asset TEXT NOT NULL REFERENCES capital_asset(id), cohort TEXT UNIQUE NOT NULL, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS capital_outcome(trial TEXT PRIMARY KEY REFERENCES capital_trial(id), body TEXT NOT NULL, hash TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS capital_quarantine(asset TEXT PRIMARY KEY REFERENCES capital_asset(id), reason TEXT NOT NULL)")
    def load(self,db,table,key):
        if table not in ("capital_asset","capital_trial"): raise ValueError("table")
        r=db.execute("SELECT body FROM "+table+" WHERE id=?",(key,)).fetchone()
        if not r: raise Missing("capital record absent")
        b=json.loads(r[0])
        if digest(b)!=key: raise Conflict("capital record integrity")
        return b
    def register(self,asset,owner,license_ref,artifact,actor):
        operator(actor); owner=identifier(owner); license_ref=require_text(license_ref,"license reference",2000)
        if not isinstance(artifact,str) or len(artifact)!=64 or any(c not in "0123456789abcdef" for c in artifact): raise ValueError("artifact SHA-256 required")
        with self.k.tx() as db:
            self.install(db); comp=Compounding(self.k); comp.install(db); comp._check(db,asset)
            b=dict(asset=asset,owner=owner,license_ref=license_ref,artifact=artifact,trust="operator-attested ownership and license; not legal verification",authority="none")
            key=digest(b)
            if db.execute("INSERT OR IGNORE INTO capital_asset VALUES (?,?)",(key,canonical(b))).rowcount:
                self.k.event(db,actor,"capital.registered",{"id":key,"asset":asset})
            return {"id":key,**b}
    def usable(self,db,key):
        b=self.load(db,"capital_asset",key)
        if db.execute("SELECT 1 FROM capital_quarantine WHERE asset=?",(key,)).fetchone(): raise Conflict("asset quarantined")
        comp=Compounding(self.k);comp.install(db);comp._check(db,b["asset"])
        return b
    def freeze(self,asset,cohort,cases,baseline,candidate,margin_bps,actor):
        operator(actor); cohort=identifier(cohort); baseline=identifier(baseline);candidate=identifier(candidate)
        if baseline==candidate or type(margin_bps) is not int or not 0<=margin_bps<=1000: raise ValueError("invalid study policy")
        if not isinstance(cases,list) or not 20<=len(cases)<=2000: raise ValueError("20–2000 frozen cases required")
        seen=set()
        for c in cases:
            if not isinstance(c,dict) or set(c)!={"id","critical"} or type(c["critical"]) is not bool: raise ValueError("case schema")
            i=identifier(c["id"])
            if i in seen: raise ValueError("duplicate case")
            seen.add(i)
        b=dict(asset=asset,cohort=cohort,cases=sorted(cases,key=lambda c:c["id"]),baseline=baseline,candidate=candidate,margin_bps=margin_bps)
        key=digest(b)
        with self.k.tx() as db:
            self.install(db); self.usable(db,asset)
            old=db.execute("SELECT id FROM capital_trial WHERE cohort=?",(cohort,)).fetchone()
            if old and old[0]!=key: raise Conflict("cohort already frozen")
            if not old:
                db.execute("INSERT INTO capital_trial VALUES (?,?,?,?)",(key,asset,cohort,canonical(b)))
                self.k.event(db,actor,"capital.frozen",{"id":key,"asset":asset})
            return {"id":key,**b}
    def settle(self,trial,rows,evidence,actor):
        operator(actor)
        report=paired_gain(rows)
        if not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(x,str) for x in evidence): raise ValueError("evidence required")
        with self.k.tx() as db:
            self.install(db); t=self.load(db,"capital_trial",trial); self.usable(db,t["asset"])
            if sorted([dict(id=r["id"],critical=r["critical"]) for r in rows],key=lambda c:c["id"])!=t["cases"]: raise Conflict("frozen cohort mismatch")
            c=Cortex(self.k);c.install(db)
            if not all(c.check(db,x,self.k.clock())["usable"] for x in evidence): raise Conflict("evidence unavailable")
            # Hoeffding bound for paired differences in [-1,1], conditional on independent cases.
            lower=max(-1,report["quality_delta"]-math.sqrt(2*math.log(20)/len(rows)))
            # Cost includes failures: no survivorship bias. Units must be consistent within trial.
            base=report["baseline_cost"]; cand=report["candidate_cost"]
            saving=(base-cand)/base if base else None
            eligible=not report["critical_failures"] and lower>=-t["margin_bps"]/10000 and saving is not None and saving>=.30
            b=dict(trial=trial,rows=sorted(rows,key=lambda r:r["id"]),evidence=sorted(set(evidence)),report=report,quality_lower_95=lower,cost_saving=saving,conditional_economic_signal=eligible,trust="operator-attested paired observations; independence unverified",deployment_authorized=False)
            h=digest(b);old=db.execute("SELECT hash FROM capital_outcome WHERE trial=?",(trial,)).fetchone()
            if old and old[0]!=h: raise Conflict("trial already settled")
            if not old:
                db.execute("INSERT INTO capital_outcome VALUES (?,?,?)",(trial,canonical(b),h))
                self.k.event(db,actor,"capital.settled",{"trial":trial,"hash":h,"signal":eligible})
            return {"hash":h,**b}
    def inspect(self,asset,actor):
        operator(actor)
        with self.k.tx() as db:
            self.install(db); b=self.load(db,"capital_asset",asset)
            try: self.usable(db,asset); usable=True
            except (Conflict,Missing): usable=False
            c=Cortex(self.k);c.install(db); results=[]
            for r in db.execute("SELECT t.id,o.body,o.hash FROM capital_trial t JOIN capital_outcome o ON o.trial=t.id WHERE t.asset=? ORDER BY t.id",(asset,)):
                body=json.loads(r["body"])
                if digest(body)!=r["hash"] or body["trial"]!=r["id"]: raise Conflict("outcome integrity")
                try: valid=usable and all(c.check(db,x,self.k.clock())["usable"] for x in body["evidence"])
                except Missing: valid=False
                results.append({"trial":r["id"],"hash":r["hash"],"usable":valid,"conditional_economic_signal":valid and body["conditional_economic_signal"],"cost_saving":body["cost_saving"],"quality_lower_95":body["quality_lower_95"]})
            return {"id":asset,**b,"usable":usable,"trials":results,"deployment_authorized":False}
    def quarantine(self,asset,reason,actor):
        operator(actor);reason=require_text(reason,"reason",2000)
        with self.k.tx() as db:
            self.install(db);self.load(db,"capital_asset",asset)
            old=db.execute("SELECT reason FROM capital_quarantine WHERE asset=?",(asset,)).fetchone()
            if old and old[0]!=reason: raise Conflict("quarantine immutable")
            if not old:
                db.execute("INSERT INTO capital_quarantine VALUES (?,?)",(asset,reason))
                self.k.event(db,actor,"capital.quarantined",{"asset":asset,"reason":reason})
            return {"quarantined":True}
