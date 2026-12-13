"""Journal-derived asset usage and qualification yield; no inferred monetary value."""
from collections import defaultdict
from .core import digest,Forbidden,Conflict
from .lab import verified_events
from .treasury import Treasury

def report(k,actor):
    if actor!="operator":raise Forbidden("operator only")
    with k.tx() as db:
        t=Treasury(k);t.install(db)
        assets={}
        for row,p in verified_events(db):
            if row["kind"]=="treasury.released":
                key=p["id"]
                t.load(db,"treasury_release",key)
                if key in assets:raise Conflict("duplicate release event")
                assets[key]={"asset":key,"released_at":row["ts"],"cache_hits":0,"cache_misses":0,"execution_batches":0,"revoked_at":None}
            elif row["kind"]=="cache.executed":
                key=p["asset"]
                if key not in assets:raise Conflict("usage without release provenance")
                a=assets[key]
                for metric in ("hits","misses"):
                    n=p[metric]
                    if type(n) is not int or n<0:raise Conflict("invalid usage count")
                    a["cache_"+metric]+=n
                a["execution_batches"]+=1
            elif row["kind"]=="treasury.revoked":
                if p["id"] not in assets:raise Conflict("revocation without release provenance")
                assets[p["id"]]["revoked_at"]=row["ts"]
        for a in assets.values():
            try:t._usable(db,a["asset"]);a["currently_usable"]=True
            except ValueError:a["currently_usable"]=False
            total=a["cache_hits"]+a["cache_misses"]
            a["reuse_fraction"]=a["cache_hits"]/total if total else None
        body={"assets":sorted(assets.values(),key=lambda a:a["asset"]),"scope":"journal-observed local asset utilization; no dollar yield or causal attribution","monetary_roi_proven":False}
        return {"id":digest(body),**body}
