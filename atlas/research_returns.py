"""Measured local shadow research accounting, never a monetary ROI claim."""
import json
from .core import digest,Forbidden,Conflict
from .promotion_gate import PromotionGate

def report(k,actor):
    if actor!="operator":raise Forbidden("operator only")
    with k.tx() as db:
        gate=PromotionGate(k);gate.install(db)
        counts={"completed":0,"eligible_at_execution":0,"currently_eligible":0}
        cpu={"baseline":0,"candidate":0};cases=0
        for row in db.execute("SELECT id,body FROM shadow_result ORDER BY id"):
            r,b=gate.load(db,row["id"])
            counts["completed"]+=1
            counts["eligible_at_execution"]+=int(r["research_eligible"])
            cases+=r["report"]["cases"]
            for arm in cpu:
                n=r["thread_cpu_ns"][arm]
                if type(n) is not int or n<0:raise Conflict("invalid measured resource")
                cpu[arm]+=n
            try:
                gate.current(db,r,b)
                counts["currently_eligible"]+=1
            except ValueError:pass
        body={"campaigns":counts,"matched_cases":cases,"thread_cpu_ns":cpu,"scope":"local shadow transform timing only; excludes orchestration and provider cost","monetary_roi_proven":False,"deployment_authorized":False}
        return {"id":digest(body),**body}
