"""Private evaluator-side overlap ledger using a stable secret HMAC namespace.
No raw inputs, labels or audit secret are exported to the control plane.
This is exact and normalized overlap detection, not semantic equivalence.
"""
import hashlib
import hmac
import sqlite3
import unicodedata
from .core import canonical,digest,Conflict
from .sealed_evaluation import commitment,hex64

def tags(cases,secret):
    if not isinstance(secret,bytes) or len(secret)!=32:raise ValueError("32-byte audit secret required")
    out=set()
    for c in cases:
        raw=c["input"]
        normalized=" ".join(unicodedata.normalize("NFKC",raw).casefold().split())
        for kind,value in (("exact",raw),("normalized",normalized)):
            out.add(hmac.new(secret,canonical([kind,value]).encode(),hashlib.sha256).hexdigest())
    return sorted(out)

class PrivateCohortLedger:
    def __init__(self,path,secret):
        if not isinstance(secret,bytes) or len(secret)!=32:raise ValueError("32-byte audit secret required")
        self.path=str(path);self.secret=secret
    def reserve(self,cases,salt):
        cohort=commitment(cases,salt);fingerprints=tags(cases,self.secret)
        db=sqlite3.connect(self.path,timeout=30,isolation_level=None)
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS audit_namespace(id TEXT PRIMARY KEY)")
            db.execute("CREATE TABLE IF NOT EXISTS audit_cohort(id TEXT PRIMARY KEY)")
            db.execute("CREATE TABLE IF NOT EXISTS audit_tag(id TEXT PRIMARY KEY,cohort TEXT NOT NULL)")
            namespace=hmac.new(self.secret,b"atlas-private-cohort-audit-v1",hashlib.sha256).hexdigest()
            old=db.execute("SELECT id FROM audit_namespace").fetchone()
            if old and old[0]!=namespace:raise Conflict("audit namespace changed")
            db.execute("INSERT OR IGNORE INTO audit_namespace VALUES (?)",(namespace,))
            if db.execute("SELECT 1 FROM audit_cohort WHERE id=?",(cohort,)).fetchone():raise Conflict("cohort already reserved")
            if any(db.execute("SELECT 1 FROM audit_tag WHERE id=?",(x,)).fetchone() for x in fingerprints):raise Conflict("private cohort overlap")
            db.execute("INSERT INTO audit_cohort VALUES (?)",(cohort,))
            db.executemany("INSERT INTO audit_tag VALUES (?,?)",[(x,cohort) for x in fingerprints])
            db.commit()
            return {"commitment":cohort,"namespace":namespace,"fingerprint_count":len(fingerprints),"scope":"private exact and normalized input overlap"}
        except BaseException:
            if db.in_transaction:db.rollback()
            raise
        finally:db.close()
