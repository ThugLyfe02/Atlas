"""Durable local CRM operations and bounded autonomous internal work.
No external messaging, enrichment, spending, account mutation or upstream sync.
"""
import json
import math
import re
from .core import canonical,digest,identifier,require_text,Forbidden,Conflict,Missing

STAGES=("new","qualified","active","won","lost")
def operator(actor):
    if actor!="operator": raise Forbidden("operator only")

class CRM:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS crm_opportunity(id TEXT PRIMARY KEY, body TEXT NOT NULL, revision INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS crm_work(id TEXT PRIMARY KEY, opportunity TEXT NOT NULL REFERENCES crm_opportunity(id), revision INTEGER NOT NULL, kind TEXT NOT NULL, state TEXT NOT NULL, result TEXT, UNIQUE(opportunity,revision,kind))")
        db.execute("CREATE TABLE IF NOT EXISTS crm_policy(slot INTEGER PRIMARY KEY CHECK(slot=1), enabled INTEGER NOT NULL, max_per_tick INTEGER NOT NULL, total_cap INTEGER NOT NULL, used INTEGER NOT NULL)")
    def configure(self,enabled,max_per_tick,total_cap,actor):
        operator(actor)
        if type(enabled) is not bool or type(max_per_tick) is not int or type(total_cap) is not int or not 1<=max_per_tick<=100 or not 1<=total_cap<=100000: raise ValueError("invalid autonomy policy")
        with self.k.tx() as db:
            self.install(db)
            old=db.execute("SELECT used FROM crm_policy WHERE slot=1").fetchone()
            used=old[0] if old else 0
            if total_cap<used: raise Conflict("cap below consumed work")
            db.execute("INSERT INTO crm_policy VALUES(1,?,?,?,?) ON CONFLICT(slot) DO UPDATE SET enabled=excluded.enabled,max_per_tick=excluded.max_per_tick,total_cap=excluded.total_cap",(int(enabled),max_per_tick,total_cap,used))
            self.k.event(db,actor,"crm.policy",{"enabled":enabled,"max_per_tick":max_per_tick,"total_cap":total_cap})
        return {"enabled":enabled,"used":used,"total_cap":total_cap}
    def put(self,opportunity,expected_revision,body,actor):
        operator(actor); identifier(opportunity)
        if type(expected_revision) is not int or expected_revision<0: raise ValueError("invalid revision")
        if not isinstance(body,dict) or set(body)!={"title","stage","objective","value_units","confidence","due_at"}: raise ValueError("invalid opportunity schema")
        title=require_text(body["title"],"title",200); objective=require_text(body["objective"],"objective",4000)
        if body["stage"] not in STAGES or type(body["value_units"]) is not int or not 0<=body["value_units"]<=10**9: raise ValueError("invalid stage or value")
        if type(body["confidence"]) not in (float,int) or not math.isfinite(body["confidence"]) or not 0<=body["confidence"]<=1: raise ValueError("invalid confidence")
        due=body["due_at"]
        if due is not None and (type(due) not in (float,int) or not math.isfinite(due) or due<0): raise ValueError("invalid due date")
        body={**body,"title":title,"objective":objective}
        with self.k.tx() as db:
            self.install(db)
            old=db.execute("SELECT revision FROM crm_opportunity WHERE id=?",(opportunity,)).fetchone()
            revision=old[0] if old else 0
            if revision!=expected_revision: raise Conflict("stale opportunity")
            db.execute("INSERT INTO crm_opportunity VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body,revision=excluded.revision",(opportunity,canonical(body),revision+1))
            db.execute("UPDATE crm_work SET state='superseded' WHERE opportunity=? AND state='done'",(opportunity,))
            self.k.event(db,actor,"crm.updated",{"opportunity":opportunity,"revision":revision+1,"hash":digest(body)})
        return {"id":opportunity,"revision":revision+1}
    def tick(self,actor):
        # Trusted host scheduler is the only unattended caller; no user-supplied instructions execute.
        if actor not in ("operator","crm-scheduler"): raise Forbidden("scheduler only")
        with self.k.tx() as db:
            self.install(db)
            p=db.execute("SELECT * FROM crm_policy WHERE slot=1").fetchone()
            if not p or not p["enabled"]: return {"status":"disabled","completed":0}
            limit=min(p["max_per_tick"],p["total_cap"]-p["used"])
            if limit<=0: return {"status":"budget_exhausted","completed":0}
            rows=[]
            for r in db.execute("SELECT * FROM crm_opportunity"):
                b=json.loads(r["body"])
                if b["stage"] in ("won","lost"): continue
                overdue=b["due_at"] is not None and b["due_at"]<=self.k.clock()
                priority=b["value_units"]*b["confidence"]
                rows.append((not overdue,-priority,r["id"],r,b))
            completed=[]
            for _,__,oid,r,b in sorted(rows,key=lambda x:x[:3]):
                if len(completed)>=limit: break
                kind="internal_review"
                wid=digest([oid,r["revision"],kind])
                if db.execute("SELECT 1 FROM crm_work WHERE id=?",(wid,)).fetchone(): continue
                missing=[]
                if b["confidence"]<.5: missing.append("validate assumptions")
                if b["due_at"] is None: missing.append("establish milestone")
                if b["stage"]=="new": missing.append("qualify opportunity")
                result={"objective":b["objective"],"priority_estimate":b["value_units"]*b["confidence"],"overdue":b["due_at"] is not None and b["due_at"]<=self.k.clock(),"recommended_internal_steps":missing or ["review progress against objective"],"source_revision":r["revision"],"external_actions":0,"trust":"deterministic internal review, not verified commercial outcome"}
                db.execute("INSERT INTO crm_work VALUES(?,?,?,?,?,?)",(wid,oid,r["revision"],kind,"done",canonical(result)))
                self.k.event(db,actor,"crm.internal_review",{"work":wid,"opportunity":oid,"revision":r["revision"],"result_hash":digest(result)})
                completed.append(wid)
            db.execute("UPDATE crm_policy SET used=used+? WHERE slot=1",(len(completed),))
            return {"status":"ok","completed":len(completed),"work":completed,"remaining":p["total_cap"]-p["used"]-len(completed)}
    def inventory(self,actor):
        operator(actor)
        with self.k.tx() as db:
            self.install(db)
            p=db.execute("SELECT * FROM crm_policy WHERE slot=1").fetchone()
            opportunities=[{"id":r["id"],"revision":r["revision"],**json.loads(r["body"])} for r in db.execute("SELECT * FROM crm_opportunity ORDER BY id LIMIT 100")]
            work=[{"id":r["id"],"opportunity":r["opportunity"],"revision":r["revision"],"state":r["state"],"result":json.loads(r["result"])} for r in db.execute("SELECT * FROM crm_work ORDER BY rowid DESC LIMIT 100")]
            return {"policy":dict(p) if p else None,"opportunities":opportunities,"work":work,"external_sync":False}
