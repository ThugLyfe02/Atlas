"""Exact finite scenario portfolio selection with explicit shared failure domains.
No probability, financial yield, or execution authority is inferred.
"""
from itertools import combinations
from .core import digest,identifier

def select(options,scenarios,budget,minimum):
    if type(budget) is not int or not 1<=budget<=1000000 or type(minimum) is not int or not 1<=minimum<=16:raise ValueError("bounds")
    if not isinstance(options,list) or not 1<=len(options)<=16:raise ValueError("1–16 alternatives")
    if not isinstance(scenarios,list) or not 1<=len(scenarios)<=32:raise ValueError("1–32 scenarios")
    seen=set();clean=[]
    for o in options:
        if not isinstance(o,dict) or set(o)!={"id","cost","domains"}:raise ValueError("option schema")
        i=identifier(o["id"])
        if i in seen or type(o["cost"]) is not int or not 1<=o["cost"]<=1000000:raise ValueError("option bounds")
        seen.add(i)
        if not isinstance(o["domains"],list) or not 1<=len(o["domains"])<=32:raise ValueError("domains")
        domains=sorted(set(identifier(d) for d in o["domains"]))
        if len(domains)!=len(o["domains"]):raise ValueError("duplicate domain")
        clean.append({"id":i,"cost":o["cost"],"domains":domains})
    clean.sort(key=lambda x:x["id"])
    domain_set={d for o in clean for d in o["domains"]}
    cases=[];seen=set()
    for s in scenarios:
        if not isinstance(s,dict) or set(s)!={"id","withdraw"}:raise ValueError("scenario schema")
        i=identifier(s["id"])
        if i in seen or not isinstance(s["withdraw"],list) or len(s["withdraw"])>32:raise ValueError("scenario bounds")
        seen.add(i);w=sorted(set(identifier(d) for d in s["withdraw"]))
        if not set(w)<=domain_set:raise ValueError("unknown failure domain")
        cases.append({"id":i,"withdraw":w})
    cases.sort(key=lambda x:x["id"])
    # Bit masks avoid repeated set intersections in exhaustive bounded search.
    masks=[sum(1<<j for j,o in enumerate(clean) if not set(o["domains"]).intersection(s["withdraw"])) for s in cases]
    best=None;visited=0
    for mask in range(1,1<<len(clean)):
        ids=tuple(o["id"] for j,o in enumerate(clean) if mask&(1<<j))
        cost=sum(o["cost"] for j,o in enumerate(clean) if mask&(1<<j))
        if cost>budget:continue
        visited+=1
        counts=[(mask&m).bit_count() for m in masks]
        worst=min(counts)
        # Meet target at minimum cost; otherwise maximize worst-case coverage.
        rank=(0,cost,-worst,ids) if worst>=minimum else (1,-worst,cost,ids)
        if best is None or rank<best[0]:best=(rank,ids,cost,counts)
    if best is None:return {"selected":[],"feasible":False,"cost":0,"worst_case_survivors":0,"evaluated":0,"authority":"none"}
    _,ids,cost,counts=best
    return {"input_hash":digest([clean,cases,budget,minimum]),"selected":list(ids),"cost":cost,"feasible":min(counts)>=minimum,"worst_case_survivors":min(counts),"scenarios":[{"id":s["id"],"survivors":n} for s,n in zip(cases,counts)],"evaluated":visited,"scope":"exact declared scenario optimization; not measured reliability","authority":"none"}
