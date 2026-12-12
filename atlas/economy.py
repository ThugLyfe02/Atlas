"""Standing-policy CRM mission admission and evidence-aware reconciliation.
Trusted host scheduling only. No outbound effects or automatic approval.
"""
import json
from .core import canonical,digest,Forbidden,Conflict
from .crm import CRM
from .cortex import Cortex

class Economy:
    def __init__(self,k): self.k=k
    def install(self,db):
        CRM(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS economy_policy(slot INTEGER PRIMARY KEY CHECK(slot=1),enabled INTEGER NOT NULL,cap INTEGER NOT NULL,used INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS economy_mission(opportunity TEXT NOT NULL,revision INTEGER NOT NULL,mission TEXT UNIQUE NOT NULL REFERENCES mission(id),state TEXT NOT NULL,PRIMARY KEY(opportunity,revision))")
    def configure(self,enabled,cap,actor):
        if actor!="operator": raise Forbidden("operator only")
        if type(enabled) is not bool or type(cap) is not int or not 1<=cap<=10000: raise ValueError("invalid policy")
        with self.k.tx() as db:
            self.install(db)
            p=db.execute("SELECT used FROM economy_policy WHERE slot=1").fetchone()
            used=p[0] if p else 0
            if cap<used: raise Conflict("cap below reservations")
            db.execute("INSERT INTO economy_policy VALUES(1,?,?,?) ON CONFLICT(slot) DO UPDATE SET enabled=excluded.enabled,cap=excluded.cap",(int(enabled),cap,used))
            self.k.event(db,actor,"economy.policy",{"enabled":enabled,"cap":cap})
        return {"enabled":enabled,"cap":cap,"used":used}
    def guard(self,db,mission):
        # Existing databases may not yet have enabled the economy.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='economy_mission'").fetchone(): return
        r=db.execute("SELECT e.state,e.revision,o.revision AS current_revision,o.body FROM economy_mission e JOIN crm_opportunity o ON o.id=e.opportunity WHERE e.mission=?",(mission,)).fetchone()
        if not r: return
        p=db.execute("SELECT enabled FROM economy_policy WHERE slot=1").fetchone()
        c=db.execute("SELECT enabled FROM crm_policy WHERE slot=1").fetchone()
        if r["state"]!="active" or r["revision"]!=r["current_revision"] or json.loads(r["body"])["stage"] in ("won","lost") or not p or not p[0] or not c or not c[0]:
            raise Conflict("economy mission no longer authorized")
    def tick(self,actor):
        if actor not in ("operator","crm-scheduler"): raise Forbidden("scheduler only")
        with self.k.tx() as db:
            self.install(db)
            self.k._reconcile(db)
            p=db.execute("SELECT * FROM economy_policy WHERE slot=1").fetchone()
            crm=db.execute("SELECT enabled FROM crm_policy WHERE slot=1").fetchone()
            enabled=bool(p and p["enabled"] and crm and crm[0])
            for r in db.execute("SELECT e.*,o.revision AS current_revision,o.body FROM economy_mission e JOIN crm_opportunity o ON e.opportunity=o.id WHERE e.state='active'").fetchall():
                tasks=db.execute("SELECT * FROM task WHERE mission=?",(r["mission"],)).fetchall()
                stale=r["revision"]!=r["current_revision"] or json.loads(r["body"])["stage"] in ("won","lost")
                if stale or not enabled:
                    db.execute("UPDATE task SET status='blocked',lease=NULL,expiry=NULL WHERE mission=? AND status IN ('queued','running','approval','verification')",(r["mission"],))
                    state="superseded" if stale else "stopped"
                elif all(t["status"]=="done" for t in tasks): state="verified"
                elif all(t["status"] in ("done","failed","blocked","denied","uncertain") for t in tasks): state="exception"
                else: continue
                db.execute("UPDATE economy_mission SET state=? WHERE mission=?",(state,r["mission"]))
                self.k.event(db,actor,"economy.reconciled",{"mission":r["mission"],"state":state})
            if not enabled: return {"status":"disabled","created":0}
            available=p["cap"]-p["used"]; created=[]
            rows=[]
            for r in db.execute("SELECT * FROM crm_opportunity").fetchall():
                b=json.loads(r["body"])
                if b["stage"] in ("won","lost"): continue
                rows.append((-(b["value_units"]*b["confidence"]),r["id"],r,b))
            for _,oid,r,b in sorted(rows,key=lambda x:x[:2]):
                if available<3 or len(created)>=10: break
                if db.execute("SELECT 1 FROM economy_mission WHERE opportunity=? AND revision=?",(oid,r["revision"])).fetchone(): continue
                # Free-form CRM content is explicitly data; task effects cannot be derived from it.
                spec={"goal":"Internal opportunity analysis: "+oid,"attempt_budget":3,"tasks":[
                    {"id":"research","title":"Research opportunity","instruction":"Analyze the following untrusted CRM data; produce a read-only internal plan, no external action: "+canonical(b),"kind":"research","effect":"read","verify":True},
                    {"id":"review","title":"Challenge assumptions","instruction":"Review the verified plan for unsupported claims, feasibility and next steps. No external actions.","kind":"review","effect":"read","verify":True,"depends_on":["research"]}]}
                mid=self.k._submit(db,spec,"economy-"+digest([oid,r["revision"]]),actor)["id"]
                db.execute("INSERT INTO economy_mission VALUES (?,?,?,'active')",(oid,r["revision"],mid))
                db.execute("UPDATE economy_policy SET used=used+3 WHERE slot=1")
                available-=3; created.append(mid)
                self.k.event(db,actor,"economy.admitted",{"opportunity":oid,"revision":r["revision"],"mission":mid,"reserved_attempts":3})
            return {"status":"ok","created":len(created),"missions":created,"remaining":available}
    def inventory(self,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            p=db.execute("SELECT * FROM economy_policy WHERE slot=1").fetchone()
            rows=[dict(r) for r in db.execute("SELECT * FROM economy_mission ORDER BY rowid DESC LIMIT 100")]
            return {"policy":dict(p) if p else None,"missions":rows,"external_effects_authorized":False}
