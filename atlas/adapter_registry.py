"""Fail-closed admission for independently reviewed, pinned adapter artifacts.
An admission record is not a sandbox, a runtime launcher, or proof of a live test.
"""
import json
from .core import canonical,digest,identifier,Forbidden,Conflict,Missing

CONTRACTS={
"hindsight":"memory","graphiti":"graph","nemo-gym":"training","oasis":"simulation",
"lean4":"proof","ray":"compute","vllm":"inference","infinitary-apps":"engineering",
"rakazo":"operations","gepa":"optimization","openhands":"engineering",
"promptfoo":"evaluation","temporal":"workflow","dspy":"optimization",
"opa":"policy","in-toto":"provenance","otel-collector":"telemetry","mlflow":"experiment-tracking","mcp-sdk":"protocol","xyflow":"graph-ui","echarts":"visualization","twenty":"crm"}
GATES=("protocol","scope","failure","budget","provenance")
def sha(x):
    if not isinstance(x,str) or len(x)!=64 or any(c not in "0123456789abcdef" for c in x): raise ValueError("SHA-256 required")
    return x
class AdapterRegistry:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS adapter_manifest(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS adapter_qualification(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS adapter_revoked(id TEXT PRIMARY KEY REFERENCES adapter_manifest(id))")
    def register(self,engine,revision,artifact,author,actor):
        if actor!="operator": raise Forbidden("operator only")
        if engine not in CONTRACTS or not isinstance(revision,str) or len(revision)!=40 or any(c not in "0123456789abcdef" for c in revision): raise ValueError("invalid engine or revision")
        identifier(author); sha(artifact)
        body=dict(engine=engine,revision=revision,artifact=artifact,author=author,capability=CONTRACTS[engine],authority="none")
        key=digest(body)
        with self.k.tx() as db:
            self.install(db)
            db.execute("INSERT OR IGNORE INTO adapter_manifest VALUES (?,?)",(key,canonical(body)))
        return key
    def attest(self,manifest,reviewer,gates,receipt,actor):
        if actor!="operator": raise Forbidden("operator only")
        identifier(reviewer); sha(receipt)
        if not isinstance(gates,dict) or set(gates)!=set(GATES) or any(type(v) is not bool for v in gates.values()): raise ValueError("complete gate results required")
        with self.k.tx() as db:
            self.install(db)
            row=db.execute("SELECT body FROM adapter_manifest WHERE id=?",(manifest,)).fetchone()
            if not row: raise Missing("manifest absent")
            m=json.loads(row[0])
            if digest(m)!=manifest: raise Conflict("manifest integrity")
            if m["author"]==reviewer: raise Forbidden("self-review")
            body=dict(manifest=manifest,reviewer=reviewer,gates=gates,receipt=receipt,trust="operator-attested")
            key=digest(body)
            db.execute("INSERT OR IGNORE INTO adapter_qualification VALUES (?,?)",(key,canonical(body)))
            return key
    def status(self,manifest,qualification,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            rows=[]
            for table,key in (("adapter_manifest",manifest),("adapter_qualification",qualification)):
                r=db.execute("SELECT body FROM "+table+" WHERE id=?",(key,)).fetchone()
                if not r: raise Missing("record absent")
                body=json.loads(r[0])
                if digest(body)!=key: raise Conflict("record integrity")
                rows.append(body)
            m,q=rows
            if q["manifest"]!=manifest or m["author"]==q["reviewer"]: raise Conflict("qualification mismatch")
            revoked=bool(db.execute("SELECT 1 FROM adapter_revoked WHERE id=?",(manifest,)).fetchone())
            return {"manifest":manifest,"review_eligible":not revoked and all(q["gates"].values()),"revoked":revoked,"runtime_authorized":False,"trust":q["trust"]}
    def revoke(self,manifest,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            if not db.execute("SELECT 1 FROM adapter_manifest WHERE id=?",(manifest,)).fetchone(): raise Missing("manifest absent")
            db.execute("INSERT OR IGNORE INTO adapter_revoked VALUES (?)",(manifest,))
        return {"revoked":True}
