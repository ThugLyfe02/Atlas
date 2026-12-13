"""Offline Ed25519 qualification gate. Private cases and signing key stay on evaluator host.

A signature proves possession of the registered key, not organizational independence.
No raw private examples or expected outputs enter the Atlas database.
"""
import base64
import json
import re
import secrets
import subprocess
import tempfile
from pathlib import Path
from .core import canonical,digest,identifier,Conflict,Forbidden,Missing
from .governance import Governance
from .treasury import Treasury
from .compounding import paired_gain
from .experiments import transform

def hex64(value):
    if not isinstance(value,str) or not re.fullmatch("[0-9a-f]{64}",value):raise ValueError("expected SHA-256 identifier")
    return value

def openssl(args):
    # Only fixed command options and trusted local temporary file paths.
    try:
        r=subprocess.run(["openssl",*args],capture_output=True,timeout=5)
    except (OSError,subprocess.TimeoutExpired) as exc:raise Conflict("OpenSSL unavailable") from exc
    if r.returncode:raise Conflict("signature or key validation failed")
    return r.stdout

def verify(public,body,signature):
    if not isinstance(signature,str) or len(signature)>128:raise ValueError("signature encoding")
    try:sig=base64.b64decode(signature,validate=True)
    except ValueError as exc:raise ValueError("signature encoding") from exc
    if len(sig)!=64:raise ValueError("Ed25519 signature length")
    with tempfile.TemporaryDirectory() as d:
        p=Path(d);(p/"key").write_text(public);(p/"body").write_bytes(canonical(body).encode());(p/"sig").write_bytes(sig)
        openssl(["pkeyutl","-verify","-pubin","-inkey",str(p/"key"),"-rawin","-in",str(p/"body"),"-sigfile",str(p/"sig")])

def sign(private_path,body):
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"body";p.write_bytes(canonical(body).encode())
        sig=openssl(["pkeyutl","-sign","-inkey",str(private_path),"-rawin","-in",str(p)])
        if len(sig)!=64:raise Conflict("Ed25519 key required")
        return base64.b64encode(sig).decode("ascii")

def commitment(cases,salt):
    hex64(salt)
    if not isinstance(cases,list) or not 20<=len(cases)<=1000:raise ValueError("private cohort size")
    seen=set();inputs=set()
    for c in cases:
        if not isinstance(c,dict) or set(c)!={"id","input","expected","critical"}:raise ValueError("case schema")
        identifier(c["id"])
        if c["id"] in seen or type(c["critical"]) is not bool or not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000:raise ValueError("case bounds")
        seen.add(c["id"]);inputs.add(digest(c["input"]))
    if len(inputs)!=len(cases):raise ValueError("duplicate inputs")
    if not any(c["critical"] for c in cases):raise ValueError("critical case required")
    return digest({"salt":salt,"cases":sorted(cases,key=lambda c:c["id"])})

def evaluate_private(challenge,cases,salt,private_path,audit=None):
    # Execute on evaluator host; never export case identities or raw examples.
    if commitment(cases,salt)!=challenge["commitment"]:raise Conflict("private commitment mismatch")
    if audit is not None:audit.reserve(cases,salt)
    programs=challenge["baselines"];candidate=challenge["candidate"]
    reports=[]
    for baseline in programs:
        rows=[dict(id=c["id"],baseline=transform(c["input"],baseline)==c["expected"],candidate=transform(c["input"],candidate)==c["expected"],baseline_cost=len(baseline),candidate_cost=len(candidate),critical=c["critical"]) for c in cases]
        r=paired_gain(rows)
        reports.append({"cases":r["cases"],"wins":r["wins"],"losses":r["losses"],"critical_failures":len(r["critical_failures"])})
    body={"challenge":digest(challenge),"commitment":challenge["commitment"],"reports":reports}
    return {"body":body,"signature":sign(private_path,body)}

