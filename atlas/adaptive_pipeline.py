"""Conservative measured-cost routing for exact, currently qualified workloads.

The policy defaults to direct execution without fresh, matched, positive timing
evidence and a fully warm cache. It cannot grant new execution authority.
"""
import json
import math
from .core import digest,Conflict,Forbidden
from .lab import verified_events
from .compiled_execution import CompiledExecution
from .capability_compiler import CapabilityCompiler,ABI
from .pipeline_cache import PipelineCache

def prefer_cache(report,metric="wall"):
    if metric not in ("wall","thread_cpu"):raise ValueError("cost metric")
    field="wall_ns" if metric=="wall" else "thread_cpu_ns"
    rows=report["rows"];n=report["batch_size"]
    if not 3<=len(rows)<=9 or report["repetitions"]!=len(rows):raise Conflict("measurement shape")
    differences=[]
    for r in rows:
        d,c=r["direct"][field],r["cached"][field]
        if any(type(x) is not int or x<0 for x in (d,c)):raise Conflict("invalid measurement")
        if r["cached"]["hits"]!=n or r["cached"]["misses"]!=0:return False
        differences.append(d-c)
    setup=report[metric]["setup"]
    if type(setup) is not int or setup<0:raise Conflict("invalid setup cost")
    # Require every matched repetition to improve by at least 10% and
    # the aggregate gain to cover the complete observed warmup cost.
    return all(delta>0 and delta*10>=r["direct"][field] for delta,r in zip(differences,rows)) and sum(differences)>setup

class AdaptivePipeline:
    def __init__(self,k):self.k=k
    def execute(self,receipt,inputs,actor,economics=None,max_age_seconds=3600,metric="wall"):
        if actor!="operator":raise Forbidden("operator only")
        if not isinstance(inputs,list) or not 1<=len(inputs)<=100 or any(not isinstance(x,str) or len(x)>1000 for x in inputs):raise ValueError("bounded inputs")
        if type(max_age_seconds) is not int or not 60<=max_age_seconds<=86400 or metric not in ("wall","thread_cpu"):raise ValueError("routing bounds")
        with self.k.tx() as db:
            q,programs=CompiledExecution(self.k).qualification(db,receipt)
            cache=PipelineCache(self.k);cache.install(db)
            report=None;reason="no measured economics";cached=False
            if economics is not None:
                db.execute("CREATE TABLE IF NOT EXISTS pipeline_economic_receipt(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
                row=db.execute("SELECT body FROM pipeline_economic_receipt WHERE id=?",(economics,)).fetchone()
                if not row:raise Conflict("economic receipt unavailable")
                report=json.loads(row[0])
                if digest(report)!=economics or report["qualification"]!=receipt or report["input_hash"]!=digest(inputs) or report["batch_size"]!=len(inputs):raise Conflict("economic receipt binding")
                stamps=[r["ts"] for r,p in verified_events(db) if r["kind"]=="pipeline.economics_measured" and p.get("id")==economics and p.get("qualification")==receipt]
                if not stamps:raise Conflict("measurement provenance missing")
                now=self.k.clock();age=now-max(stamps)
                if not math.isfinite(age) or age<0:raise Conflict("measurement clock invalid")
                if age>=max_age_seconds:reason="measurement stale"
                elif not prefer_cache(report,metric):reason="insufficient consistent net savings"
                else:
                    fp=digest({"qualification":receipt,"plan":q["plan"],"abi":ABI,"programs":programs})
                    warm=all(db.execute("SELECT 1 FROM pipeline_cache WHERE id=?",(digest([fp,x]),)).fetchone() for x in inputs)
                    if warm:cached=True;reason="fresh matched evidence and fully warm cache"
                    else:reason="cache not fully warm"
            if cached:
                result=cache.execute_in_tx(db,receipt,inputs,actor)
                outputs=result["outputs"]
            else:
                outputs=[CapabilityCompiler.apply(programs,x) for x in inputs]
                proof={"qualification":receipt,"plan":q["plan"],"input_hash":digest(inputs),"output_hash":digest(outputs)}
                self.k.event(db,actor,"compiled.executed",{"id":digest(proof),"qualification":receipt})
            if report is not None and digest(outputs)!=report["output_hash"]:raise Conflict("measured output mismatch")
            decision={"qualification":receipt,"economics":economics,"input_hash":digest(inputs),"output_hash":digest(outputs),"route":"cached" if cached else "direct","reason":reason,"metric":metric}
            self.k.event(db,actor,"pipeline.routed",decision)
            return {"id":digest(decision),**decision,"outputs":outputs,"scope":"exact-workload local routing; historical timing is diagnostic, routing overhead and future savings not established","deployment_authorized":False}
