"""Content-addressed bounded capability composition with independently frozen contracts.
Composed behavior must pass its own cohort; component qualification is insufficient.
No network calls, arbitrary code, or production authority.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .qualification_lock import QualificationLock
from .treasury import Treasury
from .factory import Factory
from .campaign import Campaign
from .governance import Governance
from .experiments import transform

ABI={"version":"atlas.text.v1","input":"bounded-unicode-text","output":"bounded-unicode-text","max_chars":10000}

class CapabilityCompiler:
    def __init__(self,k):self.k=k
    def install(self,db):
        Treasury(self.k).install(db);Factory(self.k).install(db);Campaign(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS compiled_plan(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS compiled_qualification(id TEXT PRIMARY KEY,plan TEXT NOT NULL,suite TEXT UNIQUE NOT NULL,body TEXT NOT NULL)")
    def compile(self,components,actor):
        if actor!="operator":raise Forbidden("operator only")
        if not isinstance(components,list) or not 2<=len(components)<=4:raise ValueError("2–4 components")
        with self.k.tx() as db:
            self.install(db);q=QualificationLock(self.k);pins=[]
            for c in components:
                if not isinstance(c,dict) or set(c)!={"asset","receipt","min_correct_bps"}:raise ValueError("component schema")
                m=c["min_correct_bps"]
                if type(m) is not int or not 1<=m<=10000:raise ValueError("correctness bounds")
                pins.append(q.snapshot(db,c["asset"],c["receipt"],m))
            if len({p["asset"] for p in pins})!=len(pins):raise ValueError("distinct assets required")
            body={"abi":ABI,"components":pins,"authority":"none"}
            key=digest(body);db.execute("INSERT OR IGNORE INTO compiled_plan VALUES (?,?)",(key,canonical(body)))
            return {"id":key,**body}
    def load(self,db,plan):
        row=db.execute("SELECT body FROM compiled_plan WHERE id=?",(plan,)).fetchone()
        if not row:raise Missing("compiled plan absent")
        b=json.loads(row[0])
        if digest(b)!=plan or b["abi"]!=ABI or b["authority"]!="none":raise Conflict("compiled plan integrity")
        if "package_lock" in b:
            from .intelligence_packages import IntelligencePackages
            if IntelligencePackages(self.k).guard_lock(db,b["package_lock"])!=b["components"]:raise Conflict("package plan binding mismatch")
        q=QualificationLock(self.k);programs=[]
        for p in b["components"]:
            if q.snapshot(db,p["asset"],p["benchmark"],p["minimum_correct_bps"])!=p:raise Conflict("component qualification changed")
            programs.append(Treasury(self.k)._usable(db,p["asset"])[0]["program"])
        if "optimization" in b:
            from .pipeline_optimizer import rewrite
            o=b["optimization"]
            if set(o)!={"source","rule","programs"} or o["rule"]!="identity-strip-v1":raise Conflict("unsupported optimization")
            source=db.execute("SELECT body FROM compiled_plan WHERE id=?",(o["source"],)).fetchone()
            if not source:raise Missing("optimization source absent")
            original=json.loads(source[0])
            if digest(original)!=o["source"] or "optimization" in original or original!={k:v for k,v in b.items() if k!="optimization"}:raise Conflict("optimization source mismatch")
            if o["programs"]!=rewrite(programs):raise Conflict("optimization rewrite mismatch")
            programs=o["programs"]
        return b,programs
    @staticmethod
    def apply(programs,value):
        if not isinstance(value,str) or len(value)>ABI["max_chars"]:raise ValueError("ABI input bound")
        for program in programs:
            value=transform(value,program)
            if len(value)>ABI["max_chars"]:raise Conflict("ABI output bound")
        return value
    def qualify(self,token,plan,suite,min_correct_bps):
        g=Governance(self.k);principal,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator required")
        if type(min_correct_bps) is not int or not 1<=min_correct_bps<=10000:raise ValueError("correctness bounds")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db);self.install(db);b,programs=self.load(db,plan)
            for p in b["components"]:
                a,r,n=Treasury(self.k)._usable(db,p["asset"])
                if principal in (n["proposer"],a["release_principal"]):raise Forbidden("separate evaluator required")
            f=Factory(self.k);cases=f.load(db,"factory_suite",suite)["cases"]
            if any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>10000 for c in cases):raise ValueError("bounded text cohort")
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone():raise Conflict("holdout consumed")
            inputs={digest(c["input"]) for c in cases}
            for row in db.execute("SELECT s.id FROM factory_suite s JOIN experiment_holdout h ON h.suite=s.id"):
                if inputs & {digest(c["input"]) for c in f.load(db,"factory_suite",row[0])["cases"]}:raise Conflict("prior cohort overlap")
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,cases)
            hold=[c for c in cases if c["split"]=="holdout"]
            if len(hold)<10 or not any(c["critical"] for c in hold):raise ValueError("ten holdout cases and critical coverage required")
            correct=0;failed=[]
            for c in hold:
                ok=self.apply(programs,c["input"])==c["expected"]
                correct+=int(ok)
                if not ok and c["critical"]:failed.append(c["id"])
            body={"plan":plan,"suite":suite,"evaluator":principal,"cases":len(hold),"correct":correct,"critical_failures":sorted(failed),"minimum_correct_bps":min_correct_bps,"eligible":not failed and correct*10000>=min_correct_bps*len(hold),"authority":"none"}
            key=digest(body)
            db.execute("INSERT INTO compiled_qualification VALUES (?,?,?,?)",(key,plan,suite,canonical(body)))
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical({"id":key,"scope":"compiled qualification"})))
            self.k.event(db,principal,"compiled.qualified",{"id":key,"eligible":body["eligible"]})
            return {"id":key,**body}
    def execute(self,receipt,inputs,actor):
        if actor!="operator":raise Forbidden("operator only")
        if not isinstance(inputs,list) or not 1<=len(inputs)<=100 or any(not isinstance(x,str) or len(x)>1000 for x in inputs):raise ValueError("bounded inputs")
        with self.k.tx() as db:
            self.install(db)
            row=db.execute("SELECT body,plan,suite FROM compiled_qualification WHERE id=?",(receipt,)).fetchone()
            if not row:raise Missing("compiled qualification absent")
            b=json.loads(row["body"])
            if digest(b)!=receipt or b["plan"]!=row["plan"] or b["suite"]!=row["suite"] or not b["eligible"]:raise Conflict("compiled qualification unavailable")
            from .qualification_freshness import QualificationFreshness
            QualificationFreshness(self.k).guard(db,"composition",receipt)
            _,programs=self.load(db,b["plan"])
            outputs=[self.apply(programs,x) for x in inputs]
            proof={"qualification":receipt,"plan":b["plan"],"input_hash":digest(inputs),"output_hash":digest(outputs)}
            self.k.event(db,actor,"compiled.executed",{"id":digest(proof),"qualification":receipt})
            return {"id":digest(proof),"proof":proof,"outputs":outputs,"deployment_authorized":False}