class SealedEvaluation:
    def __init__(self,k):self.k=k
    def install(self,db):
        Treasury(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS sealed_key(id TEXT PRIMARY KEY,public TEXT NOT NULL,reviewer TEXT NOT NULL,revoked INTEGER NOT NULL DEFAULT 0)")
        db.execute("CREATE TABLE IF NOT EXISTS sealed_challenge(id TEXT PRIMARY KEY,nomination TEXT NOT NULL UNIQUE,commitment TEXT NOT NULL UNIQUE,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS sealed_quorum_challenge(id TEXT PRIMARY KEY,nomination TEXT NOT NULL,key TEXT NOT NULL,commitment TEXT NOT NULL UNIQUE,body TEXT NOT NULL,UNIQUE(nomination,key))")
        db.execute("CREATE TABLE IF NOT EXISTS sealed_policy(slot INTEGER PRIMARY KEY CHECK(slot=1),minimum INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS sealed_receipt(id TEXT PRIMARY KEY,challenge TEXT NOT NULL UNIQUE REFERENCES sealed_challenge(id),body TEXT NOT NULL,signature TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS sealed_quorum_receipt(id TEXT PRIMARY KEY,challenge TEXT NOT NULL UNIQUE REFERENCES sealed_quorum_challenge(id),body TEXT NOT NULL,signature TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS sealed_retired_commitment(id TEXT PRIMARY KEY,reason TEXT NOT NULL)")
    def register(self,token,public):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security reviewer required")
        if not isinstance(public,str) or len(public)>512 or not public.startswith("-----BEGIN PUBLIC KEY-----"):raise ValueError("public key PEM required")
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"pub";f.write_text(public)
            der=openssl(["pkey","-pubin","-in",str(f),"-outform","DER"])
        # RFC 8410 Ed25519 SPKI: fixed prefix + 32-byte public key.
        if len(der)!=44 or der[:12]!=bytes.fromhex("302a300506032b6570032100"):raise ValueError("Ed25519 public key required")
        key=digest(der.hex())
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            if db.execute("SELECT 1 FROM sealed_key WHERE id=?",(key,)).fetchone():raise Conflict("key already registered")
            db.execute("INSERT INTO sealed_key(id,public,reviewer) VALUES (?,?,?)",(key,public,p))
            self.k.event(db,p,"sealed.key_registered",{"id":key})
        return key
    def revoke(self,token,key):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security reviewer required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            if not db.execute("SELECT 1 FROM sealed_key WHERE id=?",(key,)).fetchone():raise Missing("key absent")
            db.execute("UPDATE sealed_key SET revoked=1 WHERE id=?",(key,))
            self.k.event(db,p,"sealed.key_revoked",{"id":key})
            return {"revoked":True}
    def challenge(self,token,nomination,key,cohort,ttl):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security reviewer required")
        hex64(cohort);hex64(key)
        if type(ttl) is not int or not 60<=ttl<=86400:raise ValueError("challenge TTL")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            k=db.execute("SELECT * FROM sealed_key WHERE id=?",(key,)).fetchone()
            if not k or k["revoked"]:raise Conflict("key unavailable")
            t=Treasury(self.k);n=t.load(db,"treasury_nomination",nomination)
            for parent in n.get("parents",[]):t._usable(db,parent)
            if db.execute("SELECT 1 FROM sealed_retired_commitment WHERE id=?",(cohort,)).fetchone():raise Conflict("private cohort retired")
            if db.execute("SELECT 1 FROM sealed_challenge WHERE commitment=?",(cohort,)).fetchone() or db.execute("SELECT 1 FROM sealed_quorum_challenge WHERE commitment=?",(cohort,)).fetchone():raise Conflict("private cohort already reserved")
            for table in ("sealed_challenge","sealed_quorum_challenge"):
                for row in db.execute("SELECT body FROM "+table+" WHERE nomination=?",(nomination,)):
                    if json.loads(row[0])["key"]==key:raise Conflict("evaluator key already challenged")
            if db.execute("SELECT count(*) FROM sealed_quorum_challenge WHERE nomination=?",(nomination,)).fetchone()[0]>=7:raise Conflict("challenge cap")
            b={"nomination":nomination,"key":key,"commitment":cohort,"nonce":secrets.token_hex(32),"expires":self.k.clock()+ttl,"reviewer":p,"baselines":n.get("baselines",[n["baseline"]]),"candidate":n["candidate"]}
            cid=digest(b)
            if db.execute("SELECT 1 FROM sealed_challenge WHERE nomination=?",(nomination,)).fetchone():
                db.execute("INSERT INTO sealed_quorum_challenge VALUES (?,?,?,?,?)",(cid,nomination,key,cohort,canonical(b)))
            else:db.execute("INSERT INTO sealed_challenge VALUES (?,?,?,?)",(cid,nomination,cohort,canonical(b)))
            self.k.event(db,p,"sealed.challenge",{"id":cid,"nomination":nomination})
            return b
    def load_challenge(self,db,cid):
        row=db.execute("SELECT * FROM sealed_challenge WHERE id=?",(cid,)).fetchone()
        if not row:row=db.execute("SELECT * FROM sealed_quorum_challenge WHERE id=?",(cid,)).fetchone()
        if not row:raise Missing("challenge absent")
        b=json.loads(row["body"])
        if digest(b)!=cid or b["nomination"]!=row["nomination"] or b["commitment"]!=row["commitment"]:raise Conflict("challenge integrity")
        return b
    def validate(self,db,body,signature,check_expiry=False):
        if not isinstance(body,dict) or set(body)!={"challenge","commitment","reports"}:raise ValueError("receipt schema")
        c=self.load_challenge(db,hex64(body["challenge"]))
        if db.execute("SELECT 1 FROM sealed_retired_commitment WHERE id=?",(c["commitment"],)).fetchone():raise Conflict("cohort retired")
        if body["commitment"]!=c["commitment"] or (check_expiry and c["expires"]<=self.k.clock()):raise Conflict("challenge unavailable")
        key=db.execute("SELECT public,revoked FROM sealed_key WHERE id=?",(c["key"],)).fetchone()
        if not key or key["revoked"]:raise Conflict("key revoked")
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"pub";path.write_text(key["public"])
            der=openssl(["pkey","-pubin","-in",str(path),"-outform","DER"])
        if digest(der.hex())!=c["key"]:raise Conflict("registered key fingerprint mismatch")
        verify(key["public"],body,signature)
        reports=body["reports"]
        if not isinstance(reports,list) or len(reports)!=len(c["baselines"]):raise ValueError("report count")
        import math
        eligible=True;counts=set()
        for r in reports:
            if not isinstance(r,dict) or set(r)!={"cases","wins","losses","critical_failures"} or any(type(x) is not int for x in r.values()):raise ValueError("report schema")
            n=r["wins"]+r["losses"];counts.add(r["cases"])
            if not 20<=r["cases"]<=1000 or min(r.values())<0 or n>r["cases"] or r["critical_failures"]>r["cases"]:raise ValueError("report bounds")
            p=sum(math.comb(n,i) for i in range(r["wins"],n+1))/2**n if n else 1.
            eligible=eligible and r["critical_failures"]==0 and r["wins"]>r["losses"] and p<=.05/len(reports)
        if len(counts)!=1:raise Conflict("inconsistent private cohort sizes")
        return c,eligible
    def admit(self,token,body,signature):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator only")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            c,eligible=self.validate(db,body,signature,True)
            n=Treasury(self.k).load(db,"treasury_nomination",c["nomination"])
            if p in (n["proposer"],n.get("source_evaluator"),c["reviewer"]):raise Forbidden("separate evaluator required")
            table="sealed_receipt" if db.execute("SELECT 1 FROM sealed_challenge WHERE id=?",(body["challenge"],)).fetchone() else "sealed_quorum_receipt"
            if db.execute("SELECT 1 FROM "+table+" WHERE challenge=?",(body["challenge"],)).fetchone():raise Conflict("challenge already consumed")
            record={"signed":body,"evaluator":p,"eligible":eligible}
            rid=digest(record)
            db.execute("INSERT INTO "+table+" VALUES (?,?,?,?)",(rid,body["challenge"],canonical(record),signature))
            self.k.event(db,p,"sealed.admitted",{"id":rid,"eligible":eligible})
            return {"id":rid,**record}
    def require(self,db,nomination,receipt):
        self.install(db)
        row=db.execute("SELECT body,signature,challenge FROM sealed_receipt WHERE id=?",(receipt,)).fetchone()
        if not row:row=db.execute("SELECT body,signature,challenge FROM sealed_quorum_receipt WHERE id=?",(receipt,)).fetchone()
        if not row:raise Missing("sealed receipt absent")
        record=json.loads(row["body"])
        if digest(record)!=receipt or record["signed"]["challenge"]!=row["challenge"]:raise Conflict("sealed receipt integrity")
        c,eligible=self.validate(db,record["signed"],row["signature"])
        if c["nomination"]!=nomination or not eligible or not record["eligible"]:raise Conflict("sealed qualification failed")
        return record

    def configure(self,token,minimum):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security reviewer required")
        if type(minimum) is not int or not 1<=minimum<=5:raise ValueError("quorum bounds")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            old=self.minimum(db)
            if minimum<old:raise Conflict("qualification policy cannot weaken")
            db.execute("INSERT INTO sealed_policy VALUES (1,?) ON CONFLICT(slot) DO UPDATE SET minimum=excluded.minimum",(minimum,))
            self.k.event(db,p,"sealed.policy",{"minimum":minimum})
            return {"minimum":minimum}
    def minimum(self,db):
        self.install(db)
        row=db.execute("SELECT minimum FROM sealed_policy WHERE slot=1").fetchone()
        return row[0] if row else 0
    def retire_cohort(self,token,cohort,reason):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security reviewer required")
        hex64(cohort)
        from .core import require_text
        reason=require_text(reason,"reason",2000)
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            old=db.execute("SELECT reason FROM sealed_retired_commitment WHERE id=?",(cohort,)).fetchone()
            if old and old[0]!=reason:raise Conflict("retirement immutable")
            if not old:
                db.execute("INSERT INTO sealed_retired_commitment VALUES (?,?)",(cohort,reason))
                self.k.event(db,p,"sealed.cohort_retired",{"id":cohort})
            return {"retired":True}
    def require_quorum(self,db,nomination,receipts,release=None):
        minimum=self.minimum(db)
        if not isinstance(receipts,list) or len(receipts)>8 or any(not isinstance(x,str) for x in receipts) or len(set(receipts))!=len(receipts):raise ValueError("receipt set")
        if len(receipts)<minimum:raise Conflict("mandatory sealed quorum missing")
        keys=set();evaluators=set()
        for rid in receipts:
            r=self.require(db,nomination,rid)
            c=self.load_challenge(db,r["signed"]["challenge"])
            if r["evaluator"]==release:raise Forbidden("separate release required")
            if c["key"] in keys or r["evaluator"] in evaluators:raise Conflict("distinct keys and evaluator principals required")
            keys.add(c["key"]);evaluators.add(r["evaluator"])
        return {"required":minimum,"verified":len(receipts)}
