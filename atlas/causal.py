"""Evidence-bound hypothesis and contradiction registry; no observational causal claims."""
import json
from .core import canonical,digest,identifier,require_text,Forbidden,Conflict,Missing
from .cortex import Cortex

class Causal:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS causal_hypothesis(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS causal_observation(id TEXT PRIMARY KEY,hypothesis TEXT NOT NULL REFERENCES causal_hypothesis(id),body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS causal_input(hypothesis TEXT NOT NULL REFERENCES causal_hypothesis(id),fingerprint TEXT NOT NULL,PRIMARY KEY(hypothesis,fingerprint))")
    def load(self,db,key):
        r=db.execute("SELECT body FROM causal_hypothesis WHERE id=?",(key,)).fetchone()
        if not r: raise Missing("hypothesis absent")
        b=json.loads(r[0])
        if digest(b)!=key: raise Conflict("hypothesis integrity")
        return b
    def propose(self,exposure,outcome,confounders,evidence,actor):
        if actor!="operator":raise Forbidden("operator only")
        exposure=identifier(exposure);outcome=identifier(outcome)
        if exposure==outcome:raise ValueError("distinct variables required")
        if not isinstance(confounders,list) or len(confounders)>32:raise ValueError("confounders")
        confounders=sorted(set(identifier(x) for x in confounders))
        if exposure in confounders or outcome in confounders:raise ValueError("confounder overlaps endpoints")
        if not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(x,str) for x in evidence):raise ValueError("evidence")
        b=dict(exposure=exposure,outcome=outcome,confounders=confounders,evidence=sorted(set(evidence)),scope="unqualified hypothesis")
        key=digest(b)
        with self.k.tx() as db:
            self.install(db);c=Cortex(self.k);c.install(db)
            if not all(c.check(db,x,self.k.clock())["usable"] for x in evidence):raise Conflict("evidence unavailable")
            if db.execute("INSERT OR IGNORE INTO causal_hypothesis VALUES (?,?)",(key,canonical(b))).rowcount:self.k.event(db,actor,"causal.proposed",{"id":key})
        return key
    def observe(self,hypothesis,direction,fingerprint,evidence,method,actor):
        if actor!="operator":raise Forbidden("operator only")
        if direction not in ("supports","contradicts","inconclusive") or method not in ("observational","intervention-reported"):raise ValueError("observation classification")
        if not isinstance(fingerprint,str) or len(fingerprint)!=64 or any(x not in "0123456789abcdef" for x in fingerprint):raise ValueError("fingerprint")
        if not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(x,str) for x in evidence):raise ValueError("evidence")
        b=dict(hypothesis=hypothesis,direction=direction,fingerprint=fingerprint,evidence=sorted(set(evidence)),method=method,trust="operator-attested")
        key=digest(b)
        with self.k.tx() as db:
            self.install(db);h=self.load(db,hypothesis);c=Cortex(self.k);c.install(db)
            if not all(c.check(db,x,self.k.clock())["usable"] for x in h["evidence"]+evidence):raise Conflict("evidence unavailable")
            if db.execute("SELECT 1 FROM causal_observation WHERE id=?",(key,)).fetchone():return key
            if db.execute("SELECT 1 FROM causal_input WHERE hypothesis=? AND fingerprint=?",(hypothesis,fingerprint)).fetchone():raise Conflict("observation fingerprint reused")
            db.execute("INSERT INTO causal_input VALUES (?,?)",(hypothesis,fingerprint))
            db.execute("INSERT INTO causal_observation VALUES (?,?,?)",(key,hypothesis,canonical(b)))
            self.k.event(db,actor,"causal.observed",{"id":key,"hypothesis":hypothesis,"direction":direction})
        return key
    def inspect(self,hypothesis,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);h=self.load(db,hypothesis);c=Cortex(self.k);c.install(db)
            def valid(nodes):
                try:return all(c.check(db,x,self.k.clock())["usable"] for x in nodes)
                except Missing:return False
            current=valid(h["evidence"]);counts={"supports":0,"contradicts":0,"inconclusive":0};stale=0
            for r in db.execute("SELECT id,body FROM causal_observation WHERE hypothesis=?",(hypothesis,)):
                b=json.loads(r["body"])
                if digest(b)!=r["id"] or b["hypothesis"]!=hypothesis:raise Conflict("observation integrity")
                if current and valid(b["evidence"]):counts[b["direction"]]+=1
                else:stale+=1
            return {"id":hypothesis,**h,"usable":current,"counts":counts,"stale":stale,"contested":counts["contradicts"]>0,"causality_established":False,"deployment_authorized":False}
