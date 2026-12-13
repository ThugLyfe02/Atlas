"""Authenticated reproduction of deterministic research on a fresh frozen cohort.
Separate credentials, not separate physical evaluator infrastructure. No deployment.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .factory import Factory
from .campaign import Campaign
from .experiments import transform
from .compounding import paired_gain,Compounding
from .governance import Governance
from .cortex import Cortex

class Treasury:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS treasury_nomination(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS treasury_reproduction(id TEXT PRIMARY KEY, nomination TEXT NOT NULL UNIQUE REFERENCES treasury_nomination(id),suite TEXT NOT NULL UNIQUE,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS treasury_release(id TEXT PRIMARY KEY, reproduction TEXT NOT NULL UNIQUE REFERENCES treasury_reproduction(id),body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS treasury_revoked(id TEXT PRIMARY KEY REFERENCES treasury_release(id))")
    def load(self,db,table,key):
        if table not in ("treasury_nomination","treasury_reproduction","treasury_release"): raise ValueError("invalid table")
        r=db.execute("SELECT body FROM "+table+" WHERE id=?",(key,)).fetchone()
        if not r: raise Missing("treasury record absent")
        b=json.loads(r[0])
        if digest(b)!=key: raise Conflict("treasury record integrity")
        return b
    def nominate(self,token,campaign):
        g=Governance(self.k); principal,role=g.authenticate(token)
        if role!="proposer": raise Forbidden("proposer only")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db); self.install(db); Campaign(self.k).install(db)
            r=db.execute("SELECT body FROM closed_campaign WHERE id=?",(campaign,)).fetchone()
            if not r: raise Missing("campaign absent")
            b=json.loads(r[0])
            if digest(b)!=campaign or not b["report"]["superiority_signal"]: raise Conflict("campaign ineligible")
            body={"campaign":campaign,"proposer":principal,"baseline":b["baseline"],"candidate":b["candidate"],"source_suite":b["suite"],"authority":"none"}
            nid=digest(body)
            cur=db.execute("INSERT OR IGNORE INTO treasury_nomination VALUES (?,?)",(nid,canonical(body)))
            if cur.rowcount:self.k.event(db,principal,"treasury.nominated",{"id":nid})
            return nid
    def reproduce(self,token,nomination,suite):
        g=Governance(self.k); principal,role=g.authenticate(token)
        if role!="evaluator": raise Forbidden("evaluator only")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db); self.install(db); f=Factory(self.k);f.install(db);Campaign(self.k).install(db)
            n=self.load(db,"treasury_nomination",nomination)
            if principal==n["proposer"]: raise Forbidden("self evaluation")
            if suite==n["source_suite"]: raise Conflict("fresh cohort required")
            original=f.load(db,"factory_suite",n["source_suite"])["cases"]
            new=f.load(db,"factory_suite",suite)["cases"]
            if {digest(c["input"]) for c in original}&{digest(c["input"]) for c in new}: raise Conflict("source cohort overlap")
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone(): raise Conflict("holdout consumed")
            if db.execute("SELECT 1 FROM treasury_reproduction WHERE nomination=?",(nomination,)).fetchone(): raise Conflict("nomination already evaluated")
            hold=[c for c in new if c["split"]=="holdout"]
            rows=[dict(id=c["id"],baseline=transform(c["input"],n["baseline"])==c["expected"],candidate=transform(c["input"],n["candidate"])==c["expected"],baseline_cost=len(n["baseline"]),candidate_cost=len(n["candidate"]),critical=c["critical"]) for c in hold]
            report=paired_gain(rows)
            b={"nomination":nomination,"suite":suite,"evaluator":principal,"rows":rows,"report":report,"scope":"deterministic local reproduction","cost_units":"transform steps","deployment_authorized":False}
            rid=digest(b)
            db.execute("INSERT INTO treasury_reproduction VALUES (?,?,?,?)",(rid,nomination,suite,canonical(b)))
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical({"id":rid,"scope":b["scope"]})))
            self.k.event(db,principal,"treasury.reproduced",{"id":rid,"eligible":report["superiority_signal"]})
            return {"id":rid,**b}
    def release(self,token,reproduction,evidence):
        g=Governance(self.k); principal,role=g.authenticate(token)
        if role!="release": raise Forbidden("release only")
        if not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(x,str) for x in evidence): raise ValueError("evidence required")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db);self.install(db)
            r=self.load(db,"treasury_reproduction",reproduction)
            n=self.load(db,"treasury_nomination",r["nomination"])
            if principal in (n["proposer"],r["evaluator"]): raise Forbidden("separate release authority required")
            if not r["report"]["superiority_signal"]: raise Conflict("reproduction failed")
            c=Cortex(self.k);c.install(db)
            if not all(c.check(db,x,self.k.clock())["usable"] for x in evidence): raise Conflict("evidence unavailable")
            b={"reproduction":reproduction,"release_principal":principal,"evidence":sorted(set(evidence)),"program":n["candidate"],"authority":"none","deployment_authorized":False}
            aid=digest(b)
            old=db.execute("SELECT id FROM treasury_release WHERE reproduction=?",(reproduction,)).fetchone()
            if old:
                if old[0]!=aid: raise Conflict("release already recorded")
                if db.execute("SELECT 1 FROM treasury_revoked WHERE id=?",(aid,)).fetchone(): raise Conflict("release revoked")
                return aid
            db.execute("INSERT INTO treasury_release VALUES (?,?,?)",(aid,reproduction,canonical(b)))
            self.k.event(db,principal,"treasury.released",{"id":aid,"reproduction":reproduction})
            return aid
    def _usable(self,db,asset):
        b=self.load(db,"treasury_release",asset)
        if db.execute("SELECT 1 FROM treasury_revoked WHERE id=?",(asset,)).fetchone(): raise Conflict("asset revoked")
        r=self.load(db,"treasury_reproduction",b["reproduction"])
        n=self.load(db,"treasury_nomination",r["nomination"])
        c=Cortex(self.k);c.install(db)
        if not all(c.check(db,x,self.k.clock())["usable"] for x in b["evidence"]): raise Conflict("evidence unavailable")
        if b["program"]!=n["candidate"] or not r["report"]["superiority_signal"]: raise Conflict("qualification mismatch")
        return b,r,n
    def recall(self,asset,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);b,r,n=self._usable(db,asset)
            return {"id":asset,**b,"qualification":r["report"],"scope":r["scope"]}
    def inventory(self,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            c=Cortex(self.k);c.install(db)
            out=[]
            for row in db.execute("SELECT id FROM treasury_release ORDER BY rowid DESC LIMIT 100"):
                aid=row["id"];b=self.load(db,"treasury_release",aid)
                r=self.load(db,"treasury_reproduction",b["reproduction"])
                n=self.load(db,"treasury_nomination",r["nomination"])
                revoked=bool(db.execute("SELECT 1 FROM treasury_revoked WHERE id=?",(aid,)).fetchone())
                usable=not revoked and all(c.check(db,x,self.k.clock())["usable"] for x in b["evidence"])
                out.append({"id":aid,"campaign":n["campaign"],"usable":usable,"program":b["program"],"qualification":r["report"],"scope":r["scope"]})
            return out
    def revoke(self,asset,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);self.load(db,"treasury_release",asset)
            cur=db.execute("INSERT OR IGNORE INTO treasury_revoked VALUES (?)",(asset,))
            if cur.rowcount:self.k.event(db,actor,"treasury.revoked",{"id":asset})
        return {"revoked":True}
