"""Credential-bound adapter admission at the canonical effect reservation boundary.

No network transport is supplied. A trusted host attests the installed artifact;
the gateway checks registered metadata, not the running binary.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .adapter_registry import AdapterRegistry,GATES
from .effect_policy import EffectPolicy

class AdapterGateway:
    def __init__(self,k):self.k=k
    def install(self,db):
        AdapterRegistry(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS adapter_binding(mission TEXT PRIMARY KEY REFERENCES mission(id),body TEXT NOT NULL,hash TEXT NOT NULL)")
    def qualify(self,db,manifest,qualification):
        self.install(db)
        bodies=[]
        for table,key in (("adapter_manifest",manifest),("adapter_qualification",qualification)):
            row=db.execute("SELECT body FROM "+table+" WHERE id=?",(key,)).fetchone()
            if not row:raise Missing("adapter record absent")
            b=json.loads(row[0])
            if digest(b)!=key:raise Conflict("adapter integrity")
            bodies.append(b)
        m,q=bodies
        if q["manifest"]!=manifest or q["reviewer"]==m["author"] or set(q["gates"])!=set(GATES) or not all(v is True for v in q["gates"].values()):raise Conflict("adapter qualification failed")
        if db.execute("SELECT 1 FROM adapter_revoked WHERE id=?",(manifest,)).fetchone():raise Conflict("adapter revoked")
        return m
    def bind(self,mission,manifest,qualification,principal,actor):
        if actor!="operator":raise Forbidden("operator only")
        from .identity import Identities
        with self.k.tx() as db:
            self.install(db);m=self.qualify(db,manifest,qualification)
            ids=Identities(self.k);ids.install(db)
            row=db.execute("SELECT backend FROM workload_identity WHERE id=?",(principal,)).fetchone()
            if not row:raise Missing("workload absent")
            ids.check(db,principal,row["backend"],mission)
            if not EffectPolicy(self.k).enabled(db,mission):raise Conflict("strict effect policy required")
            if db.execute("SELECT 1 FROM task WHERE mission=? AND attempt>0",(mission,)).fetchone():raise Conflict("bind before claims")
            body=dict(mission=mission,manifest=manifest,qualification=qualification,principal=principal,backend=row["backend"],artifact=m["artifact"])
            h=digest(body)
            old=db.execute("SELECT hash FROM adapter_binding WHERE mission=?",(mission,)).fetchone()
            if old and old[0]!=h:raise Conflict("adapter binding immutable")
            if not old:
                db.execute("INSERT INTO adapter_binding VALUES (?,?,?)",(mission,canonical(body),h))
                self.k.event(db,actor,"adapter.bound",{"mission":mission,"hash":h})
            return {"id":h,**body,"live_transport_verified":False}
    def guard(self,db,mission,principal,backend):
        self.install(db)
        row=db.execute("SELECT body,hash FROM adapter_binding WHERE mission=?",(mission,)).fetchone()
        if not row:return
        b=json.loads(row["body"])
        if digest(b)!=row["hash"] or b["mission"]!=mission:raise Conflict("adapter binding integrity")
        if b["principal"]!=principal or b["backend"]!=backend:raise Forbidden("adapter identity mismatch")
        m=self.qualify(db,b["manifest"],b["qualification"])
        if m["artifact"]!=b["artifact"]:raise Conflict("adapter artifact changed")
