"""Bounded local consumer runtime; poison events are fenced and quarantined."""
import argparse
import json
import time
from .core import Kernel,Conflict,Forbidden,Missing,canonical,digest
from .research_outbox import ResearchOutbox
from .research_consumer import ResearchConsumer

class ResearchRunner:
    def __init__(self,k):self.k=k
    def install(self,db):
        ResearchOutbox(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS research_dead_letter(event TEXT PRIMARY KEY REFERENCES research_outbox(id),body TEXT NOT NULL,hash TEXT NOT NULL)")
    def tick(self,limit,actor):
        if actor!="operator":raise Forbidden("operator only")
        if type(limit) is not int or not 1<=limit<=100:raise ValueError("bounded batch")
        o=ResearchOutbox(self.k);c=ResearchConsumer(self.k)
        results=[]
        for _ in range(limit):
            lease=o.claim(30,actor)
            if lease is None:break
            try:
                r=c.consume(lease["id"],lease["fence"],actor)
                results.append({"event":lease["id"],"status":"triaged","receipt":r["id"]})
            except (Conflict,Missing,ValueError,KeyError,TypeError):
                # Keep malformed or unsupported events for operator inspection, not infinite retries.
                with self.k.tx() as db:
                    self.install(db)
                    row=db.execute("SELECT * FROM research_outbox WHERE id=?",(lease["id"],)).fetchone()
                    if not row or row["state"]!="leased" or row["fence"]!=lease["fence"] or row["expires"]<=self.k.clock():raise Conflict("delivery changed")
                    body={"event":lease["id"],"attempt":lease["attempt"],"reason":"triage validation failed","authority":"none"}
                    h=digest(body)
                    db.execute("INSERT INTO research_dead_letter VALUES (?,?,?)",(lease["id"],canonical(body),h))
                    db.execute("UPDATE research_outbox SET state='quarantined' WHERE id=?",(lease["id"],))
                    self.k.event(db,actor,"research.quarantined",{"event":lease["id"],"receipt":h})
                    results.append({"event":lease["id"],"status":"quarantined","receipt":h})
        return {"processed":len(results),"results":results,"deployment_authorized":False}
    def quarantine(self,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);out=[]
            for row in db.execute("SELECT * FROM research_dead_letter ORDER BY rowid DESC LIMIT 100"):
                body=json.loads(row["body"])
                if digest(body)!=row["hash"] or body["event"]!=row["event"]:raise Conflict("dead letter integrity")
                out.append({"id":row["hash"],**body})
            return out

def main():
    p=argparse.ArgumentParser();p.add_argument("--db",required=True);p.add_argument("--ticks",type=int,default=1);p.add_argument("--limit",type=int,default=20);p.add_argument("--interval",type=int,default=5);a=p.parse_args()
    if not 1<=a.ticks<=10000 or not 1<=a.interval<=3600 or not 1<=a.limit<=100:p.error("bounded runtime")
    r=ResearchRunner(Kernel(a.db))
    for i in range(a.ticks):
        print(json.dumps(r.tick(a.limit,"operator")),flush=True)
        if i+1<a.ticks:time.sleep(a.interval)
if __name__=="__main__":main()
