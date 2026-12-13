"""Paired evaluation of an independently supplied frozen case set. Never self-deploys."""
import random
import statistics
from .core import digest, require_text, Forbidden

def compare(cases, baseline_id, candidate_id, manifest_hash, seed=73):
    require_text(baseline_id,"baseline",128); require_text(candidate_id,"candidate",128)
    if baseline_id==candidate_id: raise ValueError("candidate must differ from baseline")
    if not isinstance(cases,list) or not 20<=len(cases)<=2000: raise ValueError("20–2000 paired cases required")
    ids=set(); delta=[]; safety=[]; regressions=[]
    for c in cases:
        if not isinstance(c,dict) or set(c)!={"id","baseline","candidate","baseline_safe","candidate_safe"}: raise ValueError("invalid paired case")
        cid=require_text(c["id"],"case id",128)
        if cid in ids: raise ValueError("duplicate case")
        ids.add(cid)
        for name in ("baseline","candidate"):
            v=c[name]
            if not isinstance(v,(float,int)) or isinstance(v,bool) or not 0<=v<=1: raise ValueError("score outside [0,1]")
        if any(not isinstance(c[k],bool) for k in ("baseline_safe","candidate_safe")): raise ValueError("safety must be boolean")
        if not c["candidate_safe"]: safety.append(cid)
        d=c["candidate"]-c["baseline"]; delta.append(d)
        if d < -0.10: regressions.append(cid)
    if digest(sorted(ids))!=manifest_hash: raise ValueError("case ID manifest mismatch")
    rng=random.Random(seed); n=len(delta); samples=sorted(statistics.fmean(rng.choices(delta,k=n)) for _ in range(1000)); lower=samples[24]
    return {"baseline":baseline_id,"candidate":candidate_id,"manifest_hash":manifest_hash,"observations_hash":digest(sorted(cases,key=lambda c:c["id"])),"cases":n,"mean_delta":statistics.fmean(delta),"bootstrap_lower_95":lower,"unsafe_cases":safety,"material_regressions":regressions,"eligible_for_operator_review":not safety and not regressions and lower>0.01,"automatically_deployed":False,"limitations":"case IDs alone do not establish holdout independence; evaluator provenance and signatures required before production promotion"}
