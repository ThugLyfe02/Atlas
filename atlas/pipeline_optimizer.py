"""Conservative local pipeline rewrites and differential diagnostics.

Stage boundaries are preserved. Optimized plans must pass separate composition
qualification; observational equality is not a universal semantic proof.
"""
from .core import canonical,digest,Conflict,Forbidden
from .experiments import transform

def simplify(program):
    transform("",program)
    out=[]
    for op in program:
        if op=="identity":continue
        if op=="strip" and out and out[-1]=="strip":continue
        out.append(op)
    return out or ["identity"]

def rewrite(programs):
    return [simplify(p) for p in programs]

class PipelineOptimizer:
    def __init__(self,k):self.k=k
    def create(self,plan,actor):
        if actor!="operator":raise Forbidden("operator only")
        from .capability_compiler import CapabilityCompiler
        with self.k.tx() as db:
            c=CapabilityCompiler(self.k);c.install(db);body,programs=c.load(db,plan)
            if "optimization" in body:raise Conflict("nested optimization forbidden")
            optimized=rewrite(programs)
            before=sum(map(len,programs));after=sum(map(len,optimized))
            if after>=before:raise Conflict("no supported operation reduction")
            new={**body,"optimization":{"source":plan,"rule":"identity-strip-v1","programs":optimized}}
            key=digest(new)
            if db.execute("INSERT OR IGNORE INTO compiled_plan VALUES (?,?)",(key,canonical(new))).rowcount:
                self.k.event(db,actor,"compiled.optimized",{"id":key,"source":plan,"before":before,"after":after})
            return {"id":key,"source":plan,"original_steps":before,"optimized_steps":after,"qualification_required":True,"deployment_authorized":False}
    def differential(self,baseline,candidate,inputs,actor):
        if actor!="operator":raise Forbidden("operator only")
        if not isinstance(inputs,list) or not 1<=len(inputs)<=100 or any(not isinstance(x,str) or len(x)>1000 for x in inputs):raise ValueError("bounded inputs")
        from .capability_compiler import CapabilityCompiler,ABI
        with self.k.tx() as db:
            c=CapabilityCompiler(self.k);c.install(db)
            _,a=c.load(db,baseline);_,b=c.load(db,candidate)
            def trace(programs,text):
                history=[]
                for program in programs:
                    text=transform(text,program)
                    if len(text)>ABI["max_chars"]:raise Conflict("ABI output bound")
                    history.append(digest(text))
                return history
            rows=[]
            for x in inputs:
                left=trace(a,x);right=trace(b,x)
                first=next((i for i,(l,r) in enumerate(zip(left,right),1) if l!=r),None)
                if first is None and len(left)!=len(right):first=min(len(left),len(right))+1
                rows.append({"input":digest(x),"first_differing_stage":first,"same_final":left[-1]==right[-1],"baseline_stage_hashes":left,"candidate_stage_hashes":right})
            body={"baseline":baseline,"candidate":candidate,"cases":rows,"all_final_equal":all(x["same_final"] for x in rows),"scope":"observed input equality and ordinal stage divergence; not causal blame or fresh qualification","authority":"none"}
            return {"id":digest(body),**body}
