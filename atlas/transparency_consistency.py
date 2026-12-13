"""Compact append-only consistency proofs for the existing odd-promoted Merkle tree.

Prefix and suffix are represented by canonical aligned power-of-two subtrees.
The verifier trusts exact checkpoint IDs independently of the proof producer.
This proves package-event-tree extension, not full-journal consistency.
"""
import hashlib
from .core import digest,Conflict,Forbidden
from .package_transparency import FORMAT,MAX_LEAVES,tree,parent,records_at,checkpoint_body

def blocks(start,end):
    out=[]
    while start<end:
        size=1 << ((end-start).bit_length()-1)
        if start:size=min(size,start & -start)
        out.append((start,size));start+=size
    return out

def root_of(parts):
    stack=[]
    for size,h in parts:
        while stack and stack[-1][0]==size:
            _,left=stack.pop();h=parent(left,h);size*=2
        stack.append((size,h))
    if not stack:return hashlib.sha256(b"").hexdigest()
    result=stack[-1][1]
    for _,h in reversed(stack[:-1]):result=parent(h,result)
    return result

def valid_checkpoint(c,expected):
    if not isinstance(c,dict) or set(c)!={"id","format","size","root","through_seq","journal_head"}:return False
    if c["format"]!=FORMAT or c["id"]!=expected or digest({k:v for k,v in c.items() if k!="id"})!=expected:return False
    if type(c["size"]) is not int or type(c["through_seq"]) is not int or not 0<=c["size"]<=MAX_LEAVES or c["through_seq"]<c["size"]:return False
    return all(isinstance(c[x],str) and len(c[x])==64 and all(y in "0123456789abcdef" for y in c[x]) for x in ("root","journal_head"))

def verify_consistency(old,new,proof,expected_old,expected_new):
    try:
        if not valid_checkpoint(old,expected_old) or not valid_checkpoint(new,expected_new):return False
        if old["size"]>new["size"] or old["through_seq"]>new["through_seq"]:return False
        if old["through_seq"]==new["through_seq"] and old!=new:return False
        if not isinstance(proof,dict) or set(proof)!={"old","new","prefix","suffix"} or proof["old"]!=expected_old or proof["new"]!=expected_new:return False
        a=blocks(0,old["size"]);b=blocks(old["size"],new["size"])
        if any(not isinstance(proof[x],list) for x in ("prefix","suffix")) or len(proof["prefix"])!=len(a) or len(proof["suffix"])!=len(b):return False
        for h in proof["prefix"]+proof["suffix"]:
            if not isinstance(h,str) or len(h)!=64 or any(x not in "0123456789abcdef" for x in h):return False
        prefix=[(size,h) for (_,size),h in zip(a,proof["prefix"])]
        suffix=[(size,h) for (_,size),h in zip(b,proof["suffix"])]
        return root_of(prefix)==old["root"] and root_of(prefix+suffix)==new["root"]
    except (ValueError,TypeError,KeyError,AttributeError):return False

def make_proof(records,old,new):
    levels=tree(records)
    def hashes(start,end):
        return [levels[size.bit_length()-1][offset//size] for offset,size in blocks(start,end)]
    return {"old":old["id"],"new":new["id"],"prefix":hashes(0,old["size"]),"suffix":hashes(old["size"],new["size"])}

def prove(k,old,new,actor):
    if actor!="operator":raise Forbidden("operator only")
    if not valid_checkpoint(old,old.get("id")) or not valid_checkpoint(new,new.get("id")):raise Conflict("checkpoint schema")
    with k.tx() as db:
        a,seq,head=records_at(db,old["through_seq"]);ob=checkpoint_body(a,seq,head)
        b,seq,head=records_at(db,new["through_seq"]);nb=checkpoint_body(b,seq,head)
        if old!={"id":digest(ob),**ob} or new!={"id":digest(nb),**nb}:raise Conflict("checkpoint provenance")
        if a!=b[:len(a)] or old["through_seq"]>new["through_seq"]:raise Conflict("not an extension")
        p=make_proof(b,old,new)
        if not verify_consistency(old,new,p,old["id"],new["id"]):raise Conflict("proof construction failed")
        return p
