"""Frozen, credential-separated shadow comparisons for local Treasury programs."""
import json
import time
from .core import canonical,digest,Conflict,Forbidden,Missing
from .governance import Governance
from .treasury import Treasury
from .factory import Factory
from .campaign import Campaign
from .experiments import transform
from .compounding import paired_gain
from .conservation import check

class ShadowCampaign:
    def __init__(self,k):self.k=k
    def install(self,db):
        Treasury(self.k).install(db);Factory(self.k).install(db);Campaign(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS shadow_plan(id TEXT PRIMARY KEY,suite TEXT UNIQUE NOT NULL,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS shadow_result(id TEXT PRIMARY KEY,plan TEXT UNIQUE NOT NULL REFERENCES shadow_plan(id),body TEXT NOT NULL)")
    def freeze(self,token,baseline,candidate,suite):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="proposer":raise Forbidden("proposer only")
        if baseline==candidate:raise ValueError("distinct assets required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db);t=Treasury(self.k);f=Factory(self.k)
            cases=f.load(db,"factory_suite",suite)["cases"]
            inputs={digest(c["input"]) for c in cases}
            if any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000 for c in cases):raise ValueError("bounded text cohort")
            ancestors=set(t._lineage(db,baseline)+t._lineage(db,candidate))
            from .cohort import linked_suites
            for a in ancestors:
                _,r,n=t._usable_single(db,a)
                prior={r["suite"],n["source_suite"]}|linked_suites(db,a)
                for table in ("frontier_trial","meta_ablation","reuse_trial"):
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name=? AND type='table'",(table,)).fetchone():
                        prior.update(x[0] for x in db.execute("SELECT suite FROM "+table+" WHERE asset=?",(a,)))
                for sid in prior:
                    if inputs & {digest(c["input"]) for c in f.load(db,"factory_suite",sid)["cases"]}:raise Conflict("cohort overlap")
            # Reserve exact input fingerprints across shadow campaigns, including renamed suites.
            db.execute("CREATE TABLE IF NOT EXISTS shadow_input(fingerprint TEXT PRIMARY KEY,plan TEXT NOT NULL REFERENCES shadow_plan(id))")
            body=dict(baseline=baseline,candidate=candidate,suite=suite,proposer=p,ancestors=sorted(ancestors),authority="none")
            key=digest(body)
            if db.execute("SELECT 1 FROM shadow_plan WHERE id=?",(key,)).fetchone():return key
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,cases)
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone():raise Conflict("holdout consumed")
            if db.execute("SELECT 1 FROM shadow_plan WHERE suite=?",(suite,)).fetchone():raise Conflict("suite reserved")
            if any(db.execute("SELECT 1 FROM shadow_input WHERE fingerprint=?",(x,)).fetchone() for x in inputs):raise Conflict("shadow input overlap")
            db.execute("INSERT INTO shadow_plan VALUES (?,?,?)",(key,suite,canonical(body)))
            db.executemany("INSERT INTO shadow_input VALUES (?,?)",[(x,key) for x in sorted(inputs)])
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical({"id":key,"scope":"reserved shadow cohort"})))
            self.k.event(db,p,"shadow.frozen",{"id":key,"suite":suite})
            return key
    def execute(self,token,plan):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator only")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db);t=Treasury(self.k);f=Factory(self.k)
            row=db.execute("SELECT body FROM shadow_plan WHERE id=?",(plan,)).fetchone()
            if not row:raise Missing("plan absent")
            b=json.loads(row[0])
            if digest(b)!=plan:raise Conflict("plan integrity")
            if p==b["proposer"]:raise Forbidden("self evaluation")
            if db.execute("SELECT 1 FROM shadow_result WHERE plan=?",(plan,)).fetchone():raise Conflict("plan consumed")
            a,_,_=t._usable(db,b["baseline"]);c,_,_=t._usable(db,b["candidate"])
            cases=[x for x in f.load(db,"factory_suite",b["suite"])["cases"] if x["split"]=="holdout"]
            rows=[];cpu=[0,0]
            for index,x in enumerate(cases):
                programs=[a["program"],c["program"]];outputs=[None,None]
                for i in ((0,1) if index%2==0 else (1,0)):
                    start=time.thread_time_ns();outputs[i]=transform(x["input"],programs[i]);cpu[i]+=time.thread_time_ns()-start
                rows.append(dict(id=x["id"],baseline=outputs[0]==x["expected"],candidate=outputs[1]==x["expected"],baseline_cost=len(programs[0]),candidate_cost=len(programs[1]),critical=x["critical"]))
            report=paired_gain(rows);conservation=check(db,self.k,c["program"],[b["baseline"],b["candidate"]])
            body=dict(plan=plan,evaluator=p,report=report,conservation=conservation,thread_cpu_ns={"baseline":cpu[0],"candidate":cpu[1]},research_eligible=report["superiority_signal"] and conservation["passed"],scope="local deterministic shadow comparison; CPU timing diagnostic only",deployment_authorized=False)
            key=digest(body)
            db.execute("INSERT INTO shadow_result VALUES (?,?,?)",(key,plan,canonical(body)))
            self.k.event(db,p,"shadow.executed",{"id":key,"plan":plan,"eligible":body["research_eligible"]})
            return {"id":key,**body}
