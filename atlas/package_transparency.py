"""Domain-separated Merkle proofs for package journal events.

The relying party must pin the checkpoint through a trusted out-of-band channel.
An inclusion proof does not prove current eligibility or global log consistency.
"""
import hashlib
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .lab import verified_events

FORMAT="atlas.package.transparency.v1"
MAX_LEAVES=65536
KINDS={"package.published","package.revoked","package.key_registered","package.key_revoked","package.signing_required","package.signed","package.quorum_configured","package.countersigned"}

def leaf(record):
    return hashlib.sha256(b"\x00"+canonical(record).encode()).hexdigest()

def parent(left,right):
    return hashlib.sha256(b"\x01"+bytes.fromhex(left)+bytes.fromhex(right)).hexdigest()

def tree(records):
    if len(records)>MAX_LEAVES:raise Conflict("transparency leaf bound")
    levels=[[leaf(x) for x in records]]
    if not records:return levels
    while len(levels[-1])>1:
        old=levels[-1]
        levels.append([parent(old[i],old[i+1]) if i+1<len(old) else old[i] for i in range(0,len(old),2)])
    return levels

def records_at(db,through=None):
    records=[];seq=0;head="0"*64;found=through==0
    for row,p in verified_events(db):
        if through is not None and row["seq"]>through:continue
        seq=row["seq"];head=row["hash"]
        if seq==through:found=True
        if row["kind"] in KINDS:
            records.append({"seq":seq,"kind":row["kind"],"event_hash":head,"payload_hash":digest(p)})
            if len(records)>MAX_LEAVES:raise Conflict("transparency leaf bound")
    if through is not None and not found:raise Missing("checkpoint sequence absent")
    return records,seq,head

def checkpoint_body(records,seq,head):
    levels=tree(records)
    return {"format":FORMAT,"size":len(records),"root":levels[-1][0] if records else hashlib.sha256(b"").hexdigest(),"through_seq":seq,"journal_head":head}

class PackageTransparency:
    def __init__(self,k):self.k=k
    def checkpoint(self,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            r,seq,head=records_at(db);b=checkpoint_body(r,seq,head)
            return {"id":digest(b),**b}
    def prove(self,checkpoint,event_seq,actor):
        if actor!="operator":raise Forbidden("operator only")
        if type(event_seq) is not int or event_seq<1:raise ValueError("event sequence")
        with self.k.tx() as db:
            r,seq,head=records_at(db,checkpoint["through_seq"])
            b=checkpoint_body(r,seq,head)
            if checkpoint!={"id":digest(b),**b}:raise Conflict("checkpoint mismatch")
            index=next((i for i,x in enumerate(r) if x["seq"]==event_seq),None)
            if index is None:raise Missing("package event absent")
            path=[];j=index
            for level in tree(r)[:-1]:
                sibling=j^1
                if sibling<len(level):path.append(level[sibling])
                j//=2
            return {"checkpoint":checkpoint["id"],"index":index,"record":r[index],"siblings":path}

def verify_inclusion(checkpoint,proof,expected_checkpoint):
    try:
        b={k:v for k,v in checkpoint.items() if k!="id"}
        if set(b)!={"format","size","root","through_seq","journal_head"} or b["format"]!=FORMAT or digest(b)!=expected_checkpoint or checkpoint["id"]!=expected_checkpoint:return False
        if set(proof)!={"checkpoint","index","record","siblings"} or proof["checkpoint"]!=expected_checkpoint:return False
        i=proof["index"];n=b["size"];r=proof["record"];siblings=proof["siblings"]
        if type(i) is not int or type(n) is not int or not 0<=i<n<=MAX_LEAVES or not isinstance(siblings,list) or len(siblings)>16:return False
        if set(r)!={"seq","kind","event_hash","payload_hash"} or r["kind"] not in KINDS or type(r["seq"]) is not int or not 1<=r["seq"]<=b["through_seq"]:return False
        for h in [r["event_hash"],r["payload_hash"],b["root"],b["journal_head"],*siblings]:
            if not isinstance(h,str) or len(h)!=64 or any(x not in "0123456789abcdef" for x in h):return False
        value=leaf(r);pos=0
        while n>1:
            if i^1<n:
                if pos>=len(siblings):return False
                sibling=siblings[pos];pos+=1
                value=parent(sibling,value) if i%2 else parent(value,sibling)
            i//=2;n=(n+1)//2
        return pos==len(siblings) and value==b["root"]
    except (KeyError,TypeError,ValueError,AttributeError):return False
