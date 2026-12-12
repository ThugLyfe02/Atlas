"""Local crash-consistent backup/restore verification and external HMAC audit anchors.
A trusted host must keep backups and signing keys outside the agent workspace.
"""
import hashlib
import hmac
import json
import os
import sqlite3
from pathlib import Path
from .core import canonical, digest, Forbidden, Conflict
from .lab import verified_events

def anchor(k,key,actor):
    if actor!="operator": raise Forbidden("operator only")
    if not isinstance(key,bytes) or len(key)<32: raise ValueError("32-byte key required")
    with k.tx() as db:
        head="0"*64; seq=0; count=0
        for row,_ in verified_events(db): head=row["hash"]; seq=row["seq"]; count+=1
        body={"seq":seq,"count":count,"head":head}
        return {"body":body,"mac":hmac.new(key,canonical(body).encode(),hashlib.sha256).hexdigest()}

def verify_anchor(k,receipt,key):
    if not isinstance(key,bytes) or len(key)<32: raise ValueError("32-byte key required")
    body=receipt["body"]; expected=hmac.new(key,canonical(body).encode(),hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,receipt["mac"]): raise Conflict("anchor authentication failed")
    with k.tx() as db:
        count=0; found=body=={"seq":0,"count":0,"head":"0"*64}
        for row,_ in verified_events(db):
            count+=1
            if row["seq"]==body["seq"]: found=row["hash"]==body["head"] and count==body["count"]
        if not found: raise Conflict("anchored prefix missing or changed")
    return True

def backup(k,destination,actor):
    if actor!="operator": raise Forbidden("operator only")
    dest=Path(destination)
    if dest.resolve()==Path(k.path).resolve(): raise ValueError("destination is source")
    # Exclusive create, no overwrite; on failure remove only our new file.
    fd=os.open(dest,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600); os.close(fd)
    try:
        from contextlib import closing
        with closing(sqlite3.connect(k.path)) as source, closing(sqlite3.connect(dest)) as target:
            source.backup(target)
            target.row_factory=sqlite3.Row
            if target.execute("PRAGMA integrity_check").fetchone()[0]!="ok": raise Conflict("backup integrity failed")
            if target.execute("PRAGMA foreign_key_check").fetchone(): raise Conflict("foreign key check failed")
            count=0; head="0"*64
            for row,_ in verified_events(target): count+=1; head=row["hash"]
        with dest.open("rb") as file:
            sha=hashlib.file_digest(file,"sha256").hexdigest()
        return {"sha256":sha,"events":count,"journal_head":head,"restored":False}
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
