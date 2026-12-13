"""Portable, redacted research receipts. Export is not authorization to import.
Offline replay requires a separately supplied frozen corpus and trusted receipt ID.
"""
from .core import digest,Conflict,Forbidden
from .treasury import Treasury
from .factory import Factory
from .experiments import transform
from .compounding import paired_gain

class Portability:
    def __init__(self,k): self.k=k
    def export(self,asset,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            t=Treasury(self.k);t.install(db)
            b,r,n=t._usable(db,asset)
            body={"format":"atlas.local-transform.v1","asset":asset,"program":b["program"],"baseline":n["baseline"],"suite":r["suite"],"report":r["report"],"lineage":t._lineage(db,asset),"authority":"none","deployment_authorized":False}
            return {"id":digest(body),"body":body}
    def replay(self,package,expected_id,suite,actor):
        if actor!="operator": raise Forbidden("operator only")
        if not isinstance(package,dict) or set(package)!={"id","body"}: raise ValueError("package schema")
        b=package["body"]
        if digest(b)!=expected_id or package["id"]!=expected_id: raise Conflict("package integrity")
        if b["format"]!="atlas.local-transform.v1" or b["authority"]!="none" or b["deployment_authorized"] is not False or b["suite"]!=suite: raise Conflict("package scope")
        transform("",b["program"]);transform("",b["baseline"])
        with self.k.tx() as db:
            f=Factory(self.k);f.install(db)
            cases=f.load(db,"factory_suite",suite)["cases"]
            hold=[c for c in cases if c["split"]=="holdout"]
            rows=[dict(id=c["id"],baseline=transform(c["input"],b["baseline"])==c["expected"],candidate=transform(c["input"],b["program"])==c["expected"],baseline_cost=len(b["baseline"]),candidate_cost=len(b["program"]),critical=c["critical"]) for c in hold]
            report=paired_gain(rows)
            if report!=b["report"]: raise Conflict("reproduction mismatch")
            return {"package":expected_id,"reproduced":True,"report":report,"current_source_validity_proven":False,"deployment_authorized":False}
