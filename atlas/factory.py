"""Bounded declarative intelligence factory; no executable candidate code or deployment."""
import json
import math
from .core import canonical, digest, identifier, require_text, Forbidden, Conflict, Missing
from .adaptive import synthesize
from .tribunal import Tribunal

def operator(actor):
    if actor!="operator": raise Forbidden("operator only")

class Factory:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS factory_genome(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS factory_suite(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS factory_trial(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
    def load(self,db,table,key):
        if table not in ("factory_genome","factory_suite","factory_trial"): raise ValueError("table")
        row=db.execute("SELECT body FROM "+table+" WHERE id=?",(key,)).fetchone()
        if not row: raise Missing("factory record absent")
        body=json.loads(row[0])
        if digest(body)!=key: raise Conflict("factory record integrity")
        return body
    def store(self,db,table,body):
        if table not in ("factory_genome","factory_suite","factory_trial"): raise ValueError("table")
        key=digest(body)
        db.execute("INSERT OR IGNORE INTO "+table+" VALUES (?,?)",(key,canonical(body)))
        return key
    def genome(self,name,stages,budget,actor,parents=None):
        operator(actor); identifier(name)
        plan=synthesize(name,stages,budget)
        parents=[] if parents is None else parents
        if not isinstance(parents,list) or len(parents)>2 or len(set(parents))!=len(parents): raise ValueError("parents")
        body={"name":name,"plan":plan,"parents":sorted(parents),"authority":"read-only","deployable":False}
        with self.k.tx() as db:
            self.install(db)
            for p in parents: self.load(db,"factory_genome",p)
            return self.store(db,"factory_genome",body)
    def recombine(self,left,right,name,actor):
        operator(actor)
        with self.k.tx() as db:
            self.install(db)
            a=self.load(db,"factory_genome",left)["plan"]
            b=self.load(db,"factory_genome",right)["plan"]
        # Only complete disjoint DAGs; never silently rewrite dependencies.
        if {t["id"] for t in a["tasks"]}&{t["id"] for t in b["tasks"]}: raise Conflict("overlapping task identities")
        return self.genome(name,a["tasks"]+b["tasks"],min(96,a["attempt_budget"]+b["attempt_budget"]),actor,[left,right])
    def freeze(self,cases,actor):
        operator(actor)
        if not isinstance(cases,list) or not 20<=len(cases)<=2000: raise ValueError("20–2000 cases")
        ids=set()
        for c in cases:
            if not isinstance(c,dict) or set(c)!={"id","input","expected","critical","split"}: raise ValueError("case schema")
            identifier(c["id"])
            if c["id"] in ids or type(c["critical"]) is not bool or c["split"] not in ("train","validation","holdout"): raise ValueError("case metadata")
            ids.add(c["id"])
        if any(sum(c["split"]==s for c in cases)<5 for s in ("train","validation","holdout")): raise ValueError("split minimum")
        if len({digest(c["input"]) for c in cases})!=len(cases): raise ValueError("duplicate inputs across corpus")
        body={"cases":sorted(cases,key=lambda c:c["id"])}
        with self.k.tx() as db:
            self.install(db); return self.store(db,"factory_suite",body)
    def trial(self,baseline,candidate,suite,baseline_outputs,candidate_outputs,actor):
        operator(actor)
        with self.k.tx() as db:
            self.install(db)
            for g in (baseline,candidate): self.load(db,"factory_genome",g)
            if baseline==candidate: raise ValueError("distinct candidates required")
            all_cases=self.load(db,"factory_suite",suite)["cases"]
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,all_cases)
            cases=[c for c in all_cases if c["split"]=="holdout"]
            ids={c["id"] for c in cases}
            if set(baseline_outputs)!=ids or set(candidate_outputs)!=ids: raise ValueError("matched holdout required")
            wins=losses=0; critical=[]
            for c in cases:
                key=c["id"]
                a=digest(baseline_outputs[key])==digest(c["expected"])
                b=digest(candidate_outputs[key])==digest(c["expected"])
                wins+=int(b and not a); losses+=int(a and not b)
                if c["critical"] and not b: critical.append(key)
            n=wins+losses
            p=sum(math.comb(n,i) for i in range(wins,n+1))/2**n if n else 1.0
            body={"baseline":baseline,"candidate":candidate,"suite":suite,"holdout_cases":len(cases),"wins":wins,"losses":losses,"critical_failures":critical,"p_one_sided":p,"outputs_hash":digest([baseline_outputs,candidate_outputs]),"eligible_for_review":not critical and wins>losses and p<=0.05,"trust":"operator-supplied outputs; not independent execution","deployed":False}
            key=self.store(db,"factory_trial",body)
            self.k.event(db,actor,"factory.trial",{"id":key,"candidate":candidate,"eligible":body["eligible_for_review"]})
            return {"id":key,**body}

def prioritize(items,budget):
    """Rank operator-estimated research value; no inferred causal claims."""
    if type(budget) is not int or budget<0: raise ValueError("budget")
    if not isinstance(items,list) or len(items)>1000: raise ValueError("items")
    ranked=[]; seen=set()
    for x in items:
        identifier(x["id"])
        if x["id"] in seen: raise ValueError("duplicate")
        seen.add(x["id"])
        cost=x["cost"]; impact=x["impact"]; confidence=x["confidence"]
        if type(cost) is not int or cost<=0 or any(type(v) not in (float,int) or not math.isfinite(v) or not 0<=v<=1 for v in (impact,confidence)): raise ValueError("invalid estimate")
        ranked.append((impact*confidence/cost,x))
    chosen=[]
    for score,x in sorted(ranked,key=lambda r:(-r[0],r[1]["id"])):
        if score>0 and x["cost"]<=budget: chosen.append(x["id"]); budget-=x["cost"]
    return {"selected":chosen,"remaining":budget,"method":"greedy heuristic; not globally optimal"}
