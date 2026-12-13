"""Atomic local research triage. No automatic nomination, release or external dispatch."""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .research_outbox import ResearchOutbox

class ResearchConsumer:
    def __init__(self,k):self.k=k
    def install(self,db):
        ResearchOutbox(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS research_inbox(event TEXT PRIMARY KEY REFERENCES research_outbox(id),body TEXT NOT NULL,hash TEXT NOT NULL)")
    def consume(self,event,fence,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            row=db.execute("SELECT * FROM research_outbox WHERE id=?",(event,)).fetchone()
            if not row:raise Missing("event absent")
            payload=json.loads(row["body"])
            if digest(payload)!=event:raise Conflict("event integrity")
            old=db.execute("SELECT body,hash FROM research_inbox WHERE event=?",(event,)).fetchone()
            if old:
                body=json.loads(old["body"])
                if digest(body)!=old["hash"] or body["event"]!=event or row["state"]!="done":raise Conflict("inbox integrity")
                if row["fence"]!=fence:raise Conflict("stale delivery")
                return {"id":old["hash"],**body,"replayed":True}
            if row["state"]!="leased" or row["fence"]!=fence or row["expires"]<=self.k.clock():raise Conflict("stale delivery")
            kind,ref=payload["kind"],payload["reference"]
            if kind=="gepa.completed":
                item=db.execute("SELECT body FROM gepa_campaign WHERE id=?",(ref,)).fetchone()
                if not item:raise Missing("campaign absent")
                campaign=json.loads(item[0])
                if digest(campaign)!=ref:raise Conflict("campaign integrity")
                action="consider_nomination" if campaign["report"]["superiority_signal"] else "review_negative_result"
            elif kind in ("gepa.failed","treasury.failed","methodology.failed"):
                item=db.execute("SELECT report FROM experiment_holdout WHERE suite=?",(ref,)).fetchone()
                scope={"treasury.failed":"Treasury failed; holdout retired","methodology.failed":"Methodology failed; holdout retired","gepa.failed":"GEPA failed; holdout retired"}[kind]
                if not item or json.loads(item[0]).get("scope")!=scope:raise Conflict("failure receipt absent")
                action="review_failed_research"
            elif kind=="incident.research_required":
                from .incident_research import IncidentResearch
                IncidentResearch(self.k).install(db)
                item=db.execute("SELECT body FROM incident_research WHERE id=?",(ref,)).fetchone()
                if not item or digest(json.loads(item[0]))!=ref:raise Conflict("incident class integrity")
                action="design_controlled_incident_experiment"
            elif kind in ("flywheel.selected","flywheel.requalification_required"):
                from .flywheel import Flywheel
                f=Flywheel(self.k);f.install(db);f.load(db,ref)
                if kind=="flywheel.requalification_required":
                    if not db.execute("SELECT 1 FROM flywheel_incident WHERE receipt=?",(ref,)).fetchone():raise Conflict("incident absent")
                    action="review_requalification"
                else:action="review_research_selection"
            else:raise Conflict("unsupported research event")
            body={"event":event,"kind":kind,"reference":ref,"action":action,"authority":"none","deployment_authorized":False}
            h=digest(body)
            db.execute("INSERT INTO research_inbox VALUES (?,?,?)",(event,canonical(body),h))
            db.execute("UPDATE research_outbox SET state='done' WHERE id=?",(event,))
            self.k.event(db,actor,"research.triaged",{"event":event,"receipt":h,"action":action})
            return {"id":h,**body,"replayed":False}
    def inventory(self,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);out=[]
            for r in db.execute("SELECT event,body,hash FROM research_inbox ORDER BY rowid DESC LIMIT 100"):
                b=json.loads(r["body"])
                if digest(b)!=r["hash"] or b["event"]!=r["event"]:raise Conflict("inbox integrity")
                out.append({"id":r["hash"],**b})
            return out
