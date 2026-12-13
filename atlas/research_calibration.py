"""Preregistered forecast scoring for allocation-bound research delivery.

The outcome is at least one Treasury release by a frozen deadline, not
scientific truth or profitability. Nonexecution is a delivery miss, separately
identified. Operator predictions are not derived from Wilson weights.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .methodology_allocation import MethodologyAllocation
from .treasury import Treasury
from .lab import verified_events

def brier(rows):
    if not rows:return None
    return sum((r["forecast_bps"]-10000*int(r["released_by_deadline"]))**2 for r in rows)/(len(rows)*100000000)

class ResearchCalibration:
    def __init__(self,k):self.k=k
    def install(self,db):
        MethodologyAllocation(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS research_forecast(id TEXT PRIMARY KEY,plan TEXT UNIQUE NOT NULL,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS research_forecast_suite(suite TEXT PRIMARY KEY,forecast TEXT NOT NULL REFERENCES research_forecast(id))")
        db.execute("CREATE TABLE IF NOT EXISTS research_forecast_score(forecast TEXT PRIMARY KEY REFERENCES research_forecast(id),id TEXT UNIQUE NOT NULL,body TEXT NOT NULL)")
    def freeze(self,plan,predictions,horizon,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            return self.freeze_in_tx(db,plan,predictions,horizon,actor)
    def freeze_in_tx(self,db,plan,predictions,horizon,actor):
        if actor!="operator":raise Forbidden("operator only")
        if type(horizon) is not int or not 60<=horizon<=30*86400:raise ValueError("forecast horizon seconds")
        if not isinstance(predictions,dict) or any(type(v) is not int or not 0<=v<=10000 for v in predictions.values()):raise ValueError("probability basis points")
        self.install(db);p=MethodologyAllocation(self.k).load(db,plan)
        if not p["selected"] or set(predictions)!=set(p["selected"]):raise ValueError("predictions must cover every selected suite")
        if db.execute("SELECT 1 FROM research_forecast WHERE plan=?",(plan,)).fetchone():raise Conflict("forecast immutable")
        for suite in p["selected"]:
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone() or db.execute("SELECT 1 FROM research_forecast_suite WHERE suite=?",(suite,)).fetchone():raise Conflict("forecast cohort already consumed or predicted")
        now=self.k.clock()
        head="0"*64
        for row,_ in verified_events(db):head=row["hash"]
        body={"plan":plan,"predictions":predictions,"created":now,"deadline":now+horizon,"journal_head":head,"target":"at least one allocation-bound Treasury release by deadline","authority":"none"}
        key=digest(body);db.execute("INSERT INTO research_forecast VALUES (?,?,?)",(key,plan,canonical(body)))
        db.executemany("INSERT INTO research_forecast_suite VALUES (?,?)",[(s,key) for s in sorted(predictions)])
        self.k.event(db,actor,"research.forecast_frozen",{"id":key,"plan":plan})
        return {"id":key,**body}
    def score(self,forecast,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);row=db.execute("SELECT plan,body FROM research_forecast WHERE id=?",(forecast,)).fetchone()
            if not row:raise Missing("forecast absent")
            f=json.loads(row["body"])
            if digest(f)!=forecast or f["plan"]!=row["plan"]:raise Conflict("forecast integrity")
            if self.k.clock()<f["deadline"]:raise Conflict("forecast horizon not closed")
            old=db.execute("SELECT id,body FROM research_forecast_score WHERE forecast=?",(forecast,)).fetchone()
            if old:
                b=json.loads(old["body"])
                if digest(b)!=old["id"] or b["forecast"]!=forecast:raise Conflict("score integrity")
                return {"id":old["id"],**b}
            plan=MethodologyAllocation(self.k).load(db,f["plan"]);t=Treasury(self.k)
            if set(plan["selected"])!=set(f["predictions"]):raise Conflict("forecast plan binding")
            started=set();allocation_started=set();completed={};released=set();anchor=f["journal_head"]=="0"*64;frozen=False;head="0"*64
            for event,p in verified_events(db):
                head=event["hash"]
                if event["hash"]==f["journal_head"]:anchor=True
                if event["kind"]=="research.forecast_frozen" and p.get("id")==forecast:
                    if not anchor or frozen or event["prev"]!=f["journal_head"] or p.get("plan")!=f["plan"]:raise Conflict("forecast journal binding")
                    frozen=True;continue
                if not frozen or event["ts"]>f["deadline"]:continue
                if event["kind"]=="gepa.reserved" and p.get("suite") in f["predictions"]:
                    started.add(p["suite"])
                    if p.get("allocation")==f["plan"]:allocation_started.add(p["suite"])
                if event["kind"]=="gepa.executed" and p.get("suite") in f["predictions"]:
                    r=db.execute("SELECT body FROM gepa_campaign WHERE id=?",(p["id"],)).fetchone()
                    if not r:raise Missing("campaign absent")
                    c=json.loads(r[0])
                    if digest(c)!=p["id"] or c["suite"]!=p["suite"]:raise Conflict("campaign integrity")
                    if c.get("allocation")==f["plan"]:
                        completed[p["id"]]=p["suite"]
                        allocation_started.add(p["suite"])
                if event["kind"]=="treasury.released":
                    a=t.load(db,"treasury_release",p["id"])
                    r=t.load(db,"treasury_reproduction",a["reproduction"])
                    n=t.load(db,"treasury_nomination",r["nomination"])
                    if n["campaign"] in completed and r["report"]["superiority_signal"]:released.add(completed[n["campaign"]])
            if not frozen:raise Conflict("forecast journal event missing")
            rows=[{"suite":s,"forecast_bps":v,"released_by_deadline":s in released,"execution_observed":s in started,"allocation_started":s in allocation_started,"allocation_completed":s in completed.values()} for s,v in sorted(f["predictions"].items())]
            body={"forecast":forecast,"plan":f["plan"],"rows":rows,"brier_score":brier(rows),"released":len(released),"not_started":sum(not r["execution_observed"] for r in rows),"journal_head":head,"scope":"frozen horizon delivery forecast; no causal or monetary claim"}
            key=digest(body);db.execute("INSERT INTO research_forecast_score VALUES (?,?,?)",(forecast,key,canonical(body)))
            self.k.event(db,actor,"research.forecast_scored",{"forecast":forecast,"id":key,"deadline":f["deadline"]})
            return {"id":key,**body}
