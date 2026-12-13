"""Bounded local qualification of declarative transformations, no arbitrary code execution."""
import itertools
import math
from .core import canonical,digest,Conflict,Forbidden
from .factory import Factory

OPS=("identity","strip","lower","casefold","collapse_space","sort_words")
def transform(text,steps):
    if not isinstance(text,str) or len(text)>10000: raise ValueError("bounded text required")
    if not isinstance(steps,(list,tuple)) or not 1<=len(steps)<=3 or any(s not in OPS for s in steps): raise ValueError("invalid program")
    for s in steps:
        if s=="strip": text=text.strip()
        elif s=="lower": text=text.lower()
        elif s=="casefold": text=text.casefold()
        elif s=="collapse_space": text=" ".join(text.split())
        elif s=="sort_words": text=" ".join(sorted(text.split()))
    return text

class Experiments:
    def __init__(self,k): self.k=k
    def run(self,suite,baseline,max_candidates,actor):
        if actor!="operator": raise Forbidden("operator only")
        transform("",baseline)
        if type(max_candidates) is not int or not 1<=max_candidates<=100: raise ValueError("candidate cap")
        with self.k.tx() as db:
            f=Factory(self.k); f.install(db)
            cases=f.load(db,"factory_suite",suite)["cases"]
            if any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>10000 or len(c["expected"])>30000 for c in cases): raise ValueError("text-only suite")
            db.execute("CREATE TABLE IF NOT EXISTS experiment_holdout(suite TEXT PRIMARY KEY, report TEXT NOT NULL)")
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone(): raise Conflict("holdout already consumed")
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,cases)
            train=[c for c in cases if c["split"]=="train"]; val=[c for c in cases if c["split"]=="validation"]; hold=[c for c in cases if c["split"]=="holdout"]
            def score(program,rows): return sum(transform(c["input"],program)==c["expected"] for c in rows)
            programs=list(itertools.islice((p for n in (1,2,3) for p in itertools.product(OPS,repeat=n)),max_candidates))
            ranked=sorted(programs,key=lambda p:(-score(p,train),-score(p,val),len(p),p))
            candidate=ranked[0]
            a=[transform(c["input"],baseline)==c["expected"] for c in hold]
            b=[transform(c["input"],candidate)==c["expected"] for c in hold]
            wins=sum(y and not x for x,y in zip(a,b)); losses=sum(x and not y for x,y in zip(a,b)); n=wins+losses
            p=sum(math.comb(n,i) for i in range(wins,n+1))/2**n if n else 1.0
            critical=[c["id"] for c,y in zip(hold,b) if c["critical"] and not y]
            body={"suite":suite,"baseline":list(baseline),"candidate":list(candidate),"candidate_count":len(programs),"holdout_count":len(hold),"baseline_correct":sum(a),"candidate_correct":sum(b),"wins":wins,"losses":losses,"p_one_sided":p,"critical_failures":critical,"eligible_for_review":not critical and wins>losses and p<=.05,"scope":"deterministic text transformation only","deployed":False}
            receipt={"id":digest(body),**body}
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical(receipt)))
            self.k.event(db,actor,"experiment.completed",{"id":receipt["id"],"suite":suite})
            return receipt
