"""Opt-in, irreversible per-mission enforcement of scoped handoff receipts.

This guards kernel completion, not external network access. Trusted adapters
must still enforce request identity and provider-side idempotency.
"""
import json
from .core import digest,Conflict,Forbidden,Missing
from .handoff import Handoff

class EffectPolicy:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS effect_policy(mission TEXT PRIMARY KEY REFERENCES mission(id))")
    def enable(self,mission,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            if not db.execute("SELECT 1 FROM mission WHERE id=?",(mission,)).fetchone():raise Missing("mission absent")
            if self.enabled(db,mission):return {"enabled":True}
            if db.execute("SELECT 1 FROM task WHERE mission=? AND attempt>0",(mission,)).fetchone():raise Conflict("configure before claims")
            db.execute("INSERT INTO effect_policy VALUES (?)",(mission,))
            self.k.event(db,actor,"effect.enforcement_enabled",{"mission":mission})
            return {"enabled":True}
    def enabled(self,db,mission):
        self.install(db)
        return bool(db.execute("SELECT 1 FROM effect_policy WHERE mission=?",(mission,)).fetchone())
    def guard_claim(self,db,mission,spec,principal):
        if not self.enabled(db,mission) or spec["effect"]=="read":return True
        return principal is not None and spec.get("verify") is True
    def guard_completion(self,db,task,principal):
        spec=json.loads(task["spec"])
        if spec["effect"]=="read" or not self.enabled(db,task["mission"]):return
        if principal is None or spec.get("verify") is not True:raise Forbidden("scoped verified effect required")
        from .adapter_gateway import AdapterGateway
        AdapterGateway(self.k).guard(db,task["mission"],principal,task["backend"])
        Handoff(self.k).install(db)
        row=db.execute("SELECT h.id,h.body,r.body AS receipt,r.hash FROM effect_handoff h JOIN effect_receipt r ON h.id=r.id WHERE h.mission=? AND h.task=?",(task["mission"],task["id"])).fetchone()
        if not row:raise Conflict("durable provider observation required")
        b=json.loads(row["body"]);r=json.loads(row["receipt"])
        if digest(b)!=row["id"] or digest(r)!=row["hash"] or r["handoff"]!=row["id"]:raise Conflict("handoff receipt integrity")
        if (b["mission"],b["task"],b["attempt"],b["spec_hash"],b["principal"],b["effect"],b["target"])!=(task["mission"],task["id"],task["attempt"],task["hash"],principal,spec["effect"],spec["target"]):raise Conflict("handoff binding mismatch")
