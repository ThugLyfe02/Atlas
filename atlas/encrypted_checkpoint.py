"""Host-only AES-256-GCM encrypted tenant checkpoint and isolated rehearsal.

Requires the optional cryptography package. No unauthenticated plaintext fallback.
The trusted host supplies a tenant root key from external custody.
"""
import hashlib
import json
import os
import re
import secrets
import tempfile
from pathlib import Path
from .core import Kernel,canonical,Conflict,Forbidden,Missing
from .continuity import anchor,backup,verify_anchor
from .tenant_checkpoint import TenantCheckpoint

MAX_BYTES=64*1024*1024
FORMAT="atlas.tenant.checkpoint.v1"

def keys(root_key,salt,tenant,directory):
    if not isinstance(root_key,bytes) or len(root_key)!=32:raise ValueError("256-bit tenant root key required")
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    from cryptography.hazmat.primitives import hashes
    context=canonical([FORMAT,tenant,directory]).encode()
    material=HKDF(algorithm=hashes.SHA256(),length=64,salt=salt,info=context).derive(root_key)
    return material[:32],material[32:]

def read_bounded(path,limit):
    with path.open("rb") as f:
        data=f.read(limit+1)
    if len(data)>limit:raise Conflict("checkpoint size bound")
    return data

class EncryptedCheckpoint(TenantCheckpoint):
    def create(self,tenant,key,actor):
        if actor!="operator":raise Forbidden("host operator only")
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        with self.vault.registry.tx() as db:
            self.vault.install(db)
            row=db.execute("SELECT * FROM tenant_registry WHERE id=?",(tenant,)).fetchone()
            if not row:raise Missing("tenant absent")
            k=self.vault._row_workspace(row);self.vault._private_dir(self.root)
            salt=secrets.token_bytes(32);nonce=secrets.token_bytes(12)
            enc,mac=keys(key,salt,tenant,row["directory"])
            name=secrets.token_hex(24)+".enc";path=self.root/name
            with tempfile.TemporaryDirectory(prefix="atlas-encrypted-checkpoint-") as d:
                plain=Path(d)/"workspace.sqlite"
                ack=anchor(k,mac,"operator")
                with k.tx() as wdb:
                    size=wdb.execute("PRAGMA page_count").fetchone()[0]*wdb.execute("PRAGMA page_size").fetchone()[0]
                    if size>MAX_BYTES:raise Conflict("checkpoint database size bound")
                r=backup(k,plain,"operator")
                if r["journal_head"]!=ack["body"]["head"] or r["events"]!=ack["body"]["count"]:raise Conflict("backup changed during snapshot")
                data=read_bounded(plain,MAX_BYTES)
                header={"format":FORMAT,"tenant":tenant,"directory":row["directory"],"file":name,"salt":salt.hex(),"nonce":nonce.hex(),"anchor":ack,"plain_sha256":hashlib.sha256(data).hexdigest()}
                cipher=AESGCM(enc).encrypt(nonce,data,canonical(header).encode())
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            try:
                with os.fdopen(fd,"wb") as f:
                    f.write(cipher);f.flush();os.fsync(f.fileno())
                self.vault.registry.event(db,actor,"tenant.encrypted_checkpoint",{"tenant":tenant,"cipher_sha256":hashlib.sha256(cipher).hexdigest()})
            except BaseException:
                path.unlink(missing_ok=True);raise
            return {"header":header,"cipher_sha256":hashlib.sha256(cipher).hexdigest()}
    def rehearse(self,tenant,receipt,key,actor):
        if actor!="operator":raise Forbidden("host operator only")
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.exceptions import InvalidTag
        if not isinstance(receipt,dict) or set(receipt)!={"header","cipher_sha256"}:raise ValueError("receipt schema")
        h=receipt["header"]
        if not isinstance(h,dict) or set(h)!={"format","tenant","directory","file","salt","nonce","anchor","plain_sha256"} or h["format"]!=FORMAT or h["tenant"]!=tenant:raise Conflict("tenant checkpoint binding")
        if not isinstance(h["file"],str) or not re.fullmatch(r"[0-9a-f]{48}\.enc",h["file"]):raise Conflict("file identity")
        if not isinstance(h["salt"],str) or not re.fullmatch("[0-9a-f]{64}",h["salt"]) or not isinstance(h["nonce"],str) or not re.fullmatch("[0-9a-f]{24}",h["nonce"]):raise ValueError("encryption parameters")
        with self.vault.registry.tx() as db:
            self.vault.install(db)
            row=db.execute("SELECT directory FROM tenant_registry WHERE id=?",(tenant,)).fetchone()
            if not row or row[0]!=h["directory"]:raise Conflict("tenant registry binding")
            enc,mac=keys(key,bytes.fromhex(h["salt"]),tenant,row[0])
            self.vault._private_dir(self.root)
            path=self.root/h["file"];self.vault._private_file(path)
            cipher=read_bounded(path,MAX_BYTES+16)
            if hashlib.sha256(cipher).hexdigest()!=receipt["cipher_sha256"]:raise Conflict("ciphertext fingerprint mismatch")
            try:data=AESGCM(enc).decrypt(bytes.fromhex(h["nonce"]),cipher,canonical(h).encode())
            except InvalidTag as exc:raise Conflict("checkpoint authentication failed") from exc
            if len(data)>MAX_BYTES or hashlib.sha256(data).hexdigest()!=h["plain_sha256"]:raise Conflict("plaintext fingerprint mismatch")
            with tempfile.TemporaryDirectory(prefix="atlas-encrypted-rehearsal-") as d:
                copy=Path(d)/"workspace.sqlite"
                fd=os.open(copy,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,"wb") as f:f.write(data)
                recovered=Kernel(copy,clock=self.vault.clock)
                if not verify_anchor(recovered,h["anchor"],mac) or not recovered.audit()["valid"]:raise Conflict("journal integrity")
                with recovered.tx() as rdb:
                    if rdb.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or rdb.execute("PRAGMA foreign_key_check").fetchone():raise Conflict("database integrity")
            # Record only successful, authenticated rehearsals; bind to exact ciphertext.
            self.vault.registry.event(db,actor,"tenant.encrypted_rehearsed",{"tenant":tenant,"cipher_sha256":receipt["cipher_sha256"]})
            return {"tenant":tenant,"verified":True,"encrypted":True,"live_restored":False}
