"""Compare an isolated recovered journal against a trusted acknowledged prefix.
Never restores over a live workspace. Journal recovery is not full state recovery.
"""
import hashlib
import hmac
import json
from .core import canonical,digest,Forbidden,Conflict
from .lab import verified_events

def assess(k,receipt,key,actor):
    if actor!="operator":raise Forbidden("operator only")
    if not isinstance(key,bytes) or len(key)<32:raise ValueError("trusted key required")
    if not isinstance(receipt,dict) or set(receipt)!={"body","mac"}:raise ValueError("anchor schema")
    b=receipt["body"]
    if not isinstance(b,dict) or set(b)!={"seq","count","head"} or type(b["seq"]) is not int or type(b["count"]) is not int or not 0<=b["count"]<=b["seq"] or not isinstance(b["head"],str):raise ValueError("anchor body")
    if not isinstance(receipt["mac"],str) or not hmac.compare_digest(hmac.new(key,canonical(b).encode(),hashlib.sha256).hexdigest(),receipt["mac"]):raise Conflict("anchor authentication failed")
    with k.tx() as db:
        count=0;seq=0;head="0"*64;matched=b=={"seq":0,"count":0,"head":"0"*64}
        for row,_ in verified_events(db):
            count+=1;seq=row["seq"];head=row["hash"]
            if seq==b["seq"]:matched=head==b["head"] and count==b["count"]
        if matched:status="acknowledged_prefix_recovered"
        elif count<b["count"] and seq<b["seq"]:status="shorter_journal_prefix_unproven"
        else:status="divergent_or_inconsistent"
        body={"status":status,"acknowledged_events":b["count"],"recovered_events":count,"recovered_head":head,"acknowledged_head":b["head"],"minimum_missing_event_count":max(0,b["count"]-count),"zero_acknowledged_journal_loss_proven":matched,"full_state_recovery_proven":False}
        return {"id":digest(body),**body}
