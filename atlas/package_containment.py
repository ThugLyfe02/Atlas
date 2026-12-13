"""Atomic local containment of explicitly revoked package dependency graphs.

Preserves completed historical results. Running or awaiting-review external
effects are uncertain, never retried automatically. No remote cancellation.
"""
import json
from .core import Conflict,Forbidden
from .package_inventory import impact_in_tx

def contain(k,db,package,actor):
    affected=impact_in_tx(k,db,package)
    by_mission={}
    for t in affected["tasks"]:
        by_mission.setdefault(t["mission"],set()).add(t["task"])
    changed=[]
    for mid,roots in sorted(by_mission.items()):
        rows=db.execute("SELECT * FROM task WHERE mission=? ORDER BY id",(mid,)).fetchall()
        if len(rows)>32:raise Conflict("mission task bound exceeded")
        specs={r["id"]:json.loads(r["spec"]) for r in rows}
        # Include descendants even when a completed intermediary remains historical.
        impacted=set(roots)
        while True:
            expanded=impacted|{tid for tid,s in specs.items() if impacted.intersection(s["depends_on"])}
            if expanded==impacted:break
            impacted=expanded
        for row in rows:
            tid=row["id"]
            if tid not in impacted or row["status"] not in ("queued","approval","running","verification"):continue
            effect=specs[tid]["effect"]
            status="uncertain" if effect!="read" and row["status"] in ("running","verification") else "blocked"
            db.execute("UPDATE task SET status=?,lease=NULL,expiry=NULL WHERE mission=? AND id=?",(status,mid,tid))
            k.event(db,actor,"package.task_contained",{"package":package,"mission":mid,"task":tid,"previous_status":row["status"],"status":status})
            changed.append({"mission":mid,"task":tid,"status":status})
    k._reconcile(db)
    return {"contained":changed,"remote_cancellation":False}
