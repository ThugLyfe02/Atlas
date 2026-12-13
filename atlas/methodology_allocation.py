"""Bounded evidence-informed research allocation; no inferred causal or financial returns.

Each successful campaign counts at most once, regardless of nominations or
released variants. Pending qualification is reported as unresolved, not failure.
Historical conversion is a conservative descriptive proxy, not a calibrated
forecast. Planning does not reserve resources or execute work.
"""
import json
import math
from .core import canonical,digest,Conflict,Forbidden,Missing
from .treasury import Treasury
from .methodology_selection import MethodologySelection
from .methodology_yield import provenance
from .factory import Factory
from .novelty import Novelty
from .campaign import Campaign
from .research_portfolio import allocate
from .research_admission import ResearchAdmission
from .lab import verified_events

def lower_bound(success,total):
    """Wilson 95% lower bound, reported as integer basis points."""
    if type(success) is not int or type(total) is not int or not 0<=success<=total:raise ValueError("counts")
    if total==0:return 0
    z=1.959963984540054;p=success/total
    return max(0,min(10000,math.floor(10000*(p+z*z/(2*total)-z*math.sqrt(p*(1-p)/total+z*z/(4*total*total)))/(1+z*z/total))))

class MethodologyAllocation:
    def __init__(self,k):self.k=k
    def install(self,db):
        Treasury(self.k).install(db);MethodologySelection(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS methodology_allocation(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS methodology_allocation_observation(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
    def history(self,db):
        self.install(db);t=Treasury(self.k)
        records={};by_selection={};reproductions={};nominations={}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='gepa_campaign'").fetchone():
            rows=db.execute("SELECT id,body FROM gepa_campaign ORDER BY id LIMIT 10001").fetchall()
            if len(rows)>10000:raise Conflict("campaign history bound")
            for row in rows:
                b=json.loads(row["body"])
                if digest(b)!=row["id"]:raise Conflict("campaign integrity")
                p=provenance(db,self.k,b)
                if p is None:continue
                records[row["id"]]={"selection":p["selection"],"release":p["release"],"eligible":b["report"]["superiority_signal"],"released":False,"usable":False,"calls":b["metric_calls"]}
        for row in db.execute("SELECT id FROM treasury_nomination"):
            n=t.load(db,"treasury_nomination",row[0])
            if n["campaign"] in records:nominations[row[0]]=n["campaign"]
        for row in db.execute("SELECT id FROM treasury_reproduction"):
            r=t.load(db,"treasury_reproduction",row[0])
            if r["nomination"] in nominations and r["report"]["superiority_signal"]:reproductions[row[0]]=nominations[r["nomination"]]
        for row in db.execute("SELECT id FROM treasury_release"):
            b=t.load(db,"treasury_release",row[0]);key=reproductions.get(b["reproduction"])
            if key:
                records[key]["released"]=True
                try:t._usable(db,row[0]);records[key]["usable"]=True
                except (Conflict,Missing,Forbidden):pass
        for r in records.values():
            # Aggregate by immutable methodology release, not arbitrary slot generation.
            s=by_selection.setdefault(r["release"],{"completed":0,"eligible":0,"released":0,"usable":0,"unresolved":0,"calls":0})
            s["completed"]+=1;s["eligible"]+=int(r["eligible"]);s["released"]+=int(r["released"]);s["usable"]+=int(r["usable"])
            s["unresolved"]+=int(r["eligible"] and not r["released"]);s["calls"]+=r["calls"]
        # Capture pending and retired governed attempts with explicit reservation
        # provenance. Earlier reservations without that metadata are unclassified.
        for row in db.execute("SELECT suite,report FROM experiment_holdout WHERE json_extract(report,'$.scope') IN ('GEPA reserved holdout','GEPA failed; holdout retired')"):
            receipt=json.loads(row["report"]);p=receipt.get("methodology_selection")
            if p is None:continue
            if not isinstance(p,dict) or set(p)!={"selection","slot","generation","release","methodology"}:raise Conflict("attempt provenance schema")
            selected=db.execute("SELECT body FROM methodology_selection WHERE id=?",(p["selection"],)).fetchone()
            if not selected:raise Missing("attempt selection absent")
            record=json.loads(selected[0])
            if digest(record)!=p["selection"] or any(record[x]!=p[x] for x in ("slot","generation","release")) or p["methodology"]!="adaptive":raise Conflict("attempt selection binding")
            cap=receipt.get("budget")
            if type(cap) is not int or not 100<=cap<=10000:raise Conflict("attempt budget integrity")
            s=by_selection.setdefault(p["release"],{"completed":0,"eligible":0,"released":0,"usable":0,"unresolved":0,"calls":0})
            kind="pending_attempts" if receipt["scope"]=="GEPA reserved holdout" else "failed_attempts"
            s[kind]=s.get(kind,0)+1
            s["unsettled_or_failed_cap"]=s.get("unsettled_or_failed_cap",0)+cap
        for s in by_selection.values():
            s.setdefault("pending_attempts",0);s.setdefault("failed_attempts",0);s.setdefault("unsettled_or_failed_cap",0)
            s["attempts"]=s["completed"]+s["pending_attempts"]+s["failed_attempts"]
            s["conservative_conversion_bps"]=lower_bound(s["released"],s["attempts"])
        return by_selection
    def plan(self,options,budget,risk_cap,actor,exploration_budget=0,exploration_risk=0):
        if actor!="operator":raise Forbidden("operator only")
        if not isinstance(options,list) or not 1<=len(options)<=40:raise ValueError("1–40 options")
        if type(budget) is not int or not 1<=budget<=10000000:raise ValueError("evaluation budget")
        if type(risk_cap) is not int or not 0<=risk_cap<=100:raise ValueError("risk cap")
        if type(exploration_budget) is not int or not 0<=exploration_budget<=budget or type(exploration_risk) is not int or not 0<=exploration_risk<=risk_cap:raise ValueError("exploration bounds")
        with self.k.tx() as db:
            history=self.history(db);m=MethodologySelection(self.k);f=Factory(self.k);f.install(db);Campaign(self.k).install(db)
            admission=ResearchAdmission(self.k).snapshot(db)
            if admission["configured"] and budget>admission["cap"]-admission["charged"]:raise Conflict("allocation exceeds remaining workspace research cap")
            # Exact integer optimizer uses at most 1000 cost units; round up conservatively.
            quantum=max(1,(budget+999)//1000);scaled=budget//quantum
            candidates=[];records=[];seen=set();inputs=set()
            for o in options:
                if not isinstance(o,dict) or set(o)!={"suite","slot","budget","risk","value"}:raise ValueError("option schema")
                if not isinstance(o["suite"],str) or o["suite"] in seen:raise ValueError("distinct suites")
                if type(o["budget"]) is not int or not 100<=o["budget"]<=10000 or type(o["risk"]) is not int or not 0<=o["risk"]<=100 or type(o["value"]) is not int or not 0<=o["value"]<=1000000:raise ValueError("option bounds")
                seen.add(o["suite"])
                if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(o["suite"],)).fetchone():raise Conflict("holdout consumed")
                cases=f.load(db,"factory_suite",o["suite"])["cases"]
                Novelty(self.k).check(db,o["suite"],cases)
                keys={digest(c["input"]) for c in cases}
                if inputs&keys:raise Conflict("allocation options overlap")
                inputs.update(keys)
                binding=m.admission(db,o["slot"],cases,o["budget"])
                h=history.get(binding["release"],{"completed":0,"eligible":0,"released":0,"usable":0,"unresolved":0,"calls":0,"pending_attempts":0,"failed_attempts":0,"unsettled_or_failed_cap":0,"attempts":0,"conservative_conversion_bps":0})
                cost=(o["budget"]+quantum-1)//quantum
                if cost>1000:raise ValueError("option exceeds optimization bound")
                candidates.append({"id":o["suite"],"cost":cost,"risk":o["risk"],"value":o["value"],"confidence_bps":h["conservative_conversion_bps"]})
                records.append({**o,"binding":binding,"historical":h})
            # Reserve explicit exploration capacity for qualified methods with
            # fewer than three observed attempts; never fabricate confidence.
            cold={o["suite"] for o in records if o["historical"]["attempts"]<3}
            exploration=[];used_cost=used_risk=0;explored_releases=set()
            if exploration_budget:
                for o in sorted(records,key=lambda o:(o["historical"]["attempts"],-o["value"],o["budget"],o["suite"])):
                    if o["suite"] not in cold or o["value"]==0 or o["binding"]["release"] in explored_releases:continue
                    if used_cost+o["budget"]>exploration_budget or used_risk+o["risk"]>exploration_risk:continue
                    exploration.append(o["suite"]);explored_releases.add(o["binding"]["release"])
                    used_cost+=o["budget"];used_risk+=o["risk"]
            # Keep the reserve separate; unused exploration budget is not
            # silently reassigned, and exploitation uses the remaining ceiling.
            remaining=[c for c in candidates if c["id"] not in exploration]
            if remaining:
                result=allocate(remaining,(budget-exploration_budget)//quantum,risk_cap-exploration_risk)
            else:result={"selected":[],"cost":0,"risk":0,"expected_value_units":0,"authority":"none"}
            selected=set(result["selected"])|set(exploration);cost=sum(o["budget"] for o in records if o["suite"] in selected)
            if sum(o["risk"] for o in records if o["suite"] in selected)>risk_cap:raise Conflict("allocation risk integrity")
            if cost>budget:raise Conflict("allocation budget integrity")
            head="0"*64
            for row,_ in verified_events(db):head=row["hash"]
            body={"options":sorted(records,key=lambda o:o["suite"]),"selected":sorted(selected),"budget":budget,"reserved_upper_bound":cost,"risk_cap":risk_cap,"cost_quantum":quantum,"optimizer":result,"exploration":{"budget":exploration_budget,"risk_cap":exploration_risk,"selected":sorted(exploration),"reserved_upper_bound":used_cost,"risk":used_risk,"rule":"fewer than three recorded attempts; one per methodology release; deterministic greedy; no invented confidence"},"journal_head":head,"scope":"descriptive lower-bound weighted planning; unresolved outcomes count against proxy; no forecast or causal return","authority":"none"}
            key=digest(body);db.execute("INSERT OR IGNORE INTO methodology_allocation VALUES (?,?)",(key,canonical(body)))
            return {"id":key,**body}
    def load(self,db,key):
        self.install(db)
        row=db.execute("SELECT body FROM methodology_allocation WHERE id=?",(key,)).fetchone()
        if not row:raise Missing("allocation absent")
        b=json.loads(row[0])
        if digest(b)!=key:raise Conflict("allocation integrity")
        return b
    def bind(self,db,plan,suite,binding,budget):
        b=self.load(db,plan)
        if suite not in b["selected"]:raise Conflict("suite not allocated")
        o=next((o for o in b["options"] if o["suite"]==suite),None)
        if not o or o["binding"]!=binding or o["budget"]!=budget:raise Conflict("allocation binding stale")
        if b.get("trial"):
            from .allocation_trial import AllocationTrial
            AllocationTrial(self.k).guard(db,b["trial"],plan,suite)
    def observe(self,plan,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            b=self.load(db,plan);results=[];total=0;uncertain=0;failed=0
            for suite in b["selected"]:
                h=db.execute("SELECT report FROM experiment_holdout WHERE suite=?",(suite,)).fetchone()
                item={"suite":suite,"status":"not_started","calls":None}
                if h:
                    r=json.loads(h[0])
                    if r.get("allocation")==plan:
                        item["reserved_cap"]=next(o["budget"] for o in b["options"] if o["suite"]==suite)
                        if r.get("scope")=="GEPA failed; holdout retired":
                            item["status"]="failed_retired";failed+=item["reserved_cap"]
                        elif r.get("scope")=="GEPA reserved holdout":
                            item["status"]="pending";uncertain+=item["reserved_cap"]
                        else:raise Conflict("unexpected allocation reservation state")
                    elif r.get("id") and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='gepa_campaign'").fetchone():
                        row=db.execute("SELECT body FROM gepa_campaign WHERE id=?",(r["id"],)).fetchone()
                        if row:
                            c=json.loads(row[0])
                            if digest(c)!=r["id"] or c["suite"]!=suite:raise Conflict("campaign integrity")
                            if c.get("allocation")==plan:
                                item.update(status="completed",calls=c["metric_calls"],eligible=c["report"]["superiority_signal"],campaign=r["id"])
                                total+=c["metric_calls"]
                    if item["status"]=="not_started":item["status"]="consumed_outside_plan"
                results.append(item)
            body={"plan":plan,"results":results,"completed_evaluation_calls":total,"pending_reserved_cap":uncertain,"failed_reserved_cap":failed,"conservative_accounting_upper_bound":total+uncertain+failed,"planned_upper_bound":b["reserved_upper_bound"],"scope":"completed calls distinguished from pending and failed reserved ceilings; no causal attribution"}
            key=digest(body);db.execute("INSERT OR IGNORE INTO methodology_allocation_observation VALUES (?,?)",(key,canonical(body)))
            return {"id":key,**body}
