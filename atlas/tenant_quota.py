"""Immutable tenant lifetime resource ceilings, enforced inside the gateway.

Attempt and parallel limits are also enforced by the canonical kernel.
These are logical resource limits, not CPU, memory, network or disk quotas.
"""
from .core import Conflict,Forbidden,require_text,normalize
from .workspace_budget import WorkspaceBudget
from .identity import Identities
from .cortex import Cortex

DEFAULTS={"missions":1000,"tasks":10000,"evidence":1000,"workers":1000,"attempts":10000,"parallel":4}
MAXIMUM={"missions":10000,"tasks":100000,"evidence":10000,"workers":10000,"attempts":1000000,"parallel":32}
class TenantQuota:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS tenant_quota(slot INTEGER PRIMARY KEY CHECK(slot=1),missions INTEGER NOT NULL,tasks INTEGER NOT NULL,evidence INTEGER NOT NULL,workers INTEGER NOT NULL,attempts INTEGER NOT NULL,parallel INTEGER NOT NULL)")
    def counts(self,db):
        Cortex(self.k).install(db);Identities(self.k).install(db)
        return {key:db.execute("SELECT count(*) FROM "+table).fetchone()[0] for key,table in (("missions","mission"),("tasks","task"),("evidence","cortex_node"),("workers","workload_identity"))}
    def configure(self,limits,actor):
        if actor!="operator":raise Forbidden("host operator only")
        if not isinstance(limits,dict) or set(limits)!=set(DEFAULTS) or any(type(v) is not int or not 1<=v<=MAXIMUM[k] for k,v in limits.items()):raise ValueError("quota bounds")
        with self.k.tx() as db:
            self.install(db);w=WorkspaceBudget(self.k);w.install(db)
            old=db.execute("SELECT * FROM tenant_quota WHERE slot=1").fetchone()
            if old:
                if any(old[k]!=v for k,v in limits.items()):raise Conflict("quota immutable")
                return self.snapshot(db)
            counts=self.counts(db)
            used=db.execute("SELECT coalesce(sum(attempt),0) FROM task").fetchone()[0]
            active=db.execute("SELECT count(*) FROM task WHERE status='running'").fetchone()[0]
            if any(counts[k]>limits[k] for k in counts) or used>limits["attempts"] or active:raise Conflict("drain work and choose sufficient migration limits")
            existing=db.execute("SELECT * FROM workspace_budget WHERE slot=1").fetchone()
            if existing:
                if (existing["cap"],existing["parallel"])!=(limits["attempts"],limits["parallel"]) or existing["used"]<used:raise Conflict("existing workspace budget incompatible")
            else:
                db.execute("INSERT INTO workspace_budget VALUES (1,?,?,?)",(limits["attempts"],limits["parallel"],used))
                self.k.event(db,actor,"workspace_budget.configured",{"cap":limits["attempts"],"parallel":limits["parallel"],"historical_used":used})
            fields=list(DEFAULTS)
            db.execute("INSERT INTO tenant_quota VALUES (1,?,?,?,?,?,?)",tuple(limits[k] for k in fields))
            self.k.event(db,actor,"tenant.quota_configured",{"limits":limits})
            return self.snapshot(db)
    def snapshot(self,db):
        self.install(db)
        row=db.execute("SELECT * FROM tenant_quota WHERE slot=1").fetchone()
        if not row:raise Conflict("tenant quota must be provisioned by host")
        budget=WorkspaceBudget(self.k).snapshot(db)
        if not budget["configured"] or budget["cap"]!=row["attempts"] or budget["parallel"]!=row["parallel"]:raise Conflict("tenant budget mismatch")
        return {"limits":{k:row[k] for k in DEFAULTS},"counts":{**self.counts(db),"attempts":budget["used"],"parallel":budget["active"]},"scope":"logical lifetime resource ceilings"}
    def submit(self,spec,idem):
        spec=normalize(spec);idem=require_text(idem,"idempotency key",128)
        with self.k.tx() as db:
            s=self.snapshot(db)
            if not db.execute("SELECT 1 FROM mission WHERE idem=?",(idem,)).fetchone():
                if s["counts"]["missions"]>=s["limits"]["missions"] or s["counts"]["tasks"]+len(spec["tasks"])>s["limits"]["tasks"]:raise Conflict("tenant submission quota exhausted")
            return self.k._submit(db,spec,idem,"tenant")
    def require_capacity(self,kind):
        if kind not in ("evidence","workers"):raise ValueError("quota kind")
        with self.k.tx() as db:
            s=self.snapshot(db)
            if s["counts"][kind]>=s["limits"][kind]:raise Conflict("tenant quota exhausted")
    def status(self):
        with self.k.tx() as db:return self.snapshot(db)
