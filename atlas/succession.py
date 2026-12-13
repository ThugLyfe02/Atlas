"""Explicit model/provider succession and reversible selection of qualified routes.

Selection is research metadata; it cannot dispatch requests or transfer secrets.
"""
import json
from .core import canonical,digest,identifier,Conflict,Forbidden,Missing
from .governance import Governance
from .capital import Capital
from .adapter_registry import AdapterRegistry

class Succession:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS succession_plan(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS succession_selection(slot TEXT PRIMARY KEY,plan TEXT NOT NULL REFERENCES succession_plan(id),generation INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS succession_history(slot TEXT NOT NULL,generation INTEGER NOT NULL,plan TEXT NOT NULL REFERENCES succession_plan(id),PRIMARY KEY(slot,generation))")
    def propose(self,token,slot,primary,fallback,asset,trial):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="proposer":raise Forbidden("proposer only")
        slot=identifier(slot);primary=identifier(primary);fallback=identifier(fallback)
        if primary==fallback:raise ValueError("distinct routes required")
        b=dict(slot=slot,primary=primary,fallback=fallback,asset=asset,trial=trial,proposer=p,authority="none")
        key=digest(b)
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            self._qualify(db,b)
            if db.execute("INSERT OR IGNORE INTO succession_plan VALUES (?,?)",(key,canonical(b))).rowcount:self.k.event(db,p,"succession.proposed",{"id":key,"slot":slot})
        return key
    def _qualify(self,db,b):
        from .cortex import Cortex
        c=Capital(self.k);c.install(db);c.usable(db,b["asset"])
        t=c.load(db,"capital_trial",b["trial"])
        if t["asset"]!=b["asset"] or t["baseline"]!=b["primary"] or t["candidate"]!=b["fallback"]:raise Conflict("qualification route mismatch")
        r=db.execute("SELECT body,hash FROM capital_outcome WHERE trial=?",(b["trial"],)).fetchone()
        if not r:raise Missing("outcome absent")
        o=json.loads(r["body"])
        if digest(o)!=r["hash"] or o["trial"]!=b["trial"] or not o["conditional_economic_signal"]:raise Conflict("qualification unavailable")
        x=Cortex(self.k);x.install(db)
        if not all(x.check(db,e,self.k.clock())["usable"] for e in o["evidence"]):raise Conflict("stale qualification")
    def select(self,token,plan,expected_generation):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="release":raise Forbidden("release only")
        if type(expected_generation) is not int or expected_generation<0:raise ValueError("generation")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            r=db.execute("SELECT body FROM succession_plan WHERE id=?",(plan,)).fetchone()
            if not r:raise Missing("plan absent")
            b=json.loads(r[0])
            if digest(b)!=plan:raise Conflict("plan integrity")
            if p==b["proposer"]:raise Forbidden("self selection")
            self._qualify(db,b)
            old=db.execute("SELECT generation FROM succession_selection WHERE slot=?",(b["slot"],)).fetchone()
            gen=old[0] if old else 0
            if gen!=expected_generation:raise Conflict("stale generation")
            db.execute("INSERT INTO succession_selection VALUES (?,?,?) ON CONFLICT(slot) DO UPDATE SET plan=excluded.plan,generation=excluded.generation",(b["slot"],plan,gen+1))
            db.execute("INSERT INTO succession_history VALUES (?,?,?)",(b["slot"],gen+1,plan))
            self.k.event(db,p,"succession.selected",{"plan":plan,"slot":b["slot"],"generation":gen+1})
            return {"plan":plan,"generation":gen+1,"deployment_authorized":False}
    def inspect(self,slot,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            r=db.execute("SELECT s.plan,s.generation,p.body FROM succession_selection s JOIN succession_plan p ON s.plan=p.id WHERE s.slot=?",(slot,)).fetchone()
            if not r:raise Missing("selection absent")
            b=json.loads(r["body"])
            if digest(b)!=r["plan"] or b["slot"]!=slot:raise Conflict("selection integrity")
            try:self._qualify(db,b);usable=True
            except (Conflict,Missing):usable=False
            return {"plan":r["plan"],"generation":r["generation"],**b,"usable":usable,"deployment_authorized":False}
