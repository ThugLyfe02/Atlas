"""Separate credential witness for strict effect verification.
An attestation is not proof that an external service was independently queried.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing,require_text
from .governance import Governance
from .effect_policy import EffectPolicy
from .handoff import Handoff
from .cortex import Cortex

class ExecutionWitness:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS witness_policy(mission TEXT PRIMARY KEY REFERENCES mission(id))")
        Handoff(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS execution_witness(handoff TEXT PRIMARY KEY REFERENCES effect_handoff(id),body TEXT NOT NULL,hash TEXT NOT NULL)")
    def enable(self,mission,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            if not EffectPolicy(self.k).enabled(db,mission):raise Conflict("strict effect policy required")
            if db.execute("SELECT 1 FROM task WHERE mission=? AND attempt>0",(mission,)).fetchone():raise Conflict("configure before claims")
            if db.execute("INSERT OR IGNORE INTO witness_policy VALUES (?)",(mission,)).rowcount:
                self.k.event(db,actor,"witness.enabled",{"mission":mission})
            return {"enabled":True}
    def required(self,db,mission):
        self.install(db)
        return bool(db.execute("SELECT 1 FROM witness_policy WHERE mission=?",(mission,)).fetchone())
    def receipt(self,db,mission,task):
        r=db.execute("SELECT h.id,h.body,o.body AS observation,o.hash FROM effect_handoff h JOIN effect_receipt o ON h.id=o.id WHERE h.mission=? AND h.task=?",(mission,task)).fetchone()
        if not r:raise Conflict("provider receipt absent")
        b=json.loads(r["body"]);o=json.loads(r["observation"])
        if digest(b)!=r["id"] or digest(o)!=r["hash"] or o["handoff"]!=r["id"] or b["mission"]!=mission or b["task"]!=task:raise Conflict("provider receipt integrity")
        return r["id"],r["hash"],b,o
    def attest(self,token,mission,task,result_hash,provider_ref,evidence):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator credential required")
        provider_ref=require_text(provider_ref,"provider reference",2000)
        if not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(x,str) for x in evidence):raise ValueError("evidence required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db)
            if not self.required(db,mission):raise Conflict("witness policy not enabled")
            t=self.k.task(db,mission,task)
            if t["status"]!="verification" or not t["result"] or digest(json.loads(t["result"]))!=result_hash:raise Conflict("result not awaiting witness")
            h,o,b,obs=self.receipt(db,mission,task)
            if p==b["principal"] or provider_ref!=obs["provider_ref"]:raise Forbidden("witness identity or reference mismatch")
            c=Cortex(self.k);c.install(db)
            if not all(c.check(db,x,self.k.clock())["usable"] for x in evidence):raise Conflict("witness evidence unavailable")
            body={"handoff":h,"receipt":o,"mission":mission,"task":task,"result":result_hash,"reviewer":p,"evidence":sorted(set(evidence)),"trust":"credential-separated attestation"}
            key=digest(body)
            old=db.execute("SELECT hash FROM execution_witness WHERE handoff=?",(h,)).fetchone()
            if old and old[0]!=key:raise Conflict("witness immutable")
            if not old:
                db.execute("INSERT INTO execution_witness VALUES (?,?,?)",(h,canonical(body),key))
                self.k.event(db,p,"witness.attested",{"mission":mission,"task":task,"id":key})
            return {"id":key,**body}
    def guard(self,db,t,result_hash):
        if json.loads(t["spec"])["effect"]=="read" or not self.required(db,t["mission"]):return
        h,o,b,_=self.receipt(db,t["mission"],t["id"])
        r=db.execute("SELECT body,hash FROM execution_witness WHERE handoff=?",(h,)).fetchone()
        if not r:raise Conflict("separate execution witness required")
        w=json.loads(r["body"])
        if digest(w)!=r["hash"] or (w["handoff"],w["receipt"],w["mission"],w["task"],w["result"])!=(h,o,t["mission"],t["id"],result_hash) or w["reviewer"]==b["principal"]:raise Conflict("witness integrity")
        c=Cortex(self.k);c.install(db)
        if not all(c.check(db,x,self.k.clock())["usable"] for x in w["evidence"]):raise Conflict("witness evidence unavailable")
