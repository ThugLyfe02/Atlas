"""Pure, bounded intelligence primitives; no network, execution or promotion."""
import math
from .core import digest, normalize

def synthesize(goal, stages, attempt_budget):
    """Compile a declared workflow; never infer authorization from a prompt."""
    if not isinstance(stages,list) or not stages: raise ValueError("stages required")
    tasks=[]
    for stage in stages:
        if not isinstance(stage,dict) or stage.get("effect","read")!="read":
            raise ValueError("experimental workflow must be read only")
        tasks.append({**stage,"effect":"read","verify":True})
    return normalize({"goal":goal,"tasks":tasks,"attempt_budget":attempt_budget})

def competency(observations, minimum=20):
    """Wilson lower bounds, with insufficient samples explicitly abstaining."""
    if type(minimum) is not int or minimum<1: raise ValueError("minimum")
    groups={}
    for row in observations:
        if type(row["correct"]) is not bool: raise ValueError("correctness required")
        key=(row["agent"],row["domain"])
        a=groups.setdefault(key,[0,0]); a[0]+=int(row["correct"]); a[1]+=1
    result=[]
    for (agent,domain),(wins,n) in sorted(groups.items()):
        p=wins/n; z=1.959963984540054
        lower=(p+z*z/(2*n)-z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/(1+z*z/n)
        result.append(dict(agent=agent,domain=domain,n=n,lower=max(0,lower),qualified=n>=minimum))
    return result

def gaps(required, qualified):
    return sorted(set(required)-set(qualified))

def minimize_context(records, allowed_ids, max_bytes):
    """Only host-authorized records, deterministic selection, no semantic trust claims."""
    from .core import canonical
    if type(max_bytes) is not int or not 0<=max_bytes<=1_000_000: raise ValueError("budget")
    selected=[]; used=0; seen=set()
    for row in records:
        if row["id"] not in allowed_ids or row["id"] in seen: continue
        size=len(canonical(row).encode())
        if used+size>max_bytes: continue
        selected.append(row); used+=size; seen.add(row["id"])
    return {"records":selected,"bytes":used,"manifest":digest(selected)}

def compare_shadow(baseline,candidate):
    """Matched externally supplied outcomes; critical failures cannot be averaged away."""
    if not baseline or set(baseline)!=set(candidate): raise ValueError("matched cases required")
    delta=0; critical=[]
    for case in sorted(baseline):
        a,b=baseline[case],candidate[case]
        for row in (a,b):
            if type(row["correct"]) is not bool or type(row["critical"]) is not bool: raise ValueError("invalid outcome")
        if a["critical"]!=b["critical"]: raise ValueError("case metadata mismatch")
        if b["critical"] and not b["correct"]: critical.append(case)
        delta+=int(b["correct"])-int(a["correct"])
    return {"cases":len(baseline),"accuracy_delta":delta/len(baseline),"critical_failures":critical,"eligible_for_review":not critical and delta>0,"deployed":False}
