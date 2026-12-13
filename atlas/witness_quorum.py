"""Pinned multi-witness transparency certificates and local publication admission.

Separate keys are not proof of separate operators. The relying party must protect
its policy, accepted head, external witnesses and the journal from rollback.
"""
import json
from .core import canonical,digest,identifier,Conflict,Forbidden,Missing
from .governance import Governance
from .package_signing import fingerprint
from .transparency_witness import verify_witness
from .transparency_consistency import valid_checkpoint,verify_consistency
from .package_transparency import records_at,checkpoint_body
from .lab import verified_events

def policy_body(log,public_keys,minimum,initial):
    identifier(log)
    if not isinstance(public_keys,list) or not 3<=len(public_keys)<=7:raise ValueError("3–7 witness keys required")
    if type(minimum) is not int or not 2*len(public_keys)<3*minimum<=3*len(public_keys):raise ValueError("strictly greater than two-thirds quorum required")
    if not isinstance(initial,str) or len(initial)!=64 or any(c not in "0123456789abcdef" for c in initial):raise ValueError("initial checkpoint identity")
    keys={fingerprint(p):p for p in public_keys}
    if len(keys)!=len(public_keys):raise ValueError("duplicate witness key")
    return {"log":log,"keys":keys,"minimum":minimum,"initial":initial,"scope":"package publication witness admission"}

def verify_certificate(policy,checkpoint,previous,receipts):
    if not valid_checkpoint(checkpoint,checkpoint.get("id")):raise Conflict("checkpoint schema")
    if not isinstance(receipts,list) or not policy["minimum"]<=len(receipts)<=len(policy["keys"]):raise Conflict("quorum size")
    seen=set()
    for receipt in receipts:
        if not isinstance(receipt,dict) or not isinstance(receipt.get("statement"),dict):raise Conflict("receipt schema")
        key=receipt["statement"].get("key")
        if key in seen or key not in policy["keys"]:raise Conflict("duplicate or unknown witness")
        if not verify_witness(receipt,checkpoint,policy["keys"][key],policy["log"],previous,checkpoint["id"]):raise Conflict("invalid witness signature")
        seen.add(key)
    return sorted(seen)

