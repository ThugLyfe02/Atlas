"""Evidence-derived research observatory. No automatic deployment or external effects."""
import json
import math
from .core import canonical, digest, Forbidden, Conflict
from .lab import verified_events
from .factory import Factory

def operator(actor):
    if actor!="operator": raise Forbidden("operator only")

def pareto(rows):
    """Non-dominated measured candidates; critical failures are excluded."""
    if not isinstance(rows,list) or len(rows)>1000: raise ValueError("invalid candidates")
    eligible=[]; seen=set()
    for r in rows:
        if not isinstance(r["id"],str) or r["id"] in seen: raise ValueError("duplicate or invalid id")
        seen.add(r["id"])
        if type(r["critical_failures"]) is not int or r["critical_failures"]<0: raise ValueError("invalid failures")
        for key in ("quality","cost","latency"):
            v=r[key]
            if type(v) not in (int,float) or not math.isfinite(v) or v<0: raise ValueError("invalid metric")
        if r["quality"]>1: raise ValueError("invalid quality")
        if not r["critical_failures"]: eligible.append(r)
    def dominates(a,b):
        return a["quality"]>=b["quality"] and a["cost"]<=b["cost"] and a["latency"]<=b["latency"] and (a["quality"]>b["quality"] or a["cost"]<b["cost"] or a["latency"]<b["latency"])
    return sorted([r["id"] for r in eligible if not any(dominates(a,r) for a in eligible)],key=str)

def source_overlap(claims):
    """Detect shared declared source IDs; not a proof of statistical independence."""
    if not isinstance(claims,list) or len(claims)>200: raise ValueError("invalid claims")
    by_source={}; agents=set()
    for c in claims:
        agent=c["agent"]; sources=c["sources"]
        if not isinstance(agent,str) or not agent or agent in agents or not isinstance(sources,list) or len(sources)>100 or any(not isinstance(s,str) or not s for s in sources): raise ValueError("invalid source declarations")
        agents.add(agent)
        for source in set(sources): by_source.setdefault(source,set()).add(agent)
    return {"agents":len(agents),"unique_sources":len(by_source),"shared":[{"source":s,"agents":sorted(a)} for s,a in sorted(by_source.items()) if len(a)>1],"independence_proven":False}

class Observatory:
    def __init__(self,k): self.k=k
    def snapshot(self,actor):
        operator(actor)
        with self.k.tx() as db:
            factory=Factory(self.k); factory.install(db)
            counts={}
            for table in ("factory_genome","factory_suite","factory_trial"):
                counts[table]=0
                for row in db.execute("SELECT id,body FROM "+table):
                    if digest(json.loads(row["body"]))!=row["id"]: raise Conflict("factory integrity failure")
                    counts[table]+=1
            events=0; head="0"*64; failures={}; completed=0; actors=set()
            for row,p in verified_events(db):
                events+=1; head=row["hash"]
                if row["kind"]=="task.claimed": actors.add(row["actor"])
                if row["kind"]=="task.completed" and p.get("status") in ("done","verification"): completed+=1
                if row["kind"] in ("lease.expired","task.evidence_invalidated","task.budget_exhausted","task.inference_budget_exhausted") or row["kind"]=="task.completed" and p.get("status") in ("failed","uncertain"):
                    key=row["kind"]+":"+str(p.get("status","observed"))
                    failures[key]=failures.get(key,0)+1
            statuses={r[0]:r[1] for r in db.execute("SELECT status,count(*) FROM task GROUP BY status")}
            body={"records":counts,"task_states":statuses,"journal_events":events,"journal_head":head,"reported_successes":completed,"claiming_identities":len(actors),"failure_classes":failures,"performance_proven":False}
            return {"id":digest(body),**body}
    def lineage(self,genome,actor):
        operator(actor)
        with self.k.tx() as db:
            f=Factory(self.k); f.install(db); stack=[genome]; seen={}
            while stack:
                g=stack.pop()
                if g in seen: continue
                if len(seen)>=1000: raise Conflict("lineage limit")
                body=f.load(db,"factory_genome",g)
                seen[g]={"name":body["name"],"parents":body["parents"],"authority":body["authority"]}
                stack.extend(body["parents"])
            return {"root":genome,"nodes":seen}
