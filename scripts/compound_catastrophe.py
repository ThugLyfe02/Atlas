"""Isolated correlated evidence loss, circuit containment and recovery-capacity exercise."""
import json
import tempfile
from pathlib import Path
from atlas.core import Kernel,Conflict
from atlas.cortex import Cortex
from atlas.circuit_breaker import CircuitBreaker
from atlas.workspace_budget import WorkspaceBudget
from atlas.stress_capital import StressCapital
from atlas.continuity import backup,anchor
from atlas.recovery_point import assess
from atlas.incident_research import IncidentResearch
from atlas.research_runner import ResearchRunner

def run():
    with tempfile.TemporaryDirectory(prefix="atlas-catastrophe-") as d:
        now=[1000.];k=Kernel(Path(d)/"db",lambda:now[0]);c=Cortex(k)
        ev=c.add("shared evidence","fixture",[],600,"operator")["id"]
        def mission(key,effect="read",evidence=None):
            task={"id":"a","title":"fixture","instruction":"fixture","kind":"research","effect":effect,"target":"fixture"}
            if evidence:task["evidence_nodes"]=evidence
            now[0]+=1
            return k.submit({"goal":"fixture","tasks":[task]},key,"operator")["id"]
        a=mission("effect","change");b=mission("dependent","read",[ev]);r=mission("recovery");other=mission("ordinary")
        WorkspaceBudget(k).configure(3,4,"operator");s=StressCapital(k);s.configure(1,"operator");s.designate(r,"operator")
        with k.tx() as db:h=k.task(db,a,"a")["hash"]
        k.decide(a,"a",h,True,"operator")
        # Scoped ordering is not assumed; both ordinary jobs are expected to be claimed before exhaustion.
        j1=k.claim("rakazo","rakazo");j2=k.claim("rakazo","rakazo")
        active={j1["mission"],j2["mission"]}
        if active!={a,b}:raise Conflict("unexpected fixture order")
        before=Path(d)/"old";backup(k,before,"operator")
        CircuitBreaker(k).trip(a,0,"fixture","operator")
        c.revoke(ev,"fixture","operator")
        now[0]+=301
        job=k.claim("rakazo","rakazo")
        recovery=job is not None and job["mission"]==r
        if recovery:k.finish(r,"a",job["lease"],"rakazo",True,[{"source":"fixture","observation":"recovery"}],"fixture")
        x=IncidentResearch(k).tick(1000,"operator")
        triage=ResearchRunner(k).tick(100,"operator")
        ack=anchor(k,b"x"*32,"operator");current=Path(d)/"current";backup(k,current,"operator")
        with k.tx() as db:
            effect=k.task(db,a,"a")["status"];dependent=k.task(db,b,"a")["status"];ordinary=k.task(db,other,"a")["status"]
        checks={"ambiguous_effect_contained":effect=="uncertain","dependent_work_blocked":dependent=="blocked","recovery_reserve_available":recovery,"ordinary_work_not_admitted":ordinary=="queued","incident_projection":x["occurrences"]>=2,"triage_executed":triage["processed"]>=1,"old_backup_loss_detected":not assess(Kernel(before),ack,b"x"*32,"operator")["zero_acknowledged_journal_loss_proven"],"current_backup_prefix_verified":assess(Kernel(current),ack,b"x"*32,"operator")["zero_acknowledged_journal_loss_proven"]}
        return {"checks":checks,"passed":all(checks.values()),"scope":"isolated local correlated failure fixture; no provider outage or real catastrophe claim"}
if __name__=="__main__":
    r=run();print(json.dumps(r,sort_keys=True));raise SystemExit(0 if r["passed"] else 1)