class WitnessQuorum:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS witness_quorum_policy(slot INTEGER PRIMARY KEY CHECK(slot=1),body TEXT NOT NULL,hash TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS witness_quorum_head(slot INTEGER PRIMARY KEY CHECK(slot=1),body TEXT NOT NULL,hash TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS witness_equivocation(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
    def configure(self,token,log,public_keys,minimum,initial):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security required")
        b=policy_body(log,public_keys,minimum,initial);h=digest(b)
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            row=db.execute("SELECT hash FROM witness_quorum_policy WHERE slot=1").fetchone()
            if row and row[0]!=h:raise Conflict("witness policy immutable")
            if not row:
                db.execute("INSERT INTO witness_quorum_policy VALUES (1,?,?)",(canonical(b),h))
                self.k.event(db,p,"transparency.quorum_configured",{"policy":h,"minimum":minimum})
            return {"id":h,"minimum":minimum}
    def policy(self,db):
        self.install(db);r=db.execute("SELECT body,hash FROM witness_quorum_policy WHERE slot=1").fetchone()
        if not r:return None
        b=json.loads(r["body"])
        if digest(b)!=r["hash"] or b!=policy_body(b["log"],list(b["keys"].values()),b["minimum"],b["initial"]):raise Conflict("witness policy integrity")
        return b
    def report_equivocation(self,token,left,right):
        """Verify signed contradictory endorsements; persist a fail-closed incident."""
        g=Governance(self.k);principal,role=g.authenticate(token)
        if role!="security":raise Forbidden("security required")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db)
            policy=self.policy(db)
            if not policy:raise Conflict("witness policy absent")
            observations=[]
            for item in (left,right):
                if not isinstance(item,dict) or set(item)!={"checkpoint","receipt"}:raise ValueError("observation shape")
                checkpoint,receipt=item["checkpoint"],item["receipt"]
                if not isinstance(checkpoint,dict) or not isinstance(receipt,dict) or not isinstance(receipt.get("statement"),dict):raise ValueError("signed checkpoint shape")
                statement=receipt["statement"];key=statement.get("key")
                if not isinstance(key,str) or key not in policy["keys"]:raise Conflict("unknown witness")
                if not verify_witness(receipt,checkpoint,policy["keys"][key],policy["log"],statement.get("previous"),checkpoint.get("id")):raise Conflict("invalid witness endorsement")
                observations.append((checkpoint,receipt,key,statement["previous"]))
            l,r=observations
            if l[2]!=r[2] or l[0]["id"]==r[0]["id"]:raise Conflict("not contradictory endorsements by one witness")
            # Same predecessor with different successors violates the witness
            # state machine, even when one tree might extend the other.
            same_parent=l[3]==r[3]
            same_position=l[0]["through_seq"]==r[0]["through_seq"]
            if not same_parent and not same_position:raise Conflict("contradiction not established")
            ordered=sorted([left,right],key=lambda x:x["checkpoint"]["id"])
            body={"policy":digest(policy),"key":l[2],"observations":ordered,"same_predecessor":same_parent,"same_journal_position":same_position}
            h=digest(body)
            if db.execute("INSERT OR IGNORE INTO witness_equivocation VALUES (?,?)",(h,canonical(body))).rowcount:
                self.k.event(db,principal,"transparency.witness_equivocation",{"id":h,"key":l[2],"policy":digest(policy)})
            return {"id":h,"admission_frozen":True,"key":l[2]}
    def guard_incidents(self,db):
        # No silent threshold reduction or automatic trust reset is allowed.
        if db.execute("SELECT 1 FROM witness_equivocation LIMIT 1").fetchone():raise Conflict("witness equivocation; admission frozen")
    def current(self,db,policy):
        self.guard_incidents(db)
        row=db.execute("SELECT body,hash FROM witness_quorum_head WHERE slot=1").fetchone()
        if not row:return None
        b=json.loads(row["body"])
        if digest(b)!=row["hash"] or b["policy"]!=digest(policy):raise Conflict("witness head integrity")
        verify_certificate(policy,b["checkpoint"],b["previous"],b["receipts"])
        return b
    def accept(self,checkpoint,receipts,actor,proof=None):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            p=self.policy(db)
            if p is None:raise Conflict("witness policy absent")
            old=self.current(db,p)
            if old and old["checkpoint"]==checkpoint:return {"id":digest(old),"checkpoint":checkpoint["id"],"replayed":True}
            previous=old["checkpoint"]["id"] if old else None
            if old:
                if proof is None or checkpoint["through_seq"]<=old["checkpoint"]["through_seq"] or not verify_consistency(old["checkpoint"],checkpoint,proof,previous,checkpoint["id"]):raise Conflict("checkpoint extension required")
            elif checkpoint["id"]!=p["initial"] or proof is not None:raise Conflict("initial checkpoint mismatch")
            signers=verify_certificate(p,checkpoint,previous,receipts)
            records,seq,head=records_at(db,checkpoint["through_seq"]);actual=checkpoint_body(records,seq,head)
            if checkpoint!={"id":digest(actual),**actual}:raise Conflict("checkpoint does not match local history")
            b={"policy":digest(p),"checkpoint":checkpoint,"previous":previous,"receipts":sorted(receipts,key=lambda r:r["statement"]["key"]),"signers":signers}
            h=digest(b)
            db.execute("INSERT INTO witness_quorum_head VALUES (1,?,?) ON CONFLICT(slot) DO UPDATE SET body=excluded.body,hash=excluded.hash",(canonical(b),h))
            self.k.event(db,actor,"transparency.quorum_accepted",{"id":h,"checkpoint":checkpoint["id"]})
            return {"id":h,"checkpoint":checkpoint["id"],"signers":signers,"replayed":False}
    def guard_publication(self,db,package):
        p=self.policy(db)
        if p is None:return
        b=self.current(db,p)
        if b is None:raise Conflict("witnessed checkpoint required")
        checkpoint=b["checkpoint"]
        records,seq,head=records_at(db,checkpoint["through_seq"]);actual=checkpoint_body(records,seq,head)
        if checkpoint!={"id":digest(actual),**actual}:raise Conflict("witnessed journal prefix changed")
        events=[r["seq"] for r,payload in verified_events(db) if r["kind"]=="package.published" and payload.get("id")==package]
        if len(events)!=1 or events[0]>seq:raise Conflict("package publication not witnessed")
