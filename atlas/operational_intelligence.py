"""Journal-derived operating metrics and bounded capacity planning.

All calculations are local and observational. No autonomous actions, real
provider availability assertions, causal forecasts, or release authority.
"""
import json
from collections import Counter
from .core import digest,canonical,identifier,Forbidden,Conflict,Missing
from .lab import verified_events

class OperationalIntelligence:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS operational_snapshot(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
    def snapshot(self,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            counts=Counter(); backend=Counter(); failures=Counter(); statuses=Counter()
            head="0"*64; events=0
            for r,p in verified_events(db):
                head=r["hash"];events+=1;counts[r["kind"]]+=1
                if r["kind"] in ("lease.expired","task.evidence_invalidated","task.budget_exhausted","task.inference_budget_exhausted"):
                    failures[r["kind"]]+=1
            for r in db.execute("SELECT backend,status,count(*) AS n FROM task GROUP BY backend,status"):
                backend[r["backend"]]+=r["n"];statuses[r["status"]]+=r["n"]
            b=dict(journal_head=head,events=events,event_counts=dict(counts),failure_counts=dict(failures),backend_tasks=dict(backend),task_states=dict(statuses),scope="single workspace; journal and current task projection",independent_verification=False)
            key=digest(b)
            # Do not append snapshot creation to the measured journal: observation alone must not change the input.
            db.execute("INSERT OR IGNORE INTO operational_snapshot VALUES (?,?)",(key,canonical(b)))
            return {"id":key,**b}
    def compare(self,earlier,later,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);out=[]
            for key in (earlier,later):
                r=db.execute("SELECT body FROM operational_snapshot WHERE id=?",(key,)).fetchone()
                if not r:raise Missing("snapshot absent")
                b=json.loads(r[0])
                if digest(b)!=key:raise Conflict("snapshot integrity")
                out.append(b)
            a,b=out
            # Verify that both snapshots are anchored to the current journal, in chronological order.
            positions={"0"*64:0}
            for i,(row,_) in enumerate(verified_events(db),1):
                if row["hash"] in (a["journal_head"],b["journal_head"]):positions[row["hash"]]=i
            if positions.get(a["journal_head"])!=a["events"] or positions.get(b["journal_head"])!=b["events"] or a["events"]>b["events"]:raise Conflict("snapshot journal ancestry mismatch")
            delta={x:b["event_counts"].get(x,0)-a["event_counts"].get(x,0) for x in sorted(set(a["event_counts"])|set(b["event_counts"]))}
            if any(v<0 for v in delta.values()):raise Conflict("nonmonotonic event counts")
            return {"earlier":earlier,"later":later,"event_delta":delta,"failure_delta":{x:delta.get(x,0) for x in sorted(set(a["failure_counts"])|set(b["failure_counts"]))},"causal_attribution":False}
    def capacity(self,asset,actor):
        if actor!="operator":raise Forbidden("operator only")
        from .capital import Capital
        record=Capital(self.k).inspect(asset,actor)
        eligible=[r for r in record["trials"] if r["conditional_economic_signal"]]
        # Do not extrapolate or combine potentially overlapping cohorts.
        return {"asset":asset,"usable":record["usable"],"qualified_trial_count":len(eligible),"cost_saving_range":[min(r["cost_saving"] for r in eligible),max(r["cost_saving"] for r in eligible)] if eligible else None,"forecast_authorized":False}

def simulate_queue(work,scenarios):
    """Deterministic counterfactual capacity simulation in discrete integer ticks.
    Assumes known durations, FIFO arrival order, no preemption or external failures.
    """
    if not isinstance(work,list) or not 1<=len(work)<=2000 or not isinstance(scenarios,list) or not 1<=len(scenarios)<=20:raise ValueError("bounded workload and scenarios")
    seen=set()
    for item in work:
        if not isinstance(item,dict) or set(item)!={"id","arrival","duration"}:raise ValueError("work schema")
        key=identifier(item["id"])
        if key in seen or type(item["arrival"]) is not int or type(item["duration"]) is not int or not 0<=item["arrival"]<=10**9 or not 1<=item["duration"]<=10**6:raise ValueError("invalid workload")
        seen.add(key)
    out=[];seen=set()
    for s in scenarios:
        if not isinstance(s,dict) or set(s)!={"id","workers","cost_per_tick"}:raise ValueError("scenario schema")
        key=identifier(s["id"])
        if key in seen or type(s["workers"]) is not int or type(s["cost_per_tick"]) is not int or not 1<=s["workers"]<=128 or not 0<=s["cost_per_tick"]<=10**6:raise ValueError("invalid scenario")
        seen.add(key);free=[0]*s["workers"];wait=[];finish=[]
        for item in sorted(work,key=lambda x:(x["arrival"],x["id"])):
            i=min(range(len(free)),key=lambda j:(free[j],j));start=max(item["arrival"],free[i])
            free[i]=start+item["duration"];wait.append(start-item["arrival"]);finish.append(free[i])
        out.append({"id":key,"workers":s["workers"],"max_wait":max(wait),"total_wait":sum(wait),"makespan":max(finish)-min(x["arrival"] for x in work),"modeled_busy_cost":sum(x["duration"] for x in work)*s["cost_per_tick"]})
    return {"workload_hash":digest(sorted(work,key=lambda x:x["id"])),"scenarios":out,"scope":"deterministic FIFO model; no calibrated enterprise prediction","deployment_authorized":False}
