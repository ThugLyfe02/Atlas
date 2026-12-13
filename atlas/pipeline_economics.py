"""Matched warm-cache vs direct execution timing, including actual admission overhead.

A trusted operator supplies bounded workloads. No monetary cost is invented.
The existing cache may be warmed, but never purged, by this measurement.
"""
import statistics
import time
from .core import canonical,digest,Conflict,Forbidden
from .capability_compiler import CapabilityCompiler
from .pipeline_cache import PipelineCache
from .compiled_execution import CompiledExecution

class PipelineEconomics:
    def __init__(self,k):self.k=k
    def measure(self,receipt,inputs,repetitions,actor):
        if actor!="operator":raise Forbidden("operator only")
        if type(repetitions) is not int or not 3<=repetitions<=9:raise ValueError("3–9 matched repetitions")
        if not isinstance(inputs,list) or not 1<=len(inputs)<=100 or any(not isinstance(x,str) or len(x)>1000 for x in inputs):raise ValueError("bounded inputs")
        direct=CapabilityCompiler(self.k);cache=PipelineCache(self.k)
        def timed(fn):
            wall=time.perf_counter_ns();cpu=time.thread_time_ns()
            result=fn(receipt,inputs,"operator")
            return result,{"wall_ns":max(0,time.perf_counter_ns()-wall),"thread_cpu_ns":max(0,time.thread_time_ns()-cpu)}
        warm,setup=timed(cache.execute)
        expected=digest(warm["outputs"]);rows=[]
        for i in range(repetitions):
            arms={}
            for name,fn in ((("direct",direct.execute),("cached",cache.execute)) if i%2==0 else (("cached",cache.execute),("direct",direct.execute))):
                r,elapsed=timed(fn)
                if digest(r["outputs"])!=expected:raise Conflict("matched output mismatch")
                arms[name]=elapsed
                if name=="cached":
                    arms[name].update(hits=r["hits"],misses=r["misses"],dsl_steps_avoided=r["dsl_steps_avoided"])
            rows.append(arms)
        def metrics(metric):
            d=sum(x["direct"][metric] for x in rows);c=sum(x["cached"][metric] for x in rows)
            median=statistics.median(x["direct"][metric]-x["cached"][metric] for x in rows)
            # Warmup includes useful work; charging all of it as overhead is deliberately conservative.
            break_even=(setup[metric]//median+1) if median>0 else None
            return {"direct_total":d,"cached_total":c,"setup":setup[metric],"net_saved_after_full_setup":d-c-setup[metric],"median_paired_saved":median,"illustrative_break_even_batches":break_even}
        body={"qualification":receipt,"input_hash":digest(inputs),"output_hash":expected,"batch_size":len(inputs),"repetitions":repetitions,"warmup":{"hits":warm["hits"],"misses":warm["misses"]},"rows":rows,"wall":metrics("wall_ns"),"thread_cpu":metrics("thread_cpu_ns"),"scope":"matched trusted-host calls including qualification, SQLite and journal overhead; warm cache may preexist; not production SLA or monetary savings","fresh_qualification":False,"authority":"none"}
        key=digest(body)
        with self.k.tx() as db:
            # Refuse a stale report if assurance changed during the campaign.
            CompiledExecution(self.k).qualification(db,receipt)
            db.execute("CREATE TABLE IF NOT EXISTS pipeline_economic_receipt(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO pipeline_economic_receipt VALUES (?,?)",(key,canonical(body)))
            self.k.event(db,actor,"pipeline.economics_measured",{"id":key,"qualification":receipt})
        return {"id":key,**body}
