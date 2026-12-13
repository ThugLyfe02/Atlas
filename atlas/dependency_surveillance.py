"""Durable local containment schedule, with atomic page effects and cursor.

A trusted supervisor must invoke tick. No daemon or remote cancellation is implied.
"""
import argparse
import json
import math
import time
from .core import Kernel,Conflict,Forbidden
from .dependency_fence import sweep_in_tx

class DependencySurveillance:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS dependency_schedule(slot INTEGER PRIMARY KEY CHECK(slot=1),enabled INTEGER NOT NULL,interval_seconds INTEGER NOT NULL,due REAL NOT NULL,cursor TEXT NOT NULL,generation INTEGER NOT NULL,cycles INTEGER NOT NULL)")
    def configure(self,enabled,interval_seconds,expected_generation,actor):
        if actor!="operator":raise Forbidden("operator only")
        if type(enabled) is not bool or type(interval_seconds) is not int or not 1<=interval_seconds<=86400 or type(expected_generation) is not int or expected_generation<0:raise ValueError("schedule bounds")
        with self.k.tx() as db:
            self.install(db);old=db.execute("SELECT * FROM dependency_schedule WHERE slot=1").fetchone()
            if (old["generation"] if old else 0)!=expected_generation:raise Conflict("schedule generation changed")
            now=self.k.clock()
            if not math.isfinite(now):raise Conflict("invalid clock")
            generation=expected_generation+1
            db.execute("INSERT INTO dependency_schedule VALUES (1,?,?,?,?,?,?) ON CONFLICT(slot) DO UPDATE SET enabled=excluded.enabled,interval_seconds=excluded.interval_seconds,due=excluded.due,cursor=excluded.cursor,generation=excluded.generation",(int(enabled),interval_seconds,now,"",generation,old["cycles"] if old else 0))
            self.k.event(db,actor,"dependency.schedule_configured",{"generation":generation,"enabled":enabled,"interval_seconds":interval_seconds})
            return {"generation":generation,"enabled":enabled}
    def tick(self,actor,limit=50):
        if actor!="operator":raise Forbidden("operator only")
        if type(limit) is not int or not 1<=limit<=100:raise ValueError("page bound")
        with self.k.tx() as db:
            self.install(db);row=db.execute("SELECT * FROM dependency_schedule WHERE slot=1").fetchone()
            if not row or not row["enabled"]:return {"status":"disabled"}
            now=self.k.clock()
            if not math.isfinite(now):raise Conflict("invalid clock")
            if now<row["due"]:return {"status":"not_due","next_due":row["due"]}
            result=sweep_in_tx(self.k,db,actor,limit,row["cursor"])
            end=result["next_after"] is None
            due=now+row["interval_seconds"] if end else now
            cycles=row["cycles"]+int(end)
            db.execute("UPDATE dependency_schedule SET due=?,cursor=?,cycles=? WHERE slot=1",(due,result["next_after"] or "",cycles))
            self.k.event(db,actor,"dependency.schedule_swept",{"generation":row["generation"],"checked":result["checked"],"contained":len(result["contained"]),"cycles":cycles})
            return {**result,"status":"swept","next_due":due,"cycles":cycles}
    def status(self,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);row=db.execute("SELECT * FROM dependency_schedule WHERE slot=1").fetchone()
            return dict(row) if row else {"enabled":False,"generation":0}

def main():
    p=argparse.ArgumentParser();p.add_argument("--db",required=True);p.add_argument("--ticks",type=int,default=1);p.add_argument("--sleep",type=int,default=5);a=p.parse_args()
    if not 1<=a.ticks<=10000 or not 1<=a.sleep<=3600:p.error("bounded supervisor invocation")
    s=DependencySurveillance(Kernel(a.db))
    for i in range(a.ticks):
        print(json.dumps(s.tick("operator")),flush=True)
        if i+1<a.ticks:time.sleep(a.sleep)
if __name__=="__main__":main()
