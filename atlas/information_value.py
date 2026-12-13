"""Bounded decision-theoretic information value under explicitly supplied beliefs."""
import math
from .core import digest,identifier

def evaluate(prior,experiments):
    if not isinstance(prior,dict) or not 2<=len(prior)<=16:raise ValueError("bounded hypotheses")
    for k,v in prior.items():
        identifier(k)
        if type(v) is not int or not 0<=v<=10000:raise ValueError("probability basis points")
    if sum(prior.values())!=10000:raise ValueError("prior must sum to 10000")
    if not isinstance(experiments,list) or not 1<=len(experiments)<=40:raise ValueError("bounded experiments")
    def entropy(ps):return -sum(p*math.log2(p) for p in ps if p>0)
    h=entropy([v/10000 for v in prior.values()]);out=[];seen=set()
    for x in experiments:
        if not isinstance(x,dict) or set(x)!={"id","cost","likelihood"}:raise ValueError("experiment schema")
        key=identifier(x["id"])
        if key in seen or type(x["cost"]) is not int or not 1<=x["cost"]<=1000000:raise ValueError("experiment bounds")
        seen.add(key);lik=x["likelihood"]
        if not isinstance(lik,dict) or set(lik)!=set(prior) or any(type(v) is not int or not 0<=v<=10000 for v in lik.values()):raise ValueError("binary outcome likelihoods")
        posterior_entropy=0.
        for outcome in (True,False):
            weights=[prior[k]/10000*(lik[k] if outcome else 10000-lik[k])/10000 for k in sorted(prior)]
            p=sum(weights)
            if p:posterior_entropy+=p*entropy([w/p for w in weights])
        gain=max(0.,h-posterior_entropy)
        out.append({"id":key,"expected_information_bits":gain,"bits_per_cost_unit":gain/x["cost"]})
    return {"input_hash":digest([prior,sorted(experiments,key=lambda x:x["id"])]),"prior_entropy_bits":h,"ranked":sorted(out,key=lambda x:(-x["bits_per_cost_unit"],x["id"])),"scope":"binary experiment model with supplied priors and likelihoods; not measured research yield","authority":"none"}
