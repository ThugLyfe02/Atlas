"""Durable local research event delivery. At-least-once delivery; fenced acknowledgments."""
import json
import secrets
from .core import canonical,digest,Conflict,Forbidden,Missing

class ResearchOutbox:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS research_outbox(id TEXT PRIMARY KEY,body TEXT NOT NULL,state TEXT NOT NULL DEFAULT 'pending',fence TEXT,expires REAL,attempts INTEGER NOT NULL DEFAULT 0)")
    def emit(self,db,kind,reference):
        self.install(db)
        body={"kind":kind,"reference":reference}
        key=digest(body)
        db.execute("INSERT OR IGNORE INTO research_outbox(id,body) VALUES (?,?)",(key,canonical(body)))
        return key
    def claim(self,seconds,actor):
        if actor!="operator":raise Forbidden("operator only")
        if type(seconds) is not int or not 1<=seconds<=300:raise ValueError("lease duration")
        with self.k.tx() as db:
            self.install(db);now=self.k.clock()
            row=db.execute("SELECT * FROM research_outbox WHERE state='pending' OR (state='leased' AND expires<=?) ORDER BY rowid LIMIT 1",(now,)).fetchone()
            if not row:return None
            body=json.loads(row["body"])
            if digest(body)!=row["id"]:raise Conflict("outbox integrity")
            fence=secrets.token_hex(32)
            db.execute("UPDATE research_outbox SET state='leased',fence=?,expires=?,attempts=attempts+1 WHERE id=?",(fence,now+seconds,row["id"]))
            return {"id":row["id"],"body":body,"fence":fence,"attempt":row["attempts"]+1}
    def ack(self,event,fence,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            row=db.execute("SELECT * FROM research_outbox WHERE id=?",(event,)).fetchone()
            if not row:raise Missing("event absent")
            if digest(json.loads(row["body"]))!=event:raise Conflict("outbox integrity")
            if row["state"]=="done" and row["fence"]==fence:return {"acked":True,"replayed":True}
            if row["state"]!="leased" or row["fence"]!=fence or row["expires"]<=self.k.clock():raise Conflict("stale delivery")
            db.execute("UPDATE research_outbox SET state='done' WHERE id=?",(event,))
            return {"acked":True,"replayed":False}
    def status(self,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            return {r[0]:r[1] for r in db.execute("SELECT state,count(*) FROM research_outbox GROUP BY state")}
