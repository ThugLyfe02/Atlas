"""Read-only blast-radius analysis over actual intellectual asset dependencies.

Historical repair ancestry is tracked separately from live reuse dependencies.
No mutation, automatic retirement, or externally validated impact claim.
"""
import json
from collections import defaultdict, deque
from .core import digest, Forbidden, Conflict, Missing
from .treasury import Treasury
from .compounding import Compounding
from .cortex import Cortex

def impact(k,evidence,actor):
    if actor!="operator":raise Forbidden("operator only")
    with k.tx() as db:
        c=Cortex(k);c.install(db);c.check(db,evidence,k.clock())
        t=Treasury(k);t.install(db);comp=Compounding(k);comp.install(db)
        nodes={};reverse=defaultdict(set);historical=defaultdict(set)
        def edge(parent,child):reverse[parent].add(child)
        # Evidence DAG includes transitive claim dependencies.
        for r in db.execute("SELECT id,body FROM cortex_node"):
            b=json.loads(r["body"])
            if digest(b)!=r["id"]:raise Conflict("evidence integrity")
            key=("evidence",r["id"]);nodes[key]=b
            actual={x[0] for x in db.execute("SELECT parent FROM cortex_edge WHERE child=?",(r["id"],))}
            if actual!=set(b["parents"]):raise Conflict("evidence edge mismatch")
            for parent in actual:edge(("evidence",parent),key)
        for table,kind,loader in (("treasury_release","treasury",t.load),("compound_asset","compound",comp.load)):
            for r in db.execute("SELECT id FROM "+table):
                b=loader(db,table,r["id"]);key=(kind,r["id"]);nodes[key]=b
                for p in b.get("parents",[]):edge((kind,p),key)
                for e in b["evidence"]:edge(("evidence",e),key)
                if b.get("repaired_from"):historical[(kind,b["repaired_from"])].add(key)
        for parents in list(reverse):
            if parents not in nodes:raise Conflict("dangling dependency")
        start=("evidence",evidence);distance={start:0};q=deque([start])
        while q:
            cur=q.popleft()
            for child in sorted(reverse[cur]):
                if child not in distance:
                    if len(distance)>=20000:raise Conflict("impact traversal bound")
                    distance[child]=distance[cur]+1;q.append(child)
        affected=[]
        for key,depth in sorted(distance.items()):
            if key==start:continue
            kind,asset=key
            affected.append({"kind":kind,"id":asset,"depth":depth})
        history=sorted({child for parent in distance for child in historical[parent]})
        body={"evidence":evidence,"affected":affected,"historical_repair_links":[{"kind":a,"id":b} for a,b in history],"counts":{kind:sum(x["kind"]==kind for x in affected) for kind in ("evidence","treasury","compound")},"scope":"structural blast radius, not causal or monetary impact","mutated":False}
        return {"id":digest(body),**body}
