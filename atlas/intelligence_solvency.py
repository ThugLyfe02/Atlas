"""Qualified functional coverage under evidence-loss scenarios, not financial solvency.

Contracts are immutable operator declarations of required behavior. Historical
competencies are checked alongside the contract. Alternatives confer no authority
to execute external actions. Structural diversity is not statistical independence.
"""
import json
from collections import Counter
from .core import canonical,digest,identifier,Forbidden,Conflict,Missing
from .treasury import Treasury
from .cortex import Cortex
from .experiments import transform
from .conservation import check

class IntelligenceSolvency:
    def __init__(self,k):self.k=k
    def install(self,db):
        Treasury(self.k).install(db);Cortex(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS solvency_contract(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS solvency_slot(slot TEXT PRIMARY KEY,generation INTEGER NOT NULL,contract TEXT NOT NULL REFERENCES solvency_contract(id))")
    def configure(self,slot,assets,cases,minimum,expected_generation,actor):
        if actor!="operator":raise Forbidden("operator only")
        identifier(slot)
        if not isinstance(assets,list) or not 1<=len(assets)<=8 or any(not isinstance(x,str) for x in assets) or len(set(assets))!=len(assets):raise ValueError("distinct assets required")
        if type(minimum) is not int or not 1<=minimum<=len(assets) or type(expected_generation) is not int or expected_generation<0:raise ValueError("contract bounds")
        if not isinstance(cases,list) or not 5<=len(cases)<=100:raise ValueError("5–100 explicit behavior cases required")
        clean=[];inputs=set()
        for c in cases:
            if not isinstance(c,dict) or set(c)!={"input","expected"} or not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000:raise ValueError("case schema")
            key=digest(c["input"])
            if key in inputs:raise ValueError("duplicate input")
            inputs.add(key);clean.append(dict(c))
        clean.sort(key=canonical)
        with self.k.tx() as db:
            self.install(db);t=Treasury(self.k)
            old=db.execute("SELECT generation FROM solvency_slot WHERE slot=?",(slot,)).fetchone()
            gen=old[0] if old else 0
            if gen!=expected_generation:raise Conflict("stale generation")
            for a in assets:
                b,_,_=t._usable(db,a)
                if not all(transform(c["input"],b["program"])==c["expected"] for c in clean):raise Conflict("alternative fails functional contract")
                if not check(db,self.k,b["program"],assets)["passed"]:raise Conflict("alternative loses historical competency")
            body={"slot":slot,"generation":gen+1,"assets":sorted(assets),"cases":clean,"minimum":minimum,"authority":"none"}
            key=digest(body)
            db.execute("INSERT INTO solvency_contract VALUES (?,?)",(key,canonical(body)))
            db.execute("INSERT INTO solvency_slot VALUES (?,?,?) ON CONFLICT(slot) DO UPDATE SET generation=excluded.generation,contract=excluded.contract",(slot,gen+1,key))
            self.k.event(db,actor,"solvency.configured",{"slot":slot,"contract":key,"generation":gen+1})
            return {"id":key,"slot":slot,"generation":gen+1,"deployment_authorized":False}
    def dependencies(self,db,asset):
        t=Treasury(self.k);c=Cortex(self.k);out=set()
        for a in t._lineage(db,asset):
            b,_,_=t._usable_single(db,a)
            for e in b["evidence"]:
                out.update(r["id"] for r in c._ancestors(db,e))
        return out
    def inspect(self,slot,actor,withdraw=None):
        if actor!="operator":raise Forbidden("operator only")
        withdraw=[] if withdraw is None else withdraw
        if not isinstance(withdraw,list) or len(withdraw)>32 or any(not isinstance(x,str) for x in withdraw):raise ValueError("withdrawal scenario")
        with self.k.tx() as db:
            self.install(db);t=Treasury(self.k)
            row=db.execute("SELECT s.generation,s.contract,c.body FROM solvency_slot s JOIN solvency_contract c ON s.contract=c.id WHERE s.slot=?",(slot,)).fetchone()
            if not row:raise Missing("contract absent")
            b=json.loads(row["body"])
            if digest(b)!=row["contract"] or b["slot"]!=slot or b["generation"]!=row["generation"]:raise Conflict("contract integrity")
            dependencies={};unusable=[]
            for a in b["assets"]:
                try:
                    asset,_,_=t._usable(db,a)
                    if not all(transform(c["input"],asset["program"])==c["expected"] for c in b["cases"]):raise Conflict("functional contract failed")
                    if not check(db,self.k,asset["program"],b["assets"])["passed"]:raise Conflict("historical competency failed")
                    dependencies[a]=self.dependencies(db,a)
                except (Conflict,Missing):unusable.append(a)
            exposure=Counter(e for ds in dependencies.values() for e in ds)
            current=sorted(dependencies)
            remaining=sorted(a for a,ds in dependencies.items() if not ds.intersection(withdraw))
            single_failures=sorted(e for e,count in exposure.items() if len(current)-count<b["minimum"])
            body={"slot":slot,"contract":row["contract"],"minimum":b["minimum"],"currently_usable":current,"unusable":unusable,"coverage_satisfied":len(current)>=b["minimum"],"withdrawn":sorted(set(withdraw)),"scenario_survivors":remaining,"scenario_coverage_satisfied":len(remaining)>=b["minimum"],"evidence_concentration":[{"evidence":e,"affected_alternatives":n} for e,n in sorted(exposure.items(),key=lambda x:(-x[1],x[0]))],"single_evidence_failure_points":single_failures,"scope":"local release evidence ancestry only; excludes shared software, evaluator, provider and physical infrastructure risk","deployment_authorized":False}
            return {"id":digest(body),**body}
