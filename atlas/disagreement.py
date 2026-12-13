"""Matched-case disagreement diagnostics; no inference of statistical independence."""
from itertools import combinations
from .core import identifier,digest

def analyze(cases,agents):
    if not isinstance(cases,list) or not 10<=len(cases)<=2000:raise ValueError("10–2000 cases")
    ids=[identifier(x) for x in cases]
    if len(set(ids))!=len(ids):raise ValueError("duplicate cases")
    if not isinstance(agents,dict) or not 2<=len(agents)<=16:raise ValueError("2–16 agents")
    for name,rows in agents.items():
        identifier(name)
        if not isinstance(rows,dict) or set(rows)!=set(ids) or any(type(v) is not bool for v in rows.values()):raise ValueError("matched boolean correctness required")
    pairs=[]
    for a,b in combinations(sorted(agents),2):
        x,y=agents[a],agents[b];n=len(ids)
        both=sum(not x[i] and not y[i] for i in ids)
        err_a=sum(not x[i] for i in ids);err_b=sum(not y[i] for i in ids)
        union=err_a+err_b-both
        pairs.append({"agents":[a,b],"joint_errors":both,"error_jaccard":both/union if union else None,"excess_joint_error":both/n-(err_a/n)*(err_b/n),"correctness_disagreement":sum(x[i]!=y[i] for i in ids)/n})
    common=sorted(i for i in ids if all(not a[i] for a in agents.values()))
    return {"input_hash":digest([sorted(ids),agents]),"pairs":pairs,"unanimous_error_cases":common,"scope":"supplied correctness labels; not semantic agreement or causal dependence","deployment_authorized":False}
