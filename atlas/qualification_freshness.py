"""Monotonic receipt-age policy based on verified historical journal timestamps."""
import math
from .core import Conflict,Forbidden
from .governance import Governance
from .lab import verified_events

KINDS={"competence":"competence.measured","composition":"compiled.qualified"}
class QualificationFreshness:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS qualification_age(kind TEXT PRIMARY KEY,max_seconds INTEGER NOT NULL)")
    def configure(self,token,kind,max_seconds):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security required")
        if kind not in KINDS or type(max_seconds) is not int or not 60<=max_seconds<=31536000:raise ValueError("age policy bounds")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            old=db.execute("SELECT max_seconds FROM qualification_age WHERE kind=?",(kind,)).fetchone()
            if old and max_seconds>old[0]:raise Conflict("age policy cannot weaken")
            if not old or old[0]!=max_seconds:
                db.execute("INSERT INTO qualification_age VALUES (?,?) ON CONFLICT(kind) DO UPDATE SET max_seconds=excluded.max_seconds",(kind,max_seconds))
                self.k.event(db,p,"qualification.age_configured",{"kind":kind,"max_seconds":max_seconds})
            return {"kind":kind,"max_seconds":max_seconds}
    def guard(self,db,kind,receipt):
        if kind not in KINDS:raise ValueError("qualification kind")
        self.install(db)
        r=db.execute("SELECT max_seconds FROM qualification_age WHERE kind=?",(kind,)).fetchone()
        if not r:return None
        stamps=[]
        for row,p in verified_events(db):
            if row["kind"]==KINDS[kind] and p.get("id")==receipt:stamps.append(row["ts"])
        if len(stamps)!=1:raise Conflict("unique qualification provenance required")
        now=self.k.clock();issued=stamps[0]
        if not math.isfinite(now) or not math.isfinite(issued) or now<issued or now>=issued+r[0]:raise Conflict("qualification expired or clock invalid")
        return {"issued":issued,"expires":issued+r[0]}
