"""Preregistered multi-cohort methodology qualification, with separated roles.

No post-hoc cohort selection, automatic optimizer replacement, or production authority.
"""
import hashlib
import json
from pathlib import Path
from .core import canonical,digest,Conflict,Forbidden,Missing
from .factory import Factory
from .campaign import Campaign
from .governance import Governance
from .cortex import Cortex
from .novelty import Novelty

def runtime_manifest():
    root=Path(__file__).resolve().parent
    names=("gepa_runtime.py","adaptive_proposer.py","experiments.py","methodology_trial.py","methodology_registry.py","compounding.py")
    return {name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in names}

class MethodologyRegistry:
    def __init__(self,k):self.k=k
    def install(self,db):
        Factory(self.k).install(db);Campaign(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS methodology_trial(id TEXT PRIMARY KEY,suite TEXT UNIQUE NOT NULL,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS methodology_plan(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS methodology_plan_suite(suite TEXT PRIMARY KEY,plan TEXT NOT NULL REFERENCES methodology_plan(id))")
        db.execute("""CREATE TRIGGER IF NOT EXISTS methodology_holdout_guard BEFORE INSERT ON experiment_holdout WHEN EXISTS(SELECT 1 FROM methodology_plan_suite WHERE suite=NEW.suite) AND NOT EXISTS(SELECT 1 FROM methodology_plan_suite WHERE suite=NEW.suite AND plan=json_extract(NEW.report,'$.plan') AND json_extract(NEW.report,'$.scope')='Methodology reserved holdout') BEGIN SELECT RAISE(ABORT,'preregistered methodology cohort'); END""")
        db.execute("CREATE TABLE IF NOT EXISTS methodology_qualification(id TEXT PRIMARY KEY,plan TEXT UNIQUE NOT NULL,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS methodology_release(id TEXT PRIMARY KEY,qualification TEXT UNIQUE NOT NULL,body TEXT NOT NULL)")
    def load(self,db,table,key):
        if table not in ("methodology_plan","methodology_qualification","methodology_release"):raise ValueError("table")
        row=db.execute("SELECT body FROM "+table+" WHERE id=?",(key,)).fetchone()
        if not row:raise Missing("methodology record absent")
        b=json.loads(row[0])
        if digest(b)!=key:raise Conflict("methodology integrity")
        return b
    def freeze(self,token,suites,budget):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="proposer":raise Forbidden("proposer required")
        if not isinstance(suites,list) or not 3<=len(suites)<=8 or any(not isinstance(s,str) for s in suites) or len(set(suites))!=len(suites):raise ValueError("3–8 distinct preregistered suites required")
        if type(budget) is not int or not 200<=budget<=10000:raise ValueError("per-arm cap")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            seen=set()
            for s in suites:
                if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(s,)).fetchone() or db.execute("SELECT 1 FROM methodology_plan_suite WHERE suite=?",(s,)).fetchone():raise Conflict("suite already consumed or preregistered")
                cases=Factory(self.k).load(db,"factory_suite",s)["cases"]
                if len(cases)>100 or budget<sum(c["split"]=="holdout" for c in cases)+4*len(cases):raise ValueError("suite or budget bound")
                if any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000 for c in cases):raise ValueError("bounded text cases")
                inputs={digest(c["input"]) for c in cases}
                if inputs&seen:raise Conflict("preregistered cohort overlap")
                seen.update(inputs);Novelty(self.k).check(db,s,cases)
            b={"suites":sorted(suites),"budget":budget,"proposer":p,"runtime":runtime_manifest(),"criterion":"every cohort positive, no critical failure, Bonferroni .05 across cohorts","authority":"none"}
            key=digest(b)
            db.execute("INSERT INTO methodology_plan VALUES (?,?)",(key,canonical(b)))
            db.executemany("INSERT INTO methodology_plan_suite VALUES (?,?)",[(s,key) for s in suites])
            self.k.event(db,p,"methodology.preregistered",{"id":key,"cohorts":len(suites)})
            return {"id":key,**b}
    def guard(self,db,plan,suite,budget,evaluator):
        self.install(db)
        row=db.execute("SELECT plan FROM methodology_plan_suite WHERE suite=?",(suite,)).fetchone()
        if plan is None:
            if row:raise Conflict("suite reserved for independent methodology plan")
            return None
        b=self.load(db,"methodology_plan",plan)
        if not row or row[0]!=plan or suite not in b["suites"] or budget!=b["budget"] or evaluator==b["proposer"]:raise Conflict("preregistered plan binding")
        if b["runtime"]!=runtime_manifest():raise Conflict("methodology runtime changed")
        return b
    def evaluate(self,token,plan,suite):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator required")
        with self.k.tx() as db:
            self.install(db);b=self.load(db,"methodology_plan",plan)
        from .methodology_trial import MethodologyTrial
        return MethodologyTrial(self.k).run(suite,b["budget"],"operator",plan=plan,token=token)
    def qualify(self,token,plan):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security review required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db);b=self.load(db,"methodology_plan",plan)
            if b["runtime"]!=runtime_manifest() or p==b["proposer"]:raise Conflict("plan stale or review not independent")
            trials=[];evaluators=set();eligible=True
            for suite in b["suites"]:
                row=db.execute("SELECT id,body FROM methodology_trial WHERE suite=?",(suite,)).fetchone()
                if not row:raise Conflict("all preregistered trials must finish")
                r=json.loads(row["body"])
                if digest(r)!=row["id"] or r.get("plan")!=plan or r["suite"]!=suite or r.get("runtime")!=b["runtime"] or r["budget_each"]!=b["budget"]:raise Conflict("trial binding mismatch")
                evaluators.add(r["evaluator"])
                report=r["report"]
                eligible=eligible and report["superiority_signal"] and not report["critical_failures"] and report["p_one_sided"]<=.05/len(b["suites"])
                trials.append(row["id"])
            if p in evaluators or b["proposer"] in evaluators or len(evaluators)<2:raise Forbidden("at least two distinct evaluators and independent security review")
            body={"plan":plan,"trials":trials,"evaluators":sorted(evaluators),"reviewer":p,"eligible":bool(eligible),"authority":"none"}
            key=digest(body)
            old=db.execute("SELECT id FROM methodology_qualification WHERE plan=?",(plan,)).fetchone()
            if old and old[0]!=key:raise Conflict("qualification immutable")
            if not old:
                db.execute("INSERT INTO methodology_qualification VALUES (?,?,?)",(key,plan,canonical(body)))
                self.k.event(db,p,"methodology.qualified",{"id":key,"eligible":bool(eligible)})
            return {"id":key,**body}
    def release(self,token,qualification,evidence):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="release":raise Forbidden("release required")
        if not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(x,str) for x in evidence):raise ValueError("evidence required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            q=self.load(db,"methodology_qualification",qualification);b=self.load(db,"methodology_plan",q["plan"])
            if p in [q["reviewer"],b["proposer"],*q["evaluators"]]:raise Forbidden("independent release required")
            if not q["eligible"] or b["runtime"]!=runtime_manifest():raise Conflict("methodology not eligible")
            c=Cortex(self.k);c.install(db)
            if not all(c.check(db,x,self.k.clock())["usable"] for x in evidence):raise Conflict("evidence unavailable")
            body={"qualification":qualification,"plan":q["plan"],"release":p,"evidence":sorted(set(evidence)),"methodology":"adaptive","authority":"none","automatic_selection":False}
            key=digest(body)
            old=db.execute("SELECT id FROM methodology_release WHERE qualification=?",(qualification,)).fetchone()
            if old and old[0]!=key:raise Conflict("release immutable")
            if not old:
                db.execute("INSERT INTO methodology_release VALUES (?,?,?)",(key,qualification,canonical(body)))
                self.k.event(db,p,"methodology.released",{"id":key})
            return {"id":key,**body}
