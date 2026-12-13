"""Live qualification propagation across mission DAGs and bounded containment sweeps.

Historical successful work is preserved. Pending descendants cannot consume
a now-invalid compiled ancestor. Sweeps fence local state, not remote actions.
"""
import json
from .core import Conflict,Missing,Forbidden,digest
from .compiled_execution import CompiledExecution
from .qualification_lock import QualificationLock

ACTIVE=("queued","approval","running","verification")

def ancestors(k,db,t):
    pending=list(json.loads(t["spec"])["depends_on"]);seen=set()
    while pending:
        tid=pending.pop()
        if tid in seen:continue
        if len(seen)>=32:raise Conflict("mission ancestry bound")
        seen.add(tid);row=k.task(db,t["mission"],tid)
        pending.extend(json.loads(row["spec"])["depends_on"])
        yield row

def guard_ancestors(k,db,t):
    c=CompiledExecution(k)
    for row in ancestors(k,db,t):
        c.guard(db,row)

def sweep(k,actor,limit=50,after=""):
    if actor!="operator":raise Forbidden("operator only")
    if type(limit) is not int or not 1<=limit<=100 or not isinstance(after,str) or len(after)>64:raise ValueError("pagination")
    with k.tx() as db:
        c=CompiledExecution(k);c.install(db)
        q=QualificationLock(k);q.install(db)
        missions=db.execute("""SELECT mission FROM (SELECT mission FROM compiled_task UNION SELECT mission FROM qualification_lock)
            WHERE mission>? ORDER BY mission LIMIT ?""",(after,limit+1)).fetchall()
        changed=[];invalid=[]
        for record in missions[:limit]:
            mid=record[0];rows=db.execute("SELECT * FROM task WHERE mission=? ORDER BY id",(mid,)).fetchall()
            if len(rows)>32:raise Conflict("mission bound")
            bad=set()
            try:q.guard(db,mid)
            except (Conflict,Missing,Forbidden):bad.update(r["id"] for r in rows)
            for r in rows:
                try:c.guard(db,r)
                except (Conflict,Missing,Forbidden):bad.add(r["id"])
            if not bad:continue
            invalid.append(mid)
            impacted=set(bad)
            while True:
                new=impacted|{r["id"] for r in rows if impacted.intersection(json.loads(r["spec"])["depends_on"])}
                if new==impacted:break
                impacted=new
            for r in rows:
                if r["id"] not in impacted or r["status"] not in ACTIVE:continue
                effect=json.loads(r["spec"])["effect"]
                status="uncertain" if effect!="read" and r["status"] in ("running","verification") else "blocked"
                db.execute("UPDATE task SET status=?,lease=NULL,expiry=NULL WHERE mission=? AND id=?",(status,mid,r["id"]))
                event={"mission":mid,"task":r["id"],"previous_status":r["status"],"status":status,"reason":"qualification dependency unavailable"}
                k.event(db,actor,"qualification.task_contained",event);changed.append(event)
        k._reconcile(db)
        body={"checked":len(missions[:limit]),"invalid_missions":invalid,"contained":changed,"next_after":missions[limit-1][0] if len(missions)>limit else None,"remote_cancellation":False}
        return {"id":digest(body),**body}
