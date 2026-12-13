"""Explicit operator-only deterministic pipeline reuse, never qualification evidence.

Every call verifies the entire current composition before any cache lookup.
Cache entries are workspace-local. Mission acceptance still recomputes outputs.
"""
import json
from .core import canonical,digest,Conflict,Forbidden
from .capability_compiler import CapabilityCompiler,ABI
from .compiled_execution import CompiledExecution

class PipelineCache:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS pipeline_cache(id TEXT PRIMARY KEY,body TEXT NOT NULL,hash TEXT NOT NULL)")
    def execute(self,receipt,inputs,actor):
        if actor!="operator":raise Forbidden("operator only")
        if not isinstance(inputs,list) or not 1<=len(inputs)<=100 or any(not isinstance(x,str) or len(x)>1000 for x in inputs):raise ValueError("bounded inputs")
        with self.k.tx() as db:
            return self.execute_in_tx(db,receipt,inputs,actor)
    def execute_in_tx(self,db,receipt,inputs,actor):
        if actor!="operator":raise Forbidden("operator only")
        if not isinstance(inputs,list) or not 1<=len(inputs)<=100 or any(not isinstance(x,str) or len(x)>1000 for x in inputs):raise ValueError("bounded inputs")
        self.install(db)
        q,programs=CompiledExecution(self.k).qualification(db,receipt)
        fingerprint=digest({"qualification":receipt,"plan":q["plan"],"abi":ABI,"programs":programs})
        hits=misses=0;outputs=[];memo={};stage_hits=0;steps=0
        for x in inputs:
            key=digest([fingerprint,x])
            row=db.execute("SELECT body,hash FROM pipeline_cache WHERE id=?",(key,)).fetchone()
            if row:
                b=json.loads(row["body"])
                if digest(b)!=row["hash"] or b["key"]!=key or b["fingerprint"]!=fingerprint or not isinstance(b["output"],str) or len(b["output"])>ABI["max_chars"]:raise Conflict("pipeline cache integrity")
                output=b["output"];hits+=1
            else:
                output=x;misses+=1
                for program in programs:
                    # In-call reuse is scoped to this already validated pipeline.
                    stage_key=digest([program,output])
                    if stage_key in memo:
                        output=memo[stage_key];stage_hits+=1;steps+=len(program)
                    else:
                        output=CapabilityCompiler.apply([program],output)
                        memo[stage_key]=output
                b={"key":key,"fingerprint":fingerprint,"output":output}
                if db.execute("SELECT count(*) FROM pipeline_cache").fetchone()[0]>=1000:
                    db.execute("DELETE FROM pipeline_cache WHERE rowid IN (SELECT rowid FROM pipeline_cache ORDER BY rowid LIMIT 50)")
                db.execute("INSERT INTO pipeline_cache VALUES (?,?,?)",(key,canonical(b),digest(b)))
            outputs.append(output)
        avoided=hits*sum(map(len,programs))+steps
        self.k.event(db,actor,"pipeline.cache_executed",{"qualification":receipt,"hits":hits,"misses":misses,"stage_hits":stage_hits,"dsl_steps_avoided":avoided})
        return {"outputs":outputs,"hits":hits,"misses":misses,"stage_hits":stage_hits,"dsl_steps_avoided":avoided,"scope":"workspace-local exact reuse; not independently verified output, CPU savings or qualification evidence","deployment_authorized":False}
    def purge(self,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);n=db.execute("DELETE FROM pipeline_cache").rowcount
            self.k.event(db,actor,"pipeline.cache_purged",{"entries":n})
            return {"entries_removed":n}
