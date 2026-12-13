"""Read-only mission decision replay and projection integrity, not remote execution."""
import json
from .core import digest,Forbidden,Conflict,Missing,normalize
from .lab import verified_events
from .evolution import decision,validate

def replay(k,mission,policy,actor):
    if actor!="operator":raise Forbidden("operator only")
    policy=validate(policy)
    with k.tx() as db:
        m=db.execute("SELECT * FROM mission WHERE id=?",(mission,)).fetchone()
        if not m:raise Missing("mission absent")
        tasks={}
        for r in db.execute("SELECT * FROM task WHERE mission=?",(mission,)):
            s=json.loads(r["spec"])
            if digest(s)!=r["hash"] or s["id"]!=r["id"]:raise Conflict("task integrity")
            tasks[r["id"]]=dict(spec=s,hash=r["hash"],status=r["status"],attempt=r["attempt"])
        spec={"goal":m["goal"],"tasks":[tasks[i]["spec"] for i in sorted(tasks)]}
        budget=db.execute("SELECT cap,used FROM mission_budget WHERE mission=?",(mission,)).fetchone()
        if budget:spec["attempt_budget"]=budget["cap"]
        if digest(normalize(spec))!=m["hash"]:raise Conflict("mission integrity")
        events=[];shadow=[];claims={i:0 for i in tasks};created=0
        for r,p in verified_events(db):
            if r["kind"]=="mission.created" and p.get("id")==mission:
                if p["spec_hash"]!=m["hash"] or p["task_count"]!=len(tasks):raise Conflict("mission journal mismatch")
                created+=1
            elif p.get("mission")!=mission:continue
            kind=r["kind"];tid=p.get("task")
            if tid is not None and tid not in tasks:raise Conflict("unknown journal task")
            if kind=="task.claimed":
                if p["spec_hash"]!=tasks[tid]["hash"] or p["attempt"]!=claims[tid]+1:raise Conflict("claim sequence mismatch")
                claims[tid]+=1
            if kind=="lease.expired":
                if p["attempt"]!=claims[tid] or p["effect"]!=tasks[tid]["spec"]["effect"]:raise Conflict("lease replay mismatch")
                proposed=decision(policy,p["effect"],p["attempt"],p["evidence_valid"])
                shadow.append({"event":r["hash"],"task":tid,"observed":p["status"],"candidate":proposed,"changed":proposed!=p["status"]})
            if len(events)>=10000:raise Conflict("mission replay bound")
            events.append({"hash":r["hash"],"kind":kind,"task":tid})
        if created!=1 or any(claims[i]!=tasks[i]["attempt"] for i in tasks):raise Conflict("journal/projection mismatch")
        if budget and sum(claims.values())!=budget["used"]:raise Conflict("budget projection mismatch")
        body={"mission":mission,"spec_hash":m["hash"],"events":events,"claims":claims,"shadow":shadow,"changed_decisions":sum(x["changed"] for x in shadow),"scope":"local claim history and recovery decision replay; not complete state reconstruction","deployment_authorized":False}
        return {"id":digest(body),**body}
