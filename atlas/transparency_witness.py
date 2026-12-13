"""Offline checkpoint witness with independently maintained append-only state.

Run on a separately administered host with an external Ed25519 key. The caller
must authenticate the initial checkpoint and pin the witness public key.
No remote service, external gossip or proof of organizational independence.
"""
import json
import sqlite3
from pathlib import Path
from contextlib import closing
from .core import canonical,digest,identifier,Conflict
from .transparency_consistency import valid_checkpoint,verify_consistency
from .sealed_evaluation import sign,verify
from .package_signing import fingerprint

def statement(log,checkpoint,previous,key):
    return {"domain":"atlas.transparency.witness.v1","log":log,"checkpoint":checkpoint["id"],"previous":previous,"key":key}

def verify_witness(receipt,checkpoint,public,expected_log,expected_previous,expected_checkpoint):
    try:
        identifier(expected_log)
        if not valid_checkpoint(checkpoint,expected_checkpoint) or set(receipt)!={"statement","signature"}:return False
        expected=statement(expected_log,checkpoint,expected_previous,fingerprint(public))
        if receipt["statement"]!=expected:return False
        verify(public,expected,receipt["signature"])
        return True
    except (ValueError,TypeError,KeyError,Conflict):return False

class TransparencyWitness:
    def __init__(self,path,log,public,private_path):
        self.path=str(path);self.log=identifier(log);self.public=public;self.key=fingerprint(public);self.private_path=Path(private_path)
    def endorse(self,checkpoint,expected_checkpoint,*,initial_checkpoint=None,proof=None):
        if not valid_checkpoint(checkpoint,expected_checkpoint):raise Conflict("checkpoint identity")
        with closing(sqlite3.connect(self.path,timeout=30,isolation_level=None)) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("CREATE TABLE IF NOT EXISTS witnessed_head(log TEXT PRIMARY KEY,key TEXT NOT NULL,checkpoint TEXT NOT NULL,receipt TEXT NOT NULL)")
                row=db.execute("SELECT key,checkpoint,receipt FROM witnessed_head WHERE log=?",(self.log,)).fetchone()
                if row:
                    if row[0]!=self.key:raise Conflict("witness key changed")
                    old=json.loads(row[1]);prior=json.loads(row[2])
                    prev=prior["statement"]["previous"]
                    if not verify_witness(prior,old,self.public,self.log,prev,old["id"]):raise Conflict("stored witness integrity")
                    if checkpoint==old:
                        db.commit();return prior
                    if initial_checkpoint is not None or proof is None or checkpoint["through_seq"]<=old["through_seq"] or not verify_consistency(old,checkpoint,proof,old["id"],expected_checkpoint):raise Conflict("checkpoint does not extend witnessed head")
                    previous=old["id"]
                else:
                    if initial_checkpoint!=expected_checkpoint or proof is not None:raise Conflict("explicit authenticated initial checkpoint required")
                    previous=None
                body=statement(self.log,checkpoint,previous,self.key)
                receipt={"statement":body,"signature":sign(self.private_path,body)}
                if not verify_witness(receipt,checkpoint,self.public,self.log,previous,expected_checkpoint):raise Conflict("witness signing key mismatch")
                db.execute("INSERT INTO witnessed_head VALUES (?,?,?,?) ON CONFLICT(log) DO UPDATE SET checkpoint=excluded.checkpoint,receipt=excluded.receipt",(self.log,self.key,canonical(checkpoint),canonical(receipt)))
                db.commit()
                return receipt
            except BaseException:
                db.rollback();raise
