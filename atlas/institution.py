"""Institutional control plane: journal-derived discovery and bounded research admission.
No external actions, deployment, or claims of independent scientific qualification.
"""
import json
from .core import canonical,digest,Forbidden,Conflict
from .lab import verified_events
from .compounding import Compounding
from .economy import Economy
from .adapter_registry import CONTRACTS

FUNCTIONS={
"discover":"research proposals from verified failure events",
"produce":"factory genomes and local campaigns",
"employ":"economy missions",
"evaluate":"tribunal and comparative studies",
"economize":"attempt reservations",
"preserve":"evidence-linked assets",
"recombine":"factory genome ancestry",
"challenge":"failure-derived research",
"improve":"bounded local campaigns",
"recover":"journal and backup continuity",
"specialize":"comparative studies; model distillation pending",
"govern":"credential-bound review and mission fencing"}
FAILURES={"lease.expired","task.evidence_invalidated","task.budget_exhausted","task.inference_budget_exhausted"}

class Institution:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS institution_policy(slot INTEGER PRIMARY KEY CHECK(slot=1),enabled INTEGER NOT NULL,cap INTEGER NOT NULL,used INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS institution_proposal(id TEXT PRIMARY KEY,body TEXT NOT NULL,mission TEXT UNIQUE REFERENCES mission(id))")
    def configure(self,enabled,cap,actor):
        if actor!="operator": raise Forbidden("operator only")
        if type(enabled) is not bool or type(cap) is not int or not 1<=cap<=10000: raise ValueError("invalid research policy")
        with self.k.tx() as db:
            self.install(db)
            r=db.execute("SELECT used FROM institution_policy WHERE slot=1").fetchone()
            used=r[0] if r else 0
            if cap<used: raise Conflict("cap below reservations")
            db.execute("INSERT INTO institution_policy VALUES(1,?,?,?) ON CONFLICT(slot) DO UPDATE SET enabled=excluded.enabled,cap=excluded.cap",(int(enabled),cap,used))
            self.k.event(db,actor,"institution.policy",{"enabled":enabled,"cap":cap})
        return {"enabled":enabled,"cap":cap,"used":used}
    def guard(self,db,mission):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='institution_proposal' AND type='table'").fetchone(): return
        if not db.execute("SELECT 1 FROM institution_proposal WHERE mission=?",(mission,)).fetchone(): return
        p=db.execute("SELECT enabled FROM institution_policy WHERE slot=1").fetchone()
        if not p or not p[0]: raise Conflict("institution research disabled")
    def tick(self,actor):
        if actor not in ("operator","crm-scheduler"): raise Forbidden("scheduler only")
        with self.k.tx() as db:
            self.install(db)
            p=db.execute("SELECT * FROM institution_policy WHERE slot=1").fetchone()
            if not p or not p["enabled"]: return {"status":"disabled","created":0}
            groups={}
            for row,event in verified_events(db):
                if row["kind"] not in FAILURES: continue
                key=digest([row["kind"],event.get("effect"),event.get("status")])
                g=groups.setdefault(key,{"kind":row["kind"],"effect":event.get("effect"),"status":event.get("status"),"first_event":row["hash"],"count":0})
                g["count"]+=1
            created=[]; available=p["cap"]-p["used"]
            for key,g in sorted(groups.items(),key=lambda x:(-x[1]["count"],x[0])):
                if available<3 or len(created)>=5: break
                if db.execute("SELECT 1 FROM institution_proposal WHERE id=?",(key,)).fetchone(): continue
                body={"failure_class":key,**g,"hypothesis":"A bounded recovery or admission improvement may reduce this failure class.","authority":"read-only"}
                spec={"goal":"Investigate recurring operational failure "+key[:12],"attempt_budget":3,"tasks":[
                    {"id":"research","title":"Analyze failure class","instruction":"Use only authorized evidence. Propose a falsifiable hypothesis, baseline, and bounded test. Metadata: "+canonical(body),"kind":"research","effect":"read","verify":True},
                    {"id":"review","title":"Challenge research design","instruction":"Check controls, confounders and stopping criteria. Do not execute external actions.","kind":"review","effect":"read","verify":True,"depends_on":["research"]}]}
                mid=self.k._submit(db,spec,"institution-"+key,actor)["id"]
                db.execute("INSERT INTO institution_proposal VALUES(?,?,?)",(key,canonical(body),mid))
                db.execute("UPDATE institution_policy SET used=used+3 WHERE slot=1")
                available-=3;created.append(mid)
                self.k.event(db,actor,"institution.research_admitted",{"class":key,"mission":mid,"reserved_attempts":3})
            return {"status":"ok","created":len(created),"missions":created,"remaining":available}
    def snapshot(self,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db); Economy(self.k).install(db); comp=Compounding(self.k);comp.install(db)
            p=db.execute("SELECT * FROM institution_policy WHERE slot=1").fetchone()
            states={}
            for r in db.execute("SELECT state,count(*) AS n FROM economy_mission GROUP BY state"):states[r["state"]]=r["n"]
            usable=unavailable=0
            for r in db.execute("SELECT id FROM compound_asset").fetchall():
                try: comp._check(db,r["id"]);usable+=1
                except Conflict: unavailable+=1
            proposals=[]
            for r in db.execute("SELECT * FROM institution_proposal ORDER BY rowid DESC LIMIT 100"):
                tasks=[x[0] for x in db.execute("SELECT status FROM task WHERE mission=?",(r["mission"],))]
                proposals.append({"id":r["id"],"mission":r["mission"],"body":json.loads(r["body"]),"task_states":tasks})
            return {"functions":FUNCTIONS,"research_policy":dict(p) if p else None,"research_proposals":proposals,"economy_states":states,"usable_assets":usable,"unavailable_assets":unavailable,"adapter_contracts":len(CONTRACTS),"independent_runtime_qualification_proven":False}
