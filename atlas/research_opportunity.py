"""Rank observed operational failure classes; estimates remain explicitly supplied."""
from .core import Forbidden,digest,Conflict
from .lab import verified_events
from .research_portfolio import allocate
KINDS={"lease.expired","task.evidence_invalidated","task.budget_exhausted","task.inference_budget_exhausted"}
def discover(k,actor):
    if actor!="operator":raise Forbidden("operator only")
    with k.tx() as db:
        groups={}
        for r,p in verified_events(db):
            if r["kind"] not in KINDS:continue
            key=digest([r["kind"],p.get("effect"),p.get("status")])
            g=groups.setdefault(key,{"id":key,"kind":r["kind"],"effect":p.get("effect"),"status":p.get("status"),"count":0,"first":r["hash"]})
            g["count"]+=1;g["last"]=r["hash"]
        return sorted(groups.values(),key=lambda x:(-x["count"],x["id"]))[:100]
def plan(k,items,budget,risk_cap,actor):
    observed={x["id"] for x in discover(k,actor)}
    if not isinstance(items,list) or any(not isinstance(x,dict) or x.get("id") not in observed for x in items):raise Conflict("opportunity must correspond to observed failure")
    result=allocate(items,budget,risk_cap)
    return {**result,"source":"verified operational failure classes; estimated value and risk supplied by operator","admitted":False}
