"""Exact bounded research portfolio optimization under budget and risk constraints.

Inputs are operator estimates, not inferred scientific or financial returns.
"""
from .core import identifier,digest
def allocate(items,budget,risk_cap):
    if type(budget) is not int or not 0<=budget<=1000 or type(risk_cap) is not int or not 0<=risk_cap<=100:raise ValueError("bounded integer budgets")
    if not isinstance(items,list) or not 1<=len(items)<=40:raise ValueError("1–40 research options")
    clean=[];seen=set()
    for x in items:
        if not isinstance(x,dict) or set(x)!={"id","cost","risk","value","confidence_bps"}:raise ValueError("option schema")
        i=identifier(x["id"])
        if i in seen:raise ValueError("duplicate option")
        seen.add(i)
        if any(type(x[k]) is not int for k in ("cost","risk","value","confidence_bps")) or not 1<=x["cost"]<=1000 or not 0<=x["risk"]<=100 or not 0<=x["value"]<=1000000 or not 0<=x["confidence_bps"]<=10000:raise ValueError("option bounds")
        clean.append(dict(x))
    clean.sort(key=lambda x:x["id"])
    states={(0,0):(0,())}
    for x in clean:
        new=dict(states)
        for (cost,risk),(score,chosen) in states.items():
            c=cost+x["cost"];r=risk+x["risk"]
            if c>budget or r>risk_cap:continue
            val=(score+x["value"]*x["confidence_bps"],chosen+(x["id"],))
            old=new.get((c,r))
            if old is None or (-val[0],val[1])<(-old[0],old[1]):new[(c,r)]=val
        states=new
    (cost,risk),(score,chosen)=min(states.items(),key=lambda kv:(-kv[1][0],kv[0][0],kv[0][1],kv[1][1]))
    return {"input_hash":digest([clean,budget,risk_cap]),"selected":list(chosen),"cost":cost,"risk":risk,"expected_value_units":score/10000,"remaining_budget":budget-cost,"method":"exact 0/1 dynamic programming under additive integer constraints","authority":"none","assumptions":"operator estimates; additive values and risks; no correlations or dependencies modeled"}
