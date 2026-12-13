"""Isolated real SQLite process-crash and lease recovery qualification.
Never opens a supplied production database. No remote effects are executed.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from atlas.core import Kernel, Conflict
from atlas.continuity import backup,anchor,verify_anchor

def task(effect):
    return {"goal":"isolated fixture","tasks":[{"id":"a","title":"fixture","instruction":"fixture","kind":"research","effect":effect,"target":"fixture"}]}

def run():
    with tempfile.TemporaryDirectory(prefix="atlas-chaos-") as d:
        path=Path(d)/"db";now=[1000.];k=Kernel(path,lambda:now[0])
        m=k.submit(task("read"),"read","operator")["id"]
        job=k.claim("rakazo","rakazo",10)
        # Terminate a separate process while it holds an uncommitted SQLite transaction.
        code="import sqlite3,os,sys; d=sqlite3.connect(sys.argv[1]); d.execute('BEGIN IMMEDIATE'); d.execute(\"UPDATE task SET status='done'\"); os._exit(73)"
        result=subprocess.run([sys.executable,"-c",code,str(path)],timeout=15,capture_output=True)
        if result.returncode!=73:raise RuntimeError("fault injection failed")
        k=Kernel(path,lambda:now[0])
        with k.tx() as db:
            rolled_back=k.task(db,m,"a")["status"]=="running"
        now[0]+=11;retry=k.claim("rakazo","rakazo",10)
        fenced=False
        try:k.finish(m,"a",job["lease"],"rakazo",True,[{"source":"fixture","observation":"fixture"}],"fixture")
        except Conflict:fenced=True
        k.finish(m,"a",retry["lease"],"rakazo",True,[{"source":"fixture","observation":"fixture"}],"fixture")
        effect=k.submit(task("change"),"effect","operator")["id"]
        with k.tx() as db:h=k.task(db,effect,"a")["hash"]
        k.decide(effect,"a",h,True,"operator");k.claim("rakazo","rakazo",10)
        now[0]+=11;no_retry=k.claim("rakazo","rakazo",10) is None
        with k.tx() as db:uncertain=k.task(db,effect,"a")["status"]=="uncertain"
        receipt=anchor(k,b"x"*32,"operator")
        dest=Path(d)/"backup";backup(k,dest,"operator");restored=Kernel(dest,lambda:now[0])
        checks={"uncommitted_transaction_rollback":rolled_back,"stale_lease_fenced":fenced,"read_retried":retry["attempt"]==2,"ambiguous_effect_not_retried":no_retry and uncertain,"backup_anchor_verified":verify_anchor(restored,receipt,b"x"*32),"journal_valid":restored.audit()["valid"]}
        return {"checks":checks,"passed":all(checks.values()),"scope":"isolated local SQLite process exit and simulated lease time; no external provider or storage outage qualification"}

if __name__=="__main__":
    result=run();print(json.dumps(result,sort_keys=True));sys.exit(0 if result["passed"] else 1)
