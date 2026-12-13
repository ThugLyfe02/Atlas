"""Bounded reflective search over the trusted DSL, using only visible examples."""
import itertools
import json
from .core import canonical
from .experiments import OPS,transform

class AdaptiveProposer:
    def __init__(self,cap=24):
        if type(cap) is not int or not 1<=cap<=100:raise ValueError("proposal cap")
        self.cap=cap;self.calls=0;self.valid=0;self.evaluations=0;self.seen=set()
    def __call__(self,candidate,reflective_dataset,components_to_update,**kwargs):
        current=tuple(json.loads(candidate["program"]))
        transform("",current)
        self.seen.add(current)
        rows=reflective_dataset.get("program",[])
        if not rows or self.calls>=self.cap:return candidate.copy()
        if len(rows)>100:raise ValueError("reflection bound")
        self.calls+=1
        # One-edit neighborhood, deterministic order, no unmetered exhaustive search.
        pool=set()
        for i in range(len(current)):
            for op in OPS:pool.add(current[:i]+(op,)+current[i+1:])
            if len(current)>1:pool.add(current[:i]+current[i+1:])
        if len(current)<3:
            for i in range(len(current)+1):
                for op in OPS:pool.add(current[:i]+(op,)+current[i:])
        pool=sorted(pool-self.seen,key=lambda p:(len(p),p))
        if not pool:return candidate.copy()
        def rank(p):
            self.evaluations+=len(rows)
            return (-sum(transform(r["input"],p)==r["expected"] for r in rows),len(p),p)
        best=min(pool,key=rank);self.seen.add(best);self.valid+=1
        return {"program":canonical(best)}
