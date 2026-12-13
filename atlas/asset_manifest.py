"""Content-addressed local research manifests and dependency stress inspection."""
import json
from .core import digest,Forbidden,Conflict,Missing
from .treasury import Treasury
from .cortex import Cortex
from .factory import Factory
from .conservation import constraints

def manifest(k,asset,actor):
    if actor!="operator":raise Forbidden("operator only")
    with k.tx() as db:
        t=Treasury(k);t.install(db);f=Factory(k);f.install(db);c=Cortex(k);c.install(db)
        lineage=t._lineage(db,asset);records=[];evidence=set()
        from .qualification_renewal import QualificationRenewal
        from .sealed_evaluation import SealedEvaluation
        renewal=QualificationRenewal(k);sealed=SealedEvaluation(k)
        for a in lineage:
            b,r,n=t._usable_single(db,a)
            for s in (r["suite"],n["source_suite"]):f.load(db,"factory_suite",s)
            records.append({"asset":a,"reproduction":b["reproduction"],"nomination":r["nomination"],"suites":sorted({r["suite"],n["source_suite"]}),"parents":b.get("parents",[]),"program_hash":digest(b["program"])})
            original=b.get("sealed_receipts",[b["sealed_receipt"]] if b.get("sealed_receipt") else [])
            generation,receipts=renewal.current(db,a,original)
            records[-1]["assurance"]={"generation":generation,"receipts":sorted(receipts),"minimum":sealed.minimum(db)}
            for e in b["evidence"]:
                evidence.update(x["id"] for x in c._ancestors(db,e))
        for e in sorted(evidence):
            row=db.execute("SELECT body FROM cortex_node WHERE id=?",(e,)).fetchone()
            if not row or digest(json.loads(row[0]))!=e:raise Conflict("evidence integrity")
        corpus=constraints(db,k,[asset])
        body={"asset":asset,"records":records,"evidence":sorted(evidence),"historical_constraints":digest(sorted(corpus)),"scope":"local research dependency manifest","authority":"none"}
        return {"id":digest(body),**body}

def verify(k,asset,expected,actor):
    current=manifest(k,asset,actor)
    if current["id"]!=expected:raise Conflict("manifest changed")
    return {"id":expected,"verified":True,"external_reproducibility_proven":False}
