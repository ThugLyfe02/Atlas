"""Transactional incident-to-research projection with bounded cursor and deduplication."""
import json
from .core import canonical,digest,Conflict,Forbidden
from .research_outbox import ResearchOutbox
from .lab import verified_events

KINDS={"lease.expired","task.evidence_invalidated","task.budget_exhausted","task.inference_budget_exhausted","circuit.opened","flywheel.requalification_required"}
class IncidentResearch:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS incident_research_cursor(slot INTEGER PRIMARY KEY CHECK(slot=1),seq INTEGER NOT NULL,head TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS incident_research(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS incident_research_source(seq INTEGER PRIMARY KEY,incident TEXT NOT NULL REFERENCES incident_research(id),event_hash TEXT NOT NULL)")
    def tick(self,limit,actor):
        if actor!="operator":raise Forbidden("operator only")
        if type(limit) is not int or not 1<=limit<=1000:raise ValueError("batch bound")
        with self.k.tx() as db:
            self.install(db)
            cur=db.execute("SELECT seq,head FROM incident_research_cursor WHERE slot=1").fetchone()
            seq,prev=tuple(cur) if cur else (0,"0"*64)
            if seq:
                anchor=db.execute("SELECT hash FROM event WHERE seq=?",(seq,)).fetchone()
                if not anchor or anchor[0]!=prev:raise Conflict("incident cursor anchor missing")
            rows=db.execute("SELECT * FROM event WHERE seq>? ORDER BY seq LIMIT ?",(seq,limit)).fetchall()
            created=0;occurrences=0
            for row in rows:
                p=json.loads(row["payload"])
                expected=digest(dict(ts=row["ts"],actor=row["actor"],kind=row["kind"],payload=p,prev=prev))
                if row["prev"]!=prev or row["hash"]!=expected:raise Conflict("journal integrity")
                seq=row["seq"];prev=row["hash"]
                if row["kind"] not in KINDS:continue
                # Redact arbitrary source values; only known enumerations enter the class.
                effect=p.get("effect");status=p.get("status")
                b={"kind":row["kind"],"effect":effect if effect in ("read","change","send","spend","merge","delete") else None,"status":status if status in ("queued","failed","blocked","uncertain") else None,"authority":"none"}
                key=digest(b)
                if db.execute("INSERT OR IGNORE INTO incident_research VALUES (?,?)",(key,canonical(b))).rowcount:
                    ResearchOutbox(self.k).emit(db,"incident.research_required",key);created+=1
                db.execute("INSERT INTO incident_research_source VALUES (?,?,?)",(seq,key,prev));occurrences+=1
            db.execute("INSERT INTO incident_research_cursor VALUES (1,?,?) ON CONFLICT(slot) DO UPDATE SET seq=excluded.seq,head=excluded.head",(seq,prev))
            return {"scanned":len(rows),"new_classes":created,"occurrences":occurrences,"cursor":seq,"more_possible":len(rows)==limit,"deployment_authorized":False}
    def inventory(self,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);out=[]
            for row in db.execute("SELECT i.id,i.body,count(s.seq) AS n FROM incident_research i JOIN incident_research_source s ON s.incident=i.id GROUP BY i.id ORDER BY n DESC,i.id LIMIT 100"):
                b=json.loads(row["body"])
                if digest(b)!=row["id"]:raise Conflict("incident integrity")
                out.append({"id":row["id"],**b,"occurrences":row["n"]})
            return out
