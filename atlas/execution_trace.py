"""Journal-backed redacted mission trace and independent result projection checks."""
import json
from .core import digest,Forbidden,Conflict,Missing
from .lab import verified_events

def trace(k,mission,actor):
    if actor!="operator":raise Forbidden("operator only")
    with k.tx() as db:
        if not db.execute("SELECT 1 FROM mission WHERE id=?",(mission,)).fetchone():raise Missing("mission absent")
        tasks={r["id"]:dict(r) for r in db.execute("SELECT * FROM task WHERE mission=?",(mission,))}
        latest={};claims={i:0 for i in tasks};events=[];created=0
        for row,p in verified_events(db):
            if row["kind"]=="mission.created" and p.get("id")==mission:
                created+=1
            elif p.get("mission")!=mission:continue
            tid=p.get("task")
            if tid is not None and tid not in tasks:raise Conflict("unknown trace task")
            if row["kind"]=="task.claimed":
                claims[tid]+=1
                if claims[tid]!=p["attempt"] or p["spec_hash"]!=tasks[tid]["hash"]:raise Conflict("claim trace mismatch")
            if tid is not None and "result_hash" in p:latest[tid]=p["result_hash"]
            if len(events)>=10000:raise Conflict("trace bound exceeded")
            events.append({"seq":row["seq"],"hash":row["hash"],"kind":row["kind"],"task":tid,"attempt":p.get("attempt")})
        if created!=1:raise Conflict("mission creation provenance")
        for tid,t in tasks.items():
            if digest(json.loads(t["spec"]))!=t["hash"] or claims[tid]!=t["attempt"]:raise Conflict("task projection mismatch")
            if t["result"] is not None and digest(json.loads(t["result"]))!=latest.get(tid):raise Conflict("result projection mismatch")
            if t["result"] is None and tid in latest:raise Conflict("missing result projection")
        body={"mission":mission,"events":events,"tasks":{i:{"attempts":claims[i],"status":t["status"],"result_hash":latest.get(i)} for i,t in sorted(tasks.items())},"scope":"local journal and result hash projection; not distributed tracing or provider verification","deployment_authorized":False}
        return {"id":digest(body),**body}
