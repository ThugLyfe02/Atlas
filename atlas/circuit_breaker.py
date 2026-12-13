"""Mission-level containment with independent, generation-fenced reopening.

Opening a circuit blocks new claims and fences existing work. It never retries
ambiguous effects. Other missions remain available.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing,require_text
from .governance import Governance
from .cortex import Cortex

class CircuitBreaker:
    def __init__(self,k):self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS mission_circuit(mission TEXT PRIMARY KEY REFERENCES mission(id),generation INTEGER NOT NULL,open INTEGER NOT NULL,receipt TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS circuit_history(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
    def get(self,db,mission):
        self.install(db)
        row=db.execute("SELECT * FROM mission_circuit WHERE mission=?",(mission,)).fetchone()
        if not row:return {"mission":mission,"generation":0,"open":False,"receipt":None}
        r=db.execute("SELECT body FROM circuit_history WHERE id=?",(row["receipt"],)).fetchone()
        if not r:raise Conflict("circuit history missing")
        b=json.loads(r[0])
        if digest(b)!=row["receipt"] or b["mission"]!=mission or b["generation"]!=row["generation"] or b["open"]!=bool(row["open"]):raise Conflict("circuit projection mismatch")
        return {**dict(row),"open":bool(row["open"])}
    def blocked(self,db,mission):
        return self.get(db,mission)["open"]
    def _write(self,db,body):
        key=digest(body)
        db.execute("INSERT INTO circuit_history VALUES (?,?)",(key,canonical(body)))
        db.execute("INSERT INTO mission_circuit VALUES (?,?,?,?) ON CONFLICT(mission) DO UPDATE SET generation=excluded.generation,open=excluded.open,receipt=excluded.receipt",(body["mission"],body["generation"],int(body["open"]),key))
        self.k.event(db,body["principal"],"circuit.opened" if body["open"] else "circuit.closed",{"mission":body["mission"],"generation":body["generation"],"receipt":key})
        return {"id":key,**body}
    def trip(self,mission,expected_generation,reason,actor):
        if actor!="operator":raise Forbidden("operator only")
        if type(expected_generation) is not int or expected_generation<0:raise ValueError("generation")
        reason=require_text(reason,"reason",2000)
        with self.k.tx() as db:
            if not db.execute("SELECT 1 FROM mission WHERE id=?",(mission,)).fetchone():raise Missing("mission absent")
            old=self.get(db,mission)
            if old["generation"]!=expected_generation or old["open"]:raise Conflict("stale or already open circuit")
            result=self._write(db,dict(mission=mission,generation=expected_generation+1,open=True,principal=actor,reason=reason,previous=old["receipt"]))
            # Read tasks may be retried according to the existing bounded recovery policy;
            # effectful tasks are always uncertain. Verification-pending effects remain
            # pending but cannot be accepted until the circuit is reopened.
            db.execute("UPDATE task SET expiry=? WHERE mission=? AND status='running'",(self.k.clock(),mission))
            self.k._reconcile(db)
            return result
    def reset(self,token,mission,expected_generation,evidence):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security credential required")
        if type(expected_generation) is not int or expected_generation<1:raise ValueError("generation")
        if not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(e,str) for e in evidence):raise ValueError("evidence")
        with self.k.tx() as db:
            g._guard(token,p,role)(db)
            old=self.get(db,mission)
            if old["generation"]!=expected_generation or not old["open"]:raise Conflict("stale or closed circuit")
            if db.execute("SELECT 1 FROM task WHERE mission=? AND status IN ('running','uncertain')",(mission,)).fetchone():raise Conflict("reconcile ambiguous work before reset")
            c=Cortex(self.k);c.install(db)
            if not all(c.check(db,e,self.k.clock())["usable"] for e in evidence):raise Conflict("reset evidence unavailable")
            return self._write(db,dict(mission=mission,generation=expected_generation+1,open=False,principal=p,evidence=sorted(set(evidence)),previous=old["receipt"]))
    def status(self,mission,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:return self.get(db,mission)
