"""Bounded persistent local research requalification scheduler.

A tick revalidates research metadata; it never authorizes production execution.
Cursor advancement is idempotent with respect to the flywheel's durable incidents.
"""
import argparse
import json
import time
from .core import Kernel,Forbidden,Conflict
from .flywheel import Flywheel

class RequalificationScheduler:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS requalification_schedule(slot INTEGER PRIMARY KEY CHECK(slot=1), enabled INTEGER NOT NULL, interval_seconds INTEGER NOT NULL, next_due REAL NOT NULL, cursor TEXT NOT NULL, generation INTEGER NOT NULL)")
    def configure(self,enabled,interval_seconds,actor):
        if actor!="operator":raise Forbidden("operator only")
        if type(enabled) is not bool or type(interval_seconds) is not int or not 1<=interval_seconds<=86400:raise ValueError("invalid schedule")
        with self.k.tx() as db:
            self.install(db)
            row=db.execute("SELECT generation FROM requalification_schedule WHERE slot=1").fetchone()
            gen=(row[0] if row else 0)+1
            db.execute("INSERT INTO requalification_schedule VALUES (1,?,?,?,?,?) ON CONFLICT(slot) DO UPDATE SET enabled=excluded.enabled,interval_seconds=excluded.interval_seconds,next_due=excluded.next_due,cursor=excluded.cursor,generation=excluded.generation",(int(enabled),interval_seconds,self.k.clock(),"",gen))
            self.k.event(db,actor,"requalification.configured",{"enabled":enabled,"interval_seconds":interval_seconds,"generation":gen})
            return {"generation":gen,"enabled":enabled}
    def tick(self,actor,limit=100):
        if actor!="operator":raise Forbidden("operator only")
        if type(limit) is not int or not 1<=limit<=1000:raise ValueError("page limit")
        with self.k.tx() as db:
            self.install(db);row=db.execute("SELECT * FROM requalification_schedule WHERE slot=1").fetchone()
            if not row or not row["enabled"]:return {"status":"disabled"}
            if row["next_due"]>self.k.clock():return {"status":"not_due","next_due":row["next_due"]}
            old=dict(row)
        result=Flywheel(self.k).sweep(actor,limit,old["cursor"])
        with self.k.tx() as db:
            row=db.execute("SELECT * FROM requalification_schedule WHERE slot=1").fetchone()
            if not row or dict(row)!=old:raise Conflict("schedule changed; sweep is safe to repeat")
            cursor=result["next_after"] or ""
            due=self.k.clock() if result["next_after"] else self.k.clock()+old["interval_seconds"]
            db.execute("UPDATE requalification_schedule SET cursor=?,next_due=? WHERE slot=1",(cursor,due))
            self.k.event(db,actor,"requalification.swept",{"count":len(result["selections"]),"invalid":sum(not s["usable"] for s in result["selections"]),"generation":old["generation"]})
            return {"status":"swept","next_due":due,**result}
def main():
    p=argparse.ArgumentParser();p.add_argument("--db",required=True);p.add_argument("--ticks",type=int,default=1);p.add_argument("--interval",type=int,default=5);a=p.parse_args()
    if not 1<=a.ticks<=10000 or not 1<=a.interval<=3600:p.error("bounded ticks and interval")
    s=RequalificationScheduler(Kernel(a.db))
    for i in range(a.ticks):
        print(json.dumps(s.tick("operator")),flush=True)
        if i+1<a.ticks:time.sleep(a.interval)
if __name__=="__main__":main()
