"""Monotonic encrypted recovery requirements and observed rehearsal freshness.

Host-only configuration. A historical successful rehearsal does not prove that
the backup remains available or that live recovery will meet an SLA.
"""
import math
from .core import Conflict,Forbidden,Missing
from .lab import verified_events

class TenantRecoveryPolicy:
    def __init__(self,vault):self.vault=vault
    def install(self,db):
        self.vault.install(db)
        db.execute("CREATE TABLE IF NOT EXISTS tenant_recovery_policy(tenant TEXT PRIMARY KEY REFERENCES tenant_registry(id),max_age_seconds INTEGER NOT NULL)")
    def configure(self,tenant,max_age_seconds,actor):
        if actor!="operator":raise Forbidden("host operator only")
        if type(max_age_seconds) is not int or not 60<=max_age_seconds<=31536000:raise ValueError("recovery age bounds")
        with self.vault.registry.tx() as db:
            self.install(db)
            if not db.execute("SELECT 1 FROM tenant_registry WHERE id=?",(tenant,)).fetchone():raise Missing("tenant absent")
            old=db.execute("SELECT max_age_seconds FROM tenant_recovery_policy WHERE tenant=?",(tenant,)).fetchone()
            if old and max_age_seconds>old[0]:raise Conflict("recovery policy cannot weaken")
            if not old or old[0]!=max_age_seconds:
                db.execute("INSERT INTO tenant_recovery_policy VALUES (?,?) ON CONFLICT(tenant) DO UPDATE SET max_age_seconds=excluded.max_age_seconds",(tenant,max_age_seconds))
                self.vault.registry.event(db,actor,"tenant.encrypted_recovery_required",{"tenant":tenant,"max_age_seconds":max_age_seconds})
            return {"tenant":tenant,"encrypted_required":True,"max_age_seconds":max_age_seconds}
    def guard_plaintext(self,db,tenant):
        self.install(db)
        if db.execute("SELECT 1 FROM tenant_recovery_policy WHERE tenant=?",(tenant,)).fetchone():raise Forbidden("encrypted checkpoint required")
    def status(self,tenant,actor):
        if actor!="operator":raise Forbidden("host operator only")
        with self.vault.registry.tx() as db:
            self.install(db)
            if not db.execute("SELECT 1 FROM tenant_registry WHERE id=?",(tenant,)).fetchone():raise Missing("tenant absent")
            policy=db.execute("SELECT max_age_seconds FROM tenant_recovery_policy WHERE tenant=?",(tenant,)).fetchone()
            last=None;created={}
            now=self.vault.clock()
            if not math.isfinite(now):raise Conflict("invalid host clock")
            for row,p in verified_events(db):
                if p.get("tenant")!=tenant:continue
                if row["kind"]=="tenant.encrypted_checkpoint":
                    created[p["cipher_sha256"]]=row["ts"]
                elif row["kind"]=="tenant.encrypted_rehearsed":
                    h=p["cipher_sha256"];ts=row["ts"]
                    if h not in created or not created[h]<=ts<=now:raise Conflict("rehearsal provenance or clock")
                    last={"cipher_sha256":h,"checkpoint_created":created[h],"rehearsed":ts}
            # A recent rehearsal of a stale backup must not meet the freshness target.
            fresh=bool(policy and last and 0<=now-last["checkpoint_created"]<policy[0] and 0<=now-last["rehearsed"]<policy[0])
            return {"tenant":tenant,"encrypted_required":bool(policy),"max_age_seconds":policy[0] if policy else None,"last_rehearsal":last,"freshness_objective_met":fresh,"current_backup_availability_proven":False,"live_recovery_proven":False}
