"""Bounded independent approval registry; identities are trusted host inputs.
No deployment authority or arbitrary candidate execution is provided here.
"""
import json
from .core import canonical, digest, identifier, require_text, Conflict, Forbidden, Missing

class Tribunal:
    def __init__(self, kernel):
        self.k = kernel

    def install(self, db):
        db.execute("CREATE TABLE IF NOT EXISTS tribunal_candidate(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS tribunal_review(candidate TEXT REFERENCES tribunal_candidate(id), role TEXT NOT NULL, principal TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(candidate,role), UNIQUE(candidate,principal))")
        db.execute("CREATE TABLE IF NOT EXISTS tribunal_release(slot TEXT PRIMARY KEY, candidate TEXT NOT NULL REFERENCES tribunal_candidate(id), generation INTEGER NOT NULL)")

    def propose(self, proposer, artifact_hash, suite_hash, slot, *, authorize=None):
        proposer, slot = identifier(proposer), identifier(slot)
        for value in (artifact_hash, suite_hash):
            if not isinstance(value,str) or len(value)!=64 or any(c not in "0123456789abcdef" for c in value):
                raise ValueError("expected SHA-256 hex")
        body = dict(proposer=proposer, artifact=artifact_hash, suite=suite_hash, slot=slot)
        cid = digest(body)
        with self.k.tx() as db:
            self.install(db)
            if authorize is not None: authorize(db)
            db.execute("INSERT OR IGNORE INTO tribunal_candidate VALUES (?,?)", (cid,canonical(body)))
        return cid

    def review(self, candidate, principal, role, accepted, receipt, *, authorize=None):
        principal = identifier(principal)
        if role not in ("evaluator","security") or type(accepted) is not bool:
            raise ValueError("invalid review")
        receipt = require_text(receipt,"review receipt",2000)
        with self.k.tx() as db:
            self.install(db)
            if authorize is not None: authorize(db)
            row = db.execute("SELECT body FROM tribunal_candidate WHERE id=?", (candidate,)).fetchone()
            if not row: raise Missing("candidate absent")
            body = json.loads(row[0])
            if digest(body)!=candidate: raise Conflict("candidate corrupted")
            if principal==body["proposer"]: raise Forbidden("self-review forbidden")
            review = canonical(dict(accepted=accepted, receipt=receipt, artifact=body["artifact"], suite=body["suite"]))
            old=db.execute("SELECT principal,body FROM tribunal_review WHERE candidate=? AND role=?", (candidate,role)).fetchone()
            if old:
                if old[0]!=principal or old[1]!=review: raise Conflict("review immutable")
                return
            if db.execute("SELECT 1 FROM tribunal_review WHERE candidate=? AND principal=?", (candidate,principal)).fetchone():
                raise Forbidden("reviewer roles must be distinct")
            db.execute("INSERT INTO tribunal_review VALUES (?,?,?,?)",(candidate,role,principal,review))
            self.k.event(db,principal,"tribunal.reviewed",{"candidate":candidate,"role":role,"accepted":accepted})

    def activate(self, candidate, principal, expected_generation, actor, *, authorize=None):
        if actor!="operator": raise Forbidden("operator only")
        principal=identifier(principal)
        if type(expected_generation) is not int or expected_generation<0: raise ValueError("invalid generation")
        with self.k.tx() as db:
            self.install(db)
            if authorize is not None: authorize(db)
            row=db.execute("SELECT body FROM tribunal_candidate WHERE id=?",(candidate,)).fetchone()
            if not row: raise Missing("candidate absent")
            body=json.loads(row[0])
            if digest(body)!=candidate: raise Conflict("candidate corrupted")
            reviews=db.execute("SELECT * FROM tribunal_review WHERE candidate=?",(candidate,)).fetchall()
            if {r["role"] for r in reviews}!={"evaluator","security"}: raise Conflict("two reviews required")
            if principal==body["proposer"] or principal in {r["principal"] for r in reviews}: raise Forbidden("activation identity must be independent")
            for row in reviews:
                review=json.loads(row["body"])
                if review.get("accepted") is not True or review.get("artifact")!=body["artifact"] or review.get("suite")!=body["suite"]:
                    raise Conflict("candidate rejected or review mismatch")
            old=db.execute("SELECT generation FROM tribunal_release WHERE slot=?",(body["slot"],)).fetchone()
            generation=old[0] if old else 0
            if generation!=expected_generation: raise Conflict("stale generation")
            db.execute("INSERT INTO tribunal_release VALUES (?,?,?) ON CONFLICT(slot) DO UPDATE SET candidate=excluded.candidate,generation=excluded.generation",(body["slot"],candidate,generation+1))
            self.k.event(db,principal,"tribunal.selected",{"candidate":candidate,"slot":body["slot"],"generation":generation+1})
            return {"candidate":candidate,"generation":generation+1,"deployed":False}
