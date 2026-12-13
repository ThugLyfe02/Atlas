"""Host-only tenant-specific authenticated backup rehearsal.

Backups contain private workspace data and must remain in trusted private storage.
The HMAC key is supplied by the host, never persisted or exposed by the gateway.
"""
import hashlib
import hmac
import secrets
import shutil
import tempfile
from pathlib import Path
from .core import Kernel,canonical,Conflict,Forbidden,Missing
from .continuity import anchor,backup,verify_anchor

class TenantCheckpoint:
    def __init__(self,vault,root):
        self.vault=vault;self.root=Path(root)
        if not self.root.is_absolute():raise ValueError("absolute backup root")
        self.root.mkdir(mode=0o700,parents=True,exist_ok=True)
        vault._private_dir(self.root)
        a=self.root.resolve();b=vault.root.resolve()
        if a==b or a in b.parents or b in a.parents:raise Forbidden("separate backup root required")
    def _mac(self,key,body):
        if not isinstance(key,bytes) or len(key)<32:raise ValueError("trusted tenant key required")
        return hmac.new(key,canonical(body).encode(),hashlib.sha256).hexdigest()
    def create(self,tenant,key,actor):
        if actor!="operator":raise Forbidden("host operator only")
        self._mac(key,{})
        with self.vault.registry.tx() as db:
            self.vault.install(db)
            from .tenant_recovery_policy import TenantRecoveryPolicy
            TenantRecoveryPolicy(self.vault).guard_plaintext(db,tenant)
            row=db.execute("SELECT * FROM tenant_registry WHERE id=?",(tenant,)).fetchone()
            if not row:raise Missing("tenant absent")
            k=self.vault._row_workspace(row);self.vault._private_dir(self.root)
            name=secrets.token_hex(24)+".sqlite";path=self.root/name
            ack=anchor(k,key,"operator");r=backup(k,path,"operator")
            if r["journal_head"]!=ack["body"]["head"] or r["events"]!=ack["body"]["count"]:
                path.unlink(missing_ok=True);raise Conflict("backup changed during snapshot")
            body={"tenant":tenant,"directory":row["directory"],"file":name,"sha256":r["sha256"],"anchor":ack}
            self.vault.registry.event(db,actor,"tenant.checkpoint_created",{"tenant":tenant,"sha256":r["sha256"]})
            return {"body":body,"mac":self._mac(key,body)}
    def rehearse(self,tenant,receipt,key,actor):
        if actor!="operator":raise Forbidden("host operator only")
        if not isinstance(receipt,dict) or set(receipt)!={"body","mac"} or not isinstance(receipt["mac"],str):raise ValueError("receipt")
        b=receipt["body"]
        if not isinstance(b,dict) or set(b)!={"tenant","directory","file","sha256","anchor"}:raise ValueError("receipt body")
        if not hmac.compare_digest(self._mac(key,b),receipt["mac"]) or b["tenant"]!=tenant:raise Conflict("tenant checkpoint authentication")
        name=b["file"]
        if not isinstance(name,str) or len(name)!=55 or not name.endswith(".sqlite") or any(x not in "0123456789abcdef" for x in name[:-7]):raise Conflict("backup identity")
        with self.vault.registry.tx() as db:
            self.vault.install(db)
            from .tenant_recovery_policy import TenantRecoveryPolicy
            TenantRecoveryPolicy(self.vault).guard_plaintext(db,tenant)
            row=db.execute("SELECT directory FROM tenant_registry WHERE id=?",(tenant,)).fetchone()
            if not row or row[0]!=b["directory"]:raise Conflict("tenant registry binding")
            self.vault._private_dir(self.root)
            path=self.root/name;self.vault._private_file(path)
            with tempfile.TemporaryDirectory(prefix="atlas-tenant-rehearsal-") as d:
                copy=Path(d)/"workspace.sqlite";shutil.copyfile(path,copy)
                with copy.open("rb") as f:
                    if hashlib.file_digest(f,"sha256").hexdigest()!=b["sha256"]:raise Conflict("checkpoint file integrity")
                recovered=Kernel(copy,clock=self.vault.clock)
                if not verify_anchor(recovered,b["anchor"],key):raise Conflict("checkpoint anchor")
                if not recovered.audit()["valid"]:raise Conflict("checkpoint journal")
                with recovered.tx() as rdb:
                    if rdb.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or rdb.execute("PRAGMA foreign_key_check").fetchone():raise Conflict("checkpoint database integrity")
            return {"tenant":tenant,"verified":True,"live_restored":False,"scope":"authenticated isolated SQLite rehearsal; no encryption or distributed recovery claim"}
