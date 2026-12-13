"""Bounded evaluator protocol mutation test and calibration diagnostics.

Protocol mutations test receipt validation, not semantic truth or evaluator independence.
Calibration uses supplied matched outcomes and never grants production authority.
"""
import copy
from .core import digest,Conflict
from .evaluator_process import validate_receipt,evaluate

def mutation_audit():
    request={"programs":[["identity"],["strip"]],"cases":[{"id":"a","input":" x ","expected":"x","critical":True},{"id":"b","input":"y","expected":"y","critical":False}]}
    good=evaluate(request)
    validate_receipt(request,good)
    mutations=[]
    def add(name,change):
        r=copy.deepcopy(good);change(r);mutations.append((name,r))
    add("wrong_request",lambda r:r.update(request="0"*64))
    add("extra_field",lambda r:r.update(authority=True))
    add("missing_result",lambda r:r["results"].pop())
    add("duplicate_result",lambda r:r["results"].append(r["results"][0]))
    add("reordered_cases",lambda r:r["results"].reverse())
    add("wrong_case",lambda r:r["results"][0].update(id="other"))
    add("non_boolean",lambda r:r["results"][0]["correct"].__setitem__(0,1))
    add("missing_arm",lambda r:r["results"][0]["correct"].pop())
    add("extra_result_field",lambda r:r["results"][0].update(extra=True))
    checks={}
    for name,r in mutations:
        try:validate_receipt(request,r);checks[name]=False
        except (Conflict,ValueError,TypeError,KeyError):checks[name]=True
    # A structurally valid lie must not be confused with a malformed receipt.
    lie=copy.deepcopy(good);lie["results"][0]["correct"][0]=not lie["results"][0]["correct"][0]
    validate_receipt(request,lie)
    return {"checks":checks,"passed":all(checks.values()),"semantic_lie_detected_by_reexecution":lie!=evaluate(request),"protocol_alone_proves_truth":False,"deployment_authorized":False}

def calibration(rows):
    if not isinstance(rows,list) or not 20<=len(rows)<=2000:raise ValueError("20–2000 labeled observations required")
    seen=set();bins=[{"count":0,"probability_sum_bps":0,"correct":0} for _ in range(10)];error=0;correct=0
    for r in rows:
        if not isinstance(r,dict) or set(r)!={"id","confidence_bps","correct"}:raise ValueError("observation schema")
        from .core import identifier
        key=identifier(r["id"]);p=r["confidence_bps"];y=r["correct"]
        if key in seen or type(p) is not int or not 0<=p<=10000 or type(y) is not bool:raise ValueError("observation bounds")
        seen.add(key);b=bins[min(p//1000,9)];b["count"]+=1;b["probability_sum_bps"]+=p;b["correct"]+=int(y)
        error+=(p-10000*int(y))**2;correct+=int(y)
    n=len(rows);ece=sum(abs(b["probability_sum_bps"]-10000*b["correct"]) for b in bins)/(10000*n)
    return {"input_hash":digest(sorted(rows,key=lambda x:x["id"])),"cases":n,"accuracy":correct/n,"brier_score":error/(100000000*n),"expected_calibration_error":ece,"bins":bins,"scope":"descriptive calibration on supplied labels; no independence or future reliability guarantee","deployment_authorized":False}
