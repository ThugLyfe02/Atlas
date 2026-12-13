"""Isolated, bounded concurrent kernel qualification. No external effects."""
import argparse
import concurrent.futures
import json
import tempfile
import time
from pathlib import Path
from atlas.core import Kernel, Conflict
from atlas.continuity import backup,anchor,verify_anchor

def run(count=1000,workers=4):
    if type(count) is not int or not 1<=count<=10000 or type(workers) is not int or not 1<=workers<=16:raise ValueError("bounded campaign")
    with tempfile.TemporaryDirectory(prefix="atlas-workflows-") as d:
        path=Path(d)/"db";k=Kernel(path);start=time.monotonic()
        spec={"goal":"qualification fixture","attempt_budget":2,"tasks":[{"id":"a","title":"observe","instruction":"fixture","kind":"research","effect":"read","verify":True}]}
        ids=set()
        for i in range(count):
            key="fixture-"+str(i);m=k.submit(spec,key,"operator")["id"];ids.add(m)
            if k.submit(spec,key,"operator")["id"]!=m:raise Conflict("idempotency failure")
        def worker():
            local=Kernel(path);done=[]
            while True:
                j=local.claim("rakazo","rakazo",300)
                if j is None:return done
                mid=j["mission"];tid=j["task"]["id"]
                local.finish(mid,tid,j["lease"],"rakazo",True,[{"source":"fixture","observation":"synthetic workload"}],"fixture")
                with local.tx() as db:
                    from atlas.core import digest
                    result_hash=digest(json.loads(local.task(db,mid,tid)["result"]))
                local.verify_result(mid,tid,result_hash,True,"fixture","synthetic review","operator")
                done.append(mid)
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            completed=[m for batch in pool.map(lambda _:worker(),range(workers)) for m in batch]
        elapsed=time.monotonic()-start
        k=Kernel(path)
        with k.tx() as db:
            states=dict(db.execute("SELECT status,count(*) FROM task GROUP BY status").fetchall())
            attempts=db.execute("SELECT coalesce(sum(attempt),0) FROM task").fetchone()[0]
            budget=db.execute("SELECT coalesce(sum(used),0) FROM mission_budget").fetchone()[0]
        receipt=anchor(k,b"x"*32,"operator");dest=Path(d)/"backup";backup(k,dest,"operator")
        checks={"unique_completed":len(completed)==len(set(completed))==count and set(completed)==ids,"terminal_state":states=={"done":count},"attempt_accounting":attempts==budget==count,"journal_valid":k.audit()["valid"],"restore_anchor":verify_anchor(Kernel(dest),receipt,b"x"*32)}
        return {"requested":count,"workers":workers,"completed":len(completed),"elapsed_seconds":elapsed,"workflows_per_second":count/elapsed,"checks":checks,"passed":all(checks.values()),"scope":"synthetic local read-only workflows; not distributed or external production qualification"}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--count",type=int,default=1000);p.add_argument("--workers",type=int,default=4);a=p.parse_args()
    try:
        result=run(a.count,a.workers)
    except Exception as exc:
        result={"requested":a.count,"workers":a.workers,"passed":False,"error_type":type(exc).__name__,"error":str(exc),"scope":"synthetic local qualification"}
    print(json.dumps(result,sort_keys=True));raise SystemExit(0 if result["passed"] else 1)
