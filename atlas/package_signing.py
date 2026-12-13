"""Optional monotonic Ed25519 package admission policy.

Signing keys remain outside ATLAS. A security credential registers a public key
for a specific release principal. A signature binds the exact immutable package.
"""
import json
import tempfile
from pathlib import Path
from .core import canonical,digest,identifier,Conflict,Forbidden,Missing
from .governance import Governance
from .sealed_evaluation import openssl,verify

def fingerprint(public):
    if not isinstance(public,str) or len(public)>512 or not public.startswith("-----BEGIN PUBLIC KEY-----"):raise ValueError("public key required")
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"public";path.write_text(public)
        der=openssl(["pkey","-pubin","-in",str(path),"-outform","DER"])
    if len(der)!=44 or der[:12]!=bytes.fromhex("302a300506032b6570032100"):raise ValueError("Ed25519 key required")
    return digest(der.hex())

def statement(package,publisher,key):
    return {"domain":"atlas.package.release.v1","package":package,"publisher":publisher,"key":key}

class PackageSigning:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS package_signing_policy(slot INTEGER PRIMARY KEY CHECK(slot=1))")
        db.execute("CREATE TABLE IF NOT EXISTS package_signing_key(id TEXT PRIMARY KEY,body TEXT NOT NULL,hash TEXT NOT NULL,revoked INTEGER NOT NULL DEFAULT 0)")
        db.execute("CREATE TABLE IF NOT EXISTS package_signature(package TEXT PRIMARY KEY,body TEXT NOT NULL,hash TEXT NOT NULL)")
    def register(self,token,publisher,public):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security required")
        identifier(publisher);key=fingerprint(public)
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            row=db.execute("SELECT role,revoked FROM governance_identity WHERE id=?",(publisher,)).fetchone()
            if not row or row["role"]!="release" or row["revoked"] or publisher==p:raise Forbidden("separate release principal required")
            body={"key":key,"publisher":publisher,"public":public,"registrar":p}
            if db.execute("SELECT 1 FROM package_signing_key WHERE id=?",(key,)).fetchone():raise Conflict("key already registered")
            db.execute("INSERT INTO package_signing_key VALUES (?,?,?,0)",(key,canonical(body),digest(body)))
            self.k.event(db,p,"package.key_registered",{"key":key,"publisher":publisher})
            return key
    def key(self,db,key,publisher):
        row=db.execute("SELECT * FROM package_signing_key WHERE id=?",(key,)).fetchone()
        if not row or row["revoked"]:raise Conflict("signing key unavailable")
        b=json.loads(row["body"])
        if digest(b)!=row["hash"] or b["key"]!=key or b["publisher"]!=publisher or b["registrar"]==publisher or fingerprint(b["public"])!=key:raise Conflict("signing key binding")
        return b
    def enable(self,token):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            if db.execute("INSERT OR IGNORE INTO package_signing_policy VALUES (1)").rowcount:self.k.event(db,p,"package.signing_required",{})
            return {"required":True}
    def attest(self,token,package,key,signature):
        from .intelligence_packages import IntelligencePackages
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="release":raise Forbidden("release required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            b=IntelligencePackages(self.k).load(db,package)
            if b["publisher"]!=p:raise Forbidden("publisher mismatch")
            pub=self.key(db,key,p)
            signed=statement(package,p,key);verify(pub["public"],signed,signature)
            body={"statement":signed,"signature":signature};h=digest(body)
            old=db.execute("SELECT hash FROM package_signature WHERE package=?",(package,)).fetchone()
            if old and old[0]!=h:raise Conflict("signature immutable; publish new version for key rotation")
            if not old:
                db.execute("INSERT INTO package_signature VALUES (?,?,?)",(package,canonical(body),h))
                self.k.event(db,p,"package.signed",{"package":package,"key":key,"receipt":h})
            return {"id":h,**body}
    def guard(self,db,package,publisher):
        self.install(db)
        row=db.execute("SELECT body,hash FROM package_signature WHERE package=?",(package,)).fetchone()
        if not row:
            if db.execute("SELECT 1 FROM package_signing_policy").fetchone():raise Conflict("signed package required")
            return None
        b=json.loads(row["body"]);s=b["statement"]
        if digest(b)!=row["hash"] or s!=statement(package,publisher,s["key"]):raise Conflict("signature binding")
        pub=self.key(db,s["key"],publisher);verify(pub["public"],s,b["signature"])
        return row["hash"]
    def revoke(self,token,key):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            if not db.execute("SELECT 1 FROM package_signing_key WHERE id=?",(key,)).fetchone():raise Missing("key absent")
            if db.execute("UPDATE package_signing_key SET revoked=1 WHERE id=? AND revoked=0",(key,)).rowcount:self.k.event(db,p,"package.key_revoked",{"key":key})
            return {"revoked":True}
