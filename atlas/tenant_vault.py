"""Trusted-host tenant gateway with distinct SQLite files and credential namespaces.

Not an OS sandbox. The root must be private to the trusted service account.
No client-supplied file paths, SQL, arbitrary operator dispatch, or external effects.
"""
import os
import secrets
import stat
from pathlib import Path
from .core import Kernel,digest,identifier,normalize,Forbidden,Conflict,Missing
from .cortex import Cortex
from .identity import Identities
from .tenant_quota import TenantQuota,DEFAULTS

class TenantVault:
    def __init__(self,root,clock=None):
        root=Path(root)
        if not root.is_absolute():raise ValueError("trusted absolute root required")
        root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self._private_dir(root)
        self.root=root
        path=root/"registry.sqlite"
        self._private_file(path,create=True)
        self.registry=Kernel(path,**({"clock":clock} if clock else {}))
        self.clock=self.registry.clock
    @staticmethod
    def _private_dir(path):
        s=path.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.geteuid() or s.st_mode&0o077:raise Forbidden("private trusted directory required")
    @staticmethod
    def _private_file(path,create=False):
        if create:
            try:
                fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
                os.close(fd)
            except FileExistsError:pass
        s=path.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.geteuid() or s.st_mode&0o077 or s.st_nlink!=1:raise Forbidden("private trusted file required")
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS tenant_registry(id TEXT PRIMARY KEY, directory TEXT UNIQUE NOT NULL, token_hash TEXT UNIQUE NOT NULL, expires REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0)")
    def create(self,tenant,ttl,actor,limits=None):
        if actor!="operator":raise Forbidden("host operator only")
        identifier(tenant)
        if type(ttl) is not int or not 60<=ttl<=86400:raise ValueError("tenant TTL")
        token="atlas_t_"+secrets.token_urlsafe(32)
        with self.registry.tx() as db:
            self.install(db)
            if db.execute("SELECT 1 FROM tenant_registry WHERE id=?",(tenant,)).fetchone():raise Conflict("tenant already registered")
            # Random directories avoid deriving filesystem paths from user input.
            directory=secrets.token_hex(24)
            folder=self.root/directory;folder.mkdir(mode=0o700)
            path=folder/"workspace.sqlite";self._private_file(path,create=True)
            TenantQuota(Kernel(path,clock=self.clock)).configure(DEFAULTS if limits is None else limits,actor)
            db.execute("INSERT INTO tenant_registry VALUES (?,?,?,?,0)",(tenant,directory,digest(token),self.clock()+ttl))
            self.registry.event(db,actor,"tenant.created",{"tenant":tenant})
            return token
    def _workspace(self,db,token):
        self.install(db)
        if not isinstance(token,str) or not token.startswith("atlas_t_"):raise Forbidden("tenant credential required")
        row=db.execute("SELECT * FROM tenant_registry WHERE token_hash=?",(digest(token),)).fetchone()
        if not row or row["revoked"] or row["expires"]<=self.clock():raise Forbidden("tenant credential unavailable")
        return self._row_workspace(row)
    def _row_workspace(self,row):
        directory=row["directory"]
        if len(directory)!=48 or any(c not in "0123456789abcdef" for c in directory):raise Conflict("tenant directory integrity")
        self._private_dir(self.root)
        folder=self.root/directory;self._private_dir(folder)
        path=folder/"workspace.sqlite";self._private_file(path)
        return Kernel(path,clock=self.clock)
    def configure_quota(self,tenant,limits,actor):
        if actor!="operator":raise Forbidden("host operator only")
        with self.registry.tx() as db:
            self.install(db)
            row=db.execute("SELECT * FROM tenant_registry WHERE id=?",(tenant,)).fetchone()
            if not row or row["revoked"]:raise Missing("active tenant absent")
            return TenantQuota(self._row_workspace(row)).configure(limits,actor)
    def revoke(self,tenant,actor):
        if actor!="operator":raise Forbidden("host operator only")
        with self.registry.tx() as db:
            self.install(db)
            row=db.execute("SELECT revoked FROM tenant_registry WHERE id=?",(tenant,)).fetchone()
            if not row:raise Missing("tenant absent")
            if not row[0]:
                db.execute("UPDATE tenant_registry SET revoked=1 WHERE id=?",(tenant,))
                self.registry.event(db,actor,"tenant.revoked",{"tenant":tenant})
            return {"revoked":True}
    def dispatch(self,token,operation,args):
        if not isinstance(args,dict):raise ValueError("arguments")
        # Hold registry transaction through the bounded operation so revocation
        # and credential admission cannot race within this gateway.
        with self.registry.tx() as db:
            k=self._workspace(db,token);quota=TenantQuota(k)
            quota.status()
            if operation=="quota_status" and not args:return quota.status()
            if operation=="submit" and set(args)=={"spec","idem"}:
                spec=normalize(args["spec"])
                if any(t["effect"]!="read" or t.get("local_inference") for t in spec["tasks"]):raise Forbidden("tenant gateway read-only workloads")
                return quota.submit(spec,args["idem"])
            if operation=="missions" and not args:return k.missions()
            if operation=="evidence_add" and set(args)=={"claim","source","parents","ttl_seconds"}:
                quota.require_capacity("evidence")
                return Cortex(k).add(**args,actor="operator")
            if operation=="evidence_status" and set(args)=={"node"}:return Cortex(k).status(args["node"],"operator")
            if operation=="worker_issue" and set(args)=={"principal","backend","mission","ttl"}:
                quota.require_capacity("workers")
                return Identities(k).issue(**args,actor="operator")
            if operation=="worker_dispatch" and set(args)=={"worker","operation","arguments"}:
                if args["operation"] not in ("claim_task","renew_lease","complete_task"):raise Forbidden("tenant worker operation denied")
                if args["operation"]=="claim_task" and isinstance(args["arguments"],dict) and args["arguments"].get("local_inference"):raise Forbidden("local inference not exposed")
                return Identities(k).dispatch(args["worker"],args["operation"],args["arguments"])
            raise Forbidden("tenant operation denied")
