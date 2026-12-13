"""Matched qualified composition comparison on an unused common contract.

Selection is advisory and uses deterministic operation counts, not noisy timing
or invented financial savings. Historical critical baseline behavior is conserved.
"""
import json
import time
from .core import canonical,digest,Conflict,Forbidden,Missing
from .compiled_execution import CompiledExecution
from .capability_compiler import CapabilityCompiler
from .governance import Governance
from .treasury import Treasury
from .factory import Factory
from .novelty import Novelty

def pareto(rows):
    return sorted(a["receipt"] for a in rows if not any(
        b["correct"]>=a["correct"] and b["steps_per_input"]<=a["steps_per_input"]
        and (b["correct"]>a["correct"] or b["steps_per_input"]<a["steps_per_input"])
        for b in rows if b["receipt"]!=a["receipt"]))

class CapabilityFrontier:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS capability_frontier(id TEXT PRIMARY KEY,suite TEXT UNIQUE NOT NULL,body TEXT NOT NULL)")
    def compare(self,token,baseline,candidates,suite,min_correct_bps):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator required")
        if not isinstance(candidates,list) or not 1<=len(candidates)<=3 or any(not isinstance(x,str) for x in candidates) or not isinstance(baseline,str) or len(set([baseline,*candidates]))!=len(candidates)+1:raise ValueError("2–4 distinct qualifications required")
        if type(min_correct_bps) is not int or not 1<=min_correct_bps<=10000:raise ValueError("accuracy bounds")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            execution=CompiledExecution(self.k);compiler=CapabilityCompiler(self.k);f=Factory(self.k);t=Treasury(self.k)
            ids=[baseline,*candidates];arms=[]
            for receipt in ids:
                q,programs=execution.qualification(db,receipt)
                if q["evaluator"]==p:raise Forbidden("distinct comparison evaluator")
                plan,_=compiler.load(db,q["plan"])
                for component in plan["components"]:
                    a,r,n=t._usable(db,component["asset"])
                    if p in (n["proposer"],a["release_principal"]):raise Forbidden("separate evaluator required")
                arms.append((q,programs))
            cases=f.load(db,"factory_suite",suite)["cases"]
            if any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>10000 for c in cases):raise ValueError("bounded text cohort")
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone():raise Conflict("holdout consumed")
            inputs={digest(c["input"]) for c in cases}
            if len(inputs)!=len(cases):raise Conflict("duplicate comparison inputs")
            for row in db.execute("SELECT s.id FROM factory_suite s JOIN experiment_holdout h ON h.suite=s.id"):
                if inputs & {digest(c["input"]) for c in f.load(db,"factory_suite",row[0])["cases"]}:raise Conflict("prior cohort overlap")
            Novelty(self.k).check(db,suite,cases)
            hold=[c for c in cases if c["split"]=="holdout"]
            if len(hold)<10 or not any(c["critical"] for c in hold):raise ValueError("critical holdout coverage required")
            historical=[c for c in f.load(db,"factory_suite",arms[0][0]["suite"])["cases"] if c["split"]=="holdout" and c["critical"]]
            historical=[c for c in historical if compiler.apply(arms[0][1],c["input"])==c["expected"]]
            if not historical:raise Conflict("baseline lacks preserved critical behavior")
            results=[[] for _ in arms];cpu=[0]*len(arms)
            for j,c in enumerate(hold):
                # Rotate evaluation order to reduce systematic ordering bias.
                for offset in range(len(arms)):
                    i=(j+offset)%len(arms)
                    start=time.thread_time_ns()
                    output=compiler.apply(arms[i][1],c["input"])
                    cpu[i]+=max(0,time.thread_time_ns()-start)
                    results[i].append(output==c["expected"])
            rows=[]
            for i,(q,programs) in enumerate(arms):
                good=results[i];correct=sum(good)
                regressions=[c["id"] for c,b,a in zip(hold,results[0],good) if b and not a]
                critical=[c["id"] for c,a in zip(hold,good) if c["critical"] and not a]
                historical_failures=[c["id"] for c in historical if compiler.apply(programs,c["input"])!=c["expected"]]
                rows.append({"receipt":ids[i],"correct":correct,"steps_per_input":sum(map(len,programs)),"thread_cpu_ns":cpu[i],"baseline_regressions":regressions,"critical_failures":critical,"historical_critical_failures":historical_failures,"eligible":not regressions and not critical and not historical_failures and correct*10000>=min_correct_bps*len(hold)})
            eligible=[r for r in rows if r["eligible"]]
            selected=min(eligible,key=lambda r:(r["steps_per_input"],-r["correct"],r["receipt"]!=baseline,r["receipt"]))["receipt"] if eligible else None
            body={"baseline":baseline,"suite":suite,"evaluator":p,"cases":len(hold),"minimum_correct_bps":min_correct_bps,"historical_critical_cases":len(historical),"rows":rows,"pareto":pareto(eligible),"selected":selected,"scope":"matched local deterministic behavior and DSL operation proxy; thread timing diagnostic only","deployment_authorized":False}
            key=digest(body)
            db.execute("INSERT INTO capability_frontier VALUES (?,?,?)",(key,suite,canonical(body)))
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical({"id":key,"scope":"capability frontier"})))
            self.k.event(db,p,"capability.frontier_measured",{"id":key,"selected":selected})
            return {"id":key,**body}
    def select(self,report,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);row=db.execute("SELECT body,suite FROM capability_frontier WHERE id=?",(report,)).fetchone()
            if not row:raise Missing("frontier absent")
            b=json.loads(row["body"])
            if digest(b)!=report or b["suite"]!=row["suite"]:raise Conflict("frontier integrity")
            # The original baseline and selected capability must both remain valid.
            e=CompiledExecution(self.k);e.qualification(db,b["baseline"])
            if b["selected"] is None:return {"report":report,"selected":None,"abstained":True,"deployment_authorized":False}
            e.qualification(db,b["selected"])
            return {"report":report,"selected":b["selected"],"abstained":False,"deployment_authorized":False,"scope":"advisory selection under historical matched contract; no mission binding rewritten"}
