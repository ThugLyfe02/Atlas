"""Read-only compliance evidence derived from the verified local journal.

This is a control-evidence report, not a certification or proof of external effects.
"""
from collections import Counter
from .core import digest,Forbidden
from .lab import verified_events

CONTROLS={
 "workload_identity":("identity.issued","identity.revoked"),
 "review_separation":("tribunal.reviewed","tribunal.selected"),
 "effect_accountability":("effect.reserved","effect.receipt","task.reconciled"),
 "intellectual_capital":("capital.registered","capital.frozen","capital.settled","capital.quarantined"),
 "evidence_lifecycle":("cortex.recorded","cortex.revoked","task.evidence_invalidated"),
 "research_qualification":("semantic.frozen","semantic.evaluated","reuse.compared"),
 "resource_admission":("inference.configured","inference.admitted","inference.dispatched"),
 "provider_succession":("succession.proposed","succession.selected")
}

def report(k,actor):
    if actor!="operator":raise Forbidden("operator only")
    with k.tx() as db:
        counts=Counter();first={};last={};head="0"*64;total=0
        for row,_ in verified_events(db):
            kind=row["kind"];counts[kind]+=1;first.setdefault(kind,row["hash"]);last[kind]=row["hash"];head=row["hash"];total+=1
        controls={}
        for name,kinds in CONTROLS.items():
            evidence=[dict(kind=x,count=counts[x],first=first[x],last=last[x]) for x in kinds if counts[x]]
            controls[name]={"observed":bool(evidence),"evidence":evidence,"control_effectiveness_proven":False}
        body={"journal_head":head,"events":total,"controls":controls,"certified":False,"external_validation":False,"scope":"local journal activity only"}
        return {"id":digest(body),**body}
