"""Governed selection of qualified research methodology, never production authority.

Selection is immutable per generation. A revoked or stale selection fails closed;
the operator may explicitly use the legacy experimental path, never implicitly
fall back from a qualified run. Qualifications concern the bounded local DSL.
"""
import json
from .core import canonical,digest,identifier,Conflict,Forbidden,Missing
from .governance import Governance
from .methodology_registry import MethodologyRegistry,runtime_manifest
from .cortex import Cortex
from .factory import Factory

class MethodologySelection:
    def __init__(self,k):self.k=k
    def install(self,db):
        MethodologyRegistry(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS methodology_selection(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS methodology_active(slot TEXT PRIMARY KEY,generation INTEGER NOT NULL,receipt TEXT NOT NULL REFERENCES methodology_selection(id))")
        db.execute("CREATE TABLE IF NOT EXISTS methodology_revoked(id TEXT PRIMARY KEY REFERENCES methodology_release(id))")
    def validate(self,db,release):
        self.install(db);r=MethodologyRegistry(self.k)
        b=r.load(db,"methodology_release",release)
        if db.execute("SELECT 1 FROM methodology_revoked WHERE id=?",(release,)).fetchone():raise Conflict("methodology revoked")
        q=r.load(db,"methodology_qualification",b["qualification"])
        p=r.load(db,"methodology_plan",q["plan"])
        if b["plan"]!=q["plan"] or not q["eligible"] or b["methodology"]!="adaptive" or p["runtime"]!=runtime_manifest():raise Conflict("methodology assurance stale")
        if len(q["trials"])!=len(p["suites"]) or len(set(q["evaluators"]))<2 or len({p["proposer"],q["reviewer"],b["release"],*q["evaluators"]})!=3+len(q["evaluators"]):raise Conflict("methodology role integrity")
        seen=set();shapes=set();evaluators=set()
        for suite,trial in zip(p["suites"],q["trials"]):
            row=db.execute("SELECT body,suite FROM methodology_trial WHERE id=?",(trial,)).fetchone()
            if not row:raise Missing("trial absent")
            t=json.loads(row["body"])
            if digest(t)!=trial or row["suite"]!=suite or t["suite"]!=suite or t.get("plan")!=q["plan"] or t.get("runtime")!=p["runtime"] or t["budget_each"]!=p["budget"]:raise Conflict("trial binding")
            if db.execute("SELECT 1 FROM methodology_plan_suite WHERE suite=? AND plan=?",(suite,q["plan"])).fetchone() is None:raise Conflict("preregistration missing")
            h=db.execute("SELECT report FROM experiment_holdout WHERE suite=?",(suite,)).fetchone()
            if not h or json.loads(h[0]).get("id")!=trial:raise Conflict("trial settlement missing")
            report=t["report"]
            if not report["superiority_signal"] or report["critical_failures"] or report["p_one_sided"]>.05/len(p["suites"]):raise Conflict("trial not eligible")
            evaluators.add(t["evaluator"])
            cases=Factory(self.k).load(db,"factory_suite",suite)["cases"]
            inputs={digest(c["input"]) for c in cases}
            if inputs&seen:raise Conflict("cohort overlap")
            seen.update(inputs)
            shapes.add(tuple(sum(c["split"]==s for c in cases) for s in ("train","validation","holdout")))
        if evaluators!=set(q["evaluators"]):raise Conflict("evaluator projection mismatch")
        c=Cortex(self.k);c.install(db)
        if not all(c.check(db,e,self.k.clock())["usable"] for e in b["evidence"]):raise Conflict("methodology evidence unavailable")
        return b,p,shapes
    def select(self,token,slot,release,expected_generation):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="release":raise Forbidden("release required")
        identifier(slot)
        if type(expected_generation) is not int or expected_generation<0:raise ValueError("generation")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            b,_,_=self.validate(db,release)
            q=MethodologyRegistry(self.k).load(db,"methodology_qualification",b["qualification"])
            plan=MethodologyRegistry(self.k).load(db,"methodology_plan",q["plan"])
            if p in [q["reviewer"],plan["proposer"],*q["evaluators"]]:raise Forbidden("independent selection required")
            old=db.execute("SELECT generation,receipt FROM methodology_active WHERE slot=?",(slot,)).fetchone()
            gen=old["generation"] if old else 0
            if gen!=expected_generation:raise Conflict("stale selection generation")
            body={"slot":slot,"generation":gen+1,"release":release,"selector":p,"previous":old["receipt"] if old else None,"authority":"none"}
            key=digest(body)
            db.execute("INSERT INTO methodology_selection VALUES (?,?)",(key,canonical(body)))
            db.execute("INSERT INTO methodology_active VALUES (?,?,?) ON CONFLICT(slot) DO UPDATE SET generation=excluded.generation,receipt=excluded.receipt",(slot,gen+1,key))
            self.k.event(db,p,"methodology.selected",{"id":key,"slot":slot,"generation":gen+1})
            return {"id":key,**body}
    def revoke(self,token,release):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db);MethodologyRegistry(self.k).load(db,"methodology_release",release)
            if db.execute("INSERT OR IGNORE INTO methodology_revoked VALUES (?)",(release,)).rowcount:self.k.event(db,p,"methodology.revoked",{"id":release})
            return {"revoked":True}
    def current(self,db,slot):
        self.install(db);identifier(slot)
        row=db.execute("SELECT generation,receipt FROM methodology_active WHERE slot=?",(slot,)).fetchone()
        if not row:raise Missing("methodology selection absent")
        record=db.execute("SELECT body FROM methodology_selection WHERE id=?",(row["receipt"],)).fetchone()
        if not record:raise Missing("selection receipt absent")
        b=json.loads(record[0])
        if digest(b)!=row["receipt"] or b["slot"]!=slot or b["generation"]!=row["generation"]:raise Conflict("selection projection integrity")
        return row["receipt"],b
    def admission(self,db,slot,cases,budget):
        key,b=self.current(db,slot);_,p,shapes=self.validate(db,b["release"])
        shape=tuple(sum(c["split"]==s for c in cases) for s in ("train","validation","holdout"))
        # Trial charges one final evaluation per arm; GEPA campaign charges two.
        # Match the qualified search ceiling exactly, and restrict to tested split sizes.
        if shape not in shapes or budget!=p["budget"]+shape[2]:raise Conflict("outside qualified methodology resource envelope")
        return {"selection":key,"slot":slot,"generation":b["generation"],"release":b["release"],"methodology":"adaptive"}
    def status(self,slot,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            key,b=self.current(db,slot)
            try:self.validate(db,b["release"]);usable=True
            except (Conflict,Missing,Forbidden):usable=False
            return {"selection":key,**b,"currently_qualified":usable,"fallback":"explicit experimental fixed run only","deployment_authorized":False}
