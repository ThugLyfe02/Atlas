"""Separate evaluator reconstructs the exact compiled build and historical behavior.

Uses a second declarative interpreter, not arbitrary code or remote evaluation.
The audit preserves historical evidence; it does not consume a fresh holdout.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .capability_compiler import ABI,CapabilityCompiler
from .compiled_execution import CompiledExecution
from .governance import Governance
from .treasury import Treasury
from .factory import Factory

def reference_apply(programs,text):
    if not isinstance(text,str) or len(text)>10000:raise ValueError("ABI input")
    for stage in programs:
        if not isinstance(stage,list) or not 1<=len(stage)<=3:raise Conflict("stage shape")
        for op in stage:
            if op=="identity":pass
            elif op=="strip":text=text.strip()
            elif op=="lower":text=text.lower()
            elif op=="casefold":text=text.casefold()
            elif op=="collapse_space":text=" ".join(text.split())
            elif op=="sort_words":text=" ".join(sorted(text.split()))
            else:raise Conflict("unsupported operation")
        if len(text)>10000:raise Conflict("ABI output")
    return text

def reference_rewrite(programs):
    result=[]
    for stage in programs:
        ops=[x for x in stage if x!="identity"]
        result.append([x for i,x in enumerate(ops) if x!="strip" or i==0 or ops[i-1]!="strip"] or ["identity"])
    return result

class CompiledBuildAudit:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS compiled_build_audit(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
    def audit(self,token,receipt):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            q,actual=CompiledExecution(self.k).qualification(db,receipt)
            if p==q["evaluator"]:raise Forbidden("distinct composition auditor required")
            compiler=CapabilityCompiler(self.k)
            b,_=compiler.load(db,q["plan"])
            t=Treasury(self.k);programs=[]
            for component in b["components"]:
                a,r,n=t._usable(db,component["asset"])
                if p in (n["proposer"],a["release_principal"]):raise Forbidden("auditor must be separate from component release")
                programs.append(a["program"])
            rebuilt={"abi":ABI,"components":b["components"],"authority":"none"}
            if "package_lock" in b:
                from .intelligence_packages import IntelligencePackages
                if IntelligencePackages(self.k).guard_lock(db,b["package_lock"])!=b["components"]:raise Conflict("package reconstruction")
                rebuilt["package_lock"]=b["package_lock"]
            if "optimization" in b:
                optimized=reference_rewrite(programs)
                rebuilt["optimization"]={"source":digest(rebuilt),"rule":"identity-strip-v1","programs":optimized}
                programs=optimized
            if digest(rebuilt)!=q["plan"] or programs!=actual:raise Conflict("build reconstruction mismatch")
            cases=Factory(self.k).load(db,"factory_suite",q["suite"])["cases"]
            hold=[c for c in cases if c["split"]=="holdout"]
            correct=0;critical=[];output_rows=[];differences=[]
            for c in hold:
                value=reference_apply(programs,c["input"])
                output_rows.append([c["id"],digest(value)])
                if value!=compiler.apply(actual,c["input"]):differences.append(c["id"])
                if value==c["expected"]:correct+=1
                elif c["critical"]:critical.append(c["id"])
            matched=(len(hold)==q["cases"] and correct==q["correct"] and sorted(critical)==q["critical_failures"] and not differences)
            body={"qualification":receipt,"plan":q["plan"],"rebuilt_plan":digest(rebuilt),"program_hash":digest(programs),"suite":q["suite"],"auditor":p,"cases":len(hold),"correct":correct,"critical_failures":sorted(critical),"implementation_disagreements":differences,"output_commitment":digest(output_rows),"reproduced":matched,"fresh_qualification":False,"authority":"none","scope":"same-host separate credential and reference interpreter; historical cohort"}
            h=digest(body)
            if db.execute("INSERT OR IGNORE INTO compiled_build_audit VALUES (?,?)",(h,canonical(body))).rowcount:
                self.k.event(db,p,"compiled.build_audited",{"id":h,"qualification":receipt,"reproduced":matched})
            return {"id":h,**body}
