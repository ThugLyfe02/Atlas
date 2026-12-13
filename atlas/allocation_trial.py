"""Preregistered matched-pair comparison of allocation policies.

The predictor is advisory; execution still requires ordinary GEPA admission
and independent Treasury qualification. Equal ceilings, not equal actual
spend. Frozen outcomes are descriptive, not a causal or significance claim.
"""
import json
import secrets
from .core import canonical,digest,Conflict,Forbidden,Missing
from .governance import Governance
from .factory import Factory
from .novelty import Novelty
from .methodology_allocation import MethodologyAllocation
from .methodology_selection import MethodologySelection
from .predictor_qualification import PredictorQualification
from .research_predictor import ResearchPredictor,fit,predict
from .research_portfolio import allocate
from .research_admission import ResearchAdmission
from .treasury import Treasury
from .lab import verified_events

ARMS=("reference","predictive")
VERSION="matched-allocation-v1"

def assignments(pairs,seed):
    """Pairwise randomization using a frozen 256-bit seed; no outcome input."""
    out={a:[] for a in ARMS}
    for pair in pairs:
        order=sorted(pair,key=lambda o:o["suite"])
        flip=int(digest([seed,[o["suite"] for o in order]])[-1],16)%2
        out["reference"].append(order[flip])
        out["predictive"].append(order[1-flip])
    return out

def arm_plans(design,trial):
    if design["version"]!=VERSION:raise Conflict("allocation policy version")
    model=design["model"];cap=design["budget_each"];risk=design["risk_each"]
    quantum=max(1,(cap+999)//1000)
    plans={}
    for arm,options in assignments(design["pairs"],design["seed"]).items():
        records=[];candidates=[]
        for o in options:
            estimate=predict(model,o["binding"]["release"],"exploitation")
            weight=o["historical_bps"] if arm=="reference" else estimate["candidate_bps"]
            records.append({**o,"prediction":estimate,"weight_bps":weight})
            candidates.append({"id":o["suite"],"cost":(o["budget"]+quantum-1)//quantum,"risk":o["risk"],"value":o["value"],"confidence_bps":weight})
        result=allocate(candidates,cap//quantum,risk)
        chosen=set(result["selected"])
        cost=sum(o["budget"] for o in records if o["suite"] in chosen)
        selected_risk=sum(o["risk"] for o in records if o["suite"] in chosen)
        if cost>cap or selected_risk>risk:raise Conflict("arm exceeded ceiling")
        plans[arm]={"trial":trial,"arm":arm,"options":sorted(records,key=lambda o:o["suite"]),
                    "selected":sorted(chosen),"budget":cap,"risk_cap":risk,"reserved_upper_bound":cost,
                    "cost_quantum":quantum,"optimizer":result,"exploration":{"selected":[]},
                    "journal_head":design["journal_head"],"authority":"none",
                    "scope":"preregistered matched allocation comparison; no execution authority"}
    return plans

class AllocationTrial:
    def __init__(self,k):self.k=k
    def install(self,db):
        ResearchPredictor(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS allocation_trial(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS allocation_trial_suite(suite TEXT PRIMARY KEY,trial TEXT NOT NULL,plan TEXT NOT NULL,selected INTEGER NOT NULL CHECK(selected IN (0,1)))")
        db.execute("CREATE TABLE IF NOT EXISTS allocation_trial_input(id TEXT PRIMARY KEY,suite TEXT NOT NULL REFERENCES allocation_trial_suite(suite))")
        db.execute("CREATE TABLE IF NOT EXISTS allocation_trial_score(id TEXT PRIMARY KEY,trial TEXT UNIQUE NOT NULL,body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS allocation_trial_audit(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        # Backstop all holdout-consuming engines. No arbitrary scope can claim
        # a suite locked to the trial, including an unselected opportunity.
        db.execute("""CREATE TRIGGER IF NOT EXISTS allocation_trial_holdout_guard
            BEFORE INSERT ON experiment_holdout
            WHEN EXISTS(SELECT 1 FROM allocation_trial_suite WHERE suite=NEW.suite)
            AND NOT EXISTS(SELECT 1 FROM allocation_trial_suite
                WHERE suite=NEW.suite AND selected=1
                  AND plan=json_extract(NEW.report,'$.allocation')
                  AND json_extract(NEW.report,'$.scope')='GEPA reserved holdout')
            BEGIN SELECT RAISE(ABORT,'allocation trial suite reserved'); END""")
    def load(self,db,trial):
        row=db.execute("SELECT body FROM allocation_trial WHERE id=?",(trial,)).fetchone()
        if not row:raise Missing("allocation trial absent")
        b=json.loads(row[0])
        if digest(b)!=trial:raise Conflict("allocation trial integrity")
        return b
    def freeze(self,token,pairs,budget_each,risk_each,predictor_slot,horizon):
        g=Governance(self.k);principal,role=g.authenticate(token)
        if role!="proposer":raise Forbidden("proposer required")
        if not isinstance(pairs,list) or not 2<=len(pairs)<=40:raise ValueError("2–40 matched pairs")
        if type(budget_each) is not int or not 100<=budget_each<=10000000 or type(risk_each) is not int or not 0<=risk_each<=100:raise ValueError("arm budget or risk")
        if type(horizon) is not int or not 60<=horizon<=30*86400:raise ValueError("delivery horizon")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db);self.install(db)
            predictor=PredictorQualification(self.k).admission(db,predictor_slot,horizon)
            # Require actual shared budget admission, not merely an estimate.
            admission=ResearchAdmission(self.k).snapshot(db)
            if not admission["configured"] or 2*budget_each>admission["cap"]-admission["charged"]:raise Conflict("shared research budget required for both arms")
            now=self.k.clock()
            learner=ResearchPredictor(self.k)
            training,sources,head=learner.training(db,horizon,now);model=fit(training)
            historical=MethodologyAllocation(self.k).history(db)
            f=Factory(self.k);m=MethodologySelection(self.k)
            # Exact input separation, even if optional novelty policy is off.
            prior=db.execute("SELECT suite FROM experiment_holdout ORDER BY suite LIMIT 10001").fetchall()
            if len(prior)>10000:raise Conflict("trial history bound")
            exposed=set()
            for row in prior:exposed.update(digest(c["input"]) for c in f.load(db,"factory_suite",row[0])["cases"])
            clean=[];seen=set();inputs={}
            quantum=max(1,(budget_each+999)//1000)
            for pair in pairs:
                if not isinstance(pair,list) or len(pair)!=2:raise ValueError("pair schema")
                records=[];shapes=[]
                for o in pair:
                    if not isinstance(o,dict) or set(o)!={"suite","slot","budget","risk","value"}:raise ValueError("opportunity schema")
                    suite=o["suite"]
                    if not isinstance(suite,str) or suite in seen:raise ValueError("distinct suites")
                    if type(o["budget"]) is not int or not 100<=o["budget"]<=10000 or o["budget"]>budget_each or (o["budget"]+quantum-1)//quantum>1000:raise ValueError("option budget")
                    if type(o["risk"]) is not int or not 0<=o["risk"]<=risk_each or type(o["value"]) is not int or not 1<=o["value"]<=1000000:raise ValueError("option risk or value")
                    if db.execute("SELECT 1 FROM allocation_trial_suite WHERE suite=?",(suite,)).fetchone():raise Conflict("trial suite already reserved")
                    cases=f.load(db,"factory_suite",suite)["cases"];Novelty(self.k).check(db,suite,cases)
                    if len(cases)>100 or any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000 for c in cases):raise ValueError("bounded text cohort")
                    keys={digest(c["input"]) for c in cases}
                    if keys&exposed or keys.intersection(inputs):raise Conflict("trial input overlap")
                    inputs.update({x:suite for x in keys});seen.add(suite)
                    shape=tuple(sum(c["split"]==s for c in cases) for s in ("train","validation","holdout"))
                    if o["budget"]<2*shape[2]+4*len(cases):raise ValueError("insufficient search budget")
                    binding=m.admission(db,o["slot"],cases,o["budget"])
                    weight=historical.get(binding["release"],{}).get("conservative_conversion_bps",0)
                    records.append({**o,"binding":binding,"historical_bps":weight})
                    shapes.append((shape,sum(c["critical"] for c in cases if c["split"]=="holdout")))
                a,z=records
                if shapes[0]!=shapes[1] or any(a[x]!=z[x] for x in ("binding","budget","risk","value","historical_bps")):raise Conflict("unmatched opportunities")
                clean.append(sorted(records,key=lambda o:o["suite"]))
            clean.sort(key=lambda pair:pair[0]["suite"])
            # Draw after validation; every accepted pool member is reserved.
            body={"version":VERSION,"proposer":principal,"pairs":clean,"seed":secrets.token_hex(32),
                  "budget_each":budget_each,"risk_each":risk_each,"horizon":horizon,
                  "created":now,"deadline":now+horizon,"journal_head":head,
                  "predictor":predictor,"training_scores":sources,"training_hash":digest(training),
                  "model":model,"authority":"none"}
            trial=digest(body);plans=arm_plans(body,trial)
            db.execute("INSERT INTO allocation_trial VALUES (?,?)",(trial,canonical(body)))
            ids={}
            for arm,plan in plans.items():
                key=digest(plan);ids[arm]=key
                db.execute("INSERT INTO methodology_allocation VALUES (?,?)",(key,canonical(plan)))
                db.executemany("INSERT INTO allocation_trial_suite VALUES (?,?,?,?)",
                               [(o["suite"],trial,key,int(o["suite"] in plan["selected"])) for o in plan["options"]])
            db.executemany("INSERT INTO allocation_trial_input VALUES (?,?)",sorted(inputs.items()))
            self.k.event(db,principal,"allocation.trial_frozen",{"id":trial,"plans":ids})
            return {"id":trial,**body,"plans":{a:{"id":ids[a],**plans[a]} for a in ARMS}}
    def guard(self,db,trial,plan,suite):
        self.install(db);b=self.load(db,trial)
        if self.k.clock()>=b["deadline"]:raise Conflict("allocation trial admission closed")
        row=db.execute("SELECT trial,plan,selected FROM allocation_trial_suite WHERE suite=?",(suite,)).fetchone()
        if not row or row["trial"]!=trial or row["plan"]!=plan or not row["selected"]:raise Conflict("trial reservation mismatch")
        binding=PredictorQualification(self.k).admission(db,b["predictor"]["slot"],b["horizon"])
        if binding!=b["predictor"]:raise Conflict("trial predictor selection changed")
    def replay(self,db,trial,b):
        learner=ResearchPredictor(self.k)
        training,sources,head=learner.training(db,b["horizon"],b["created"],b["journal_head"])
        if sources!=b["training_scores"] or digest(training)!=b["training_hash"] or fit(training)!=b["model"] or head!=b["journal_head"]:raise Conflict("trial training replay")
        plans=arm_plans(b,trial);ids={a:digest(p) for a,p in plans.items()}
        allocator=MethodologyAllocation(self.k);suites={}
        for a,plan in plans.items():
            if allocator.load(db,ids[a])!=plan:raise Conflict("trial plan replay")
            for o in plan["options"]:
                row=db.execute("SELECT trial,plan,selected FROM allocation_trial_suite WHERE suite=?",(o["suite"],)).fetchone()
                selected=o["suite"] in plan["selected"]
                if not row or tuple(row)!=(trial,ids[a],int(selected)):raise Conflict("trial suite projection")
                suites[o["suite"]]={"arm":a,"plan":ids[a],"selected":selected,"budget":o["budget"],"binding":o["binding"]}
        return plans,ids,suites
    def score(self,token,trial):
        g=Governance(self.k);principal,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator required")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db);self.install(db);b=self.load(db,trial)
            if principal==b["proposer"]:raise Forbidden("independent evaluation required")
            if self.k.clock()<b["deadline"]:raise Conflict("trial horizon not closed")
            old=db.execute("SELECT id,body FROM allocation_trial_score WHERE trial=?",(trial,)).fetchone()
            if old:
                result=self.verify_score(db,trial,old["id"])
                return {"id":old["id"],**result}
            result=self.compute(db,trial,b,principal)
            key=digest(result);db.execute("INSERT INTO allocation_trial_score VALUES (?,?,?)",(key,trial,canonical(result)))
            self.k.event(db,principal,"allocation.trial_scored",{"id":key,"trial":trial})
            return {"id":key,**result}

    def compute(self,db,trial,b,principal,cutoff=None):
        plans,ids,suites=self.replay(db,trial,b);t=Treasury(self.k)
        state={s:{"status":"not_started" if o["selected"] else "unselected","calls":None,"assets":set(),"invocations":0} for s,o in suites.items()}
        campaigns={};asset_suite={};frozen=False;head="0"*64;last=b["created"];closed=cutoff=="0"*64
        for event,p in verified_events(db):
            if closed:continue
            head=event["hash"];kind=event["kind"]
            if head==cutoff:closed=True
            if kind=="allocation.trial_frozen" and p.get("id")==trial:
                if frozen or event["prev"]!=b["journal_head"] or p["plans"]!=ids or event["actor"]!=b["proposer"]:raise Conflict("trial registration")
                frozen=True;last=event["ts"];continue
            if not frozen:continue
            if event["ts"]<last:raise Conflict("trial journal clock regressed")
            last=event["ts"]
            if event["ts"]>b["deadline"]:continue
            suite=p.get("suite")
            if kind=="gepa.reserved" and suite in suites:
                o=suites[suite];r=state[suite]
                if not o["selected"] or p.get("allocation")!=o["plan"] or r["status"]!="not_started":raise Conflict("trial execution outside allocation")
                r.update(status="pending",reservation=p["reservation"])
            elif kind=="gepa.executed" and suite in suites:
                o=suites[suite];r=state[suite]
                row=db.execute("SELECT body FROM gepa_campaign WHERE id=?",(p["id"],)).fetchone()
                if not row:raise Missing("trial campaign absent")
                c=json.loads(row[0])
                if digest(c)!=p["id"] or c["suite"]!=suite or c.get("allocation")!=o["plan"] or c.get("methodology_selection")!=o["binding"] or c["budget"]!=o["budget"] or r["status"]!="pending":raise Conflict("trial campaign binding")
                calls=c["metric_calls"]
                if type(calls) is not int or not 0<=calls<=o["budget"]:raise Conflict("trial meter")
                r.update(status="completed",calls=calls,eligible=c["report"]["superiority_signal"],critical_failures=len(c["report"]["critical_failures"]))
                campaigns[p["id"]]=suite
            elif kind in ("gepa.failed","research.retired") and suite in suites:
                r=state[suite]
                if r["status"]!="pending":raise Conflict("unexpected trial retirement")
                if kind=="gepa.failed":
                    if p.get("reservation")!=r["reservation"]:raise Conflict("trial failure reservation")
                else:
                    row=db.execute("SELECT body,hash FROM research_retirement WHERE suite=?",(suite,)).fetchone()
                    if not row:raise Missing("trial retirement absent")
                    retired=json.loads(row["body"])
                    if digest(retired)!=p["receipt"] or row["hash"]!=p["receipt"] or retired["reservation"]!=r["reservation"]:raise Conflict("trial retirement binding")
                r["status"]="failed_retired"
            elif kind=="treasury.released":
                a=t.load(db,"treasury_release",p["id"]);re=t.load(db,"treasury_reproduction",a["reproduction"]);n=t.load(db,"treasury_nomination",re["nomination"])
                suite=campaigns.get(n["campaign"])
                if suite is not None:
                    if not re["report"]["superiority_signal"] or not state[suite]["eligible"]:raise Conflict("trial release qualification")
                    state[suite]["assets"].add(p["id"]);asset_suite[p["id"]]=suite
            elif kind=="cache.executed" and p.get("asset") in asset_suite:
                if any(type(p[x]) is not int or p[x]<0 for x in ("hits","misses")):raise Conflict("trial utilization meter")
                state[asset_suite[p["asset"]]]["invocations"]+=p["hits"]+p["misses"]
        if not frozen:raise Conflict("trial registration missing")
        if cutoff is not None and head!=cutoff:raise Conflict("trial score journal anchor missing")
        results={}
        for arm,plan in plans.items():
            rows=[];calls=pending=failed=delivered=usage=0
            for o in plan["options"]:
                s=o["suite"];r=state[s];status=r["status"]
                calls+=r["calls"] or 0;pending+=o["budget"] if status=="pending" else 0;failed+=o["budget"] if status=="failed_retired" else 0
                delivered+=int(bool(r["assets"]));usage+=r["invocations"]
                rows.append({"suite":s,"selected":s in plan["selected"],"status":status,"calls":r["calls"],
                             "released_assets":sorted(r["assets"]),"invocations":r["invocations"],
                             "critical_failures":r.get("critical_failures")})
            if calls+pending+failed>plan["reserved_upper_bound"]:raise Conflict("trial accounting exceeded plan")
            results[arm]={"plan":ids[arm],"opportunities":len(rows),"selected":len(plan["selected"]),
                          "started":sum(r["status"] in ("pending","completed","failed_retired") for r in rows),
                          "delivered_campaigns":delivered,"completed_calls":calls,"pending_cap":pending,
                          "failed_cap":failed,"conservative_cost_upper_bound":calls+pending+failed,
                          "observed_invocations":usage,"rows":rows}
        result={"trial":trial,"evaluator":principal,"arms":results,
                "delivery_difference":results["predictive"]["delivered_campaigns"]-results["reference"]["delivered_campaigns"],
                "journal_head":head,"scope":"matched opportunity policy experiment; equal ceilings not equal realized calls; descriptive outcomes; no automatic advancement","authority":"none"}
        return result

    def verify_score(self,db,trial,score_id):
        row=db.execute("SELECT trial,body FROM allocation_trial_score WHERE id=?",(score_id,)).fetchone()
        if not row:raise Missing("trial score absent")
        result=json.loads(row["body"]);b=self.load(db,trial)
        if row["trial"]!=trial or result["trial"]!=trial or digest(result)!=score_id or result["evaluator"]==b["proposer"]:raise Conflict("trial score binding")
        hits=0
        for event,p in verified_events(db):
            if event["kind"]=="allocation.trial_scored" and p.get("trial")==trial:
                if p.get("id")!=score_id or event["actor"]!=result["evaluator"] or event["prev"]!=result["journal_head"] or event["ts"]<b["deadline"]:raise Conflict("trial score event binding")
                hits+=1
        if hits!=1:raise Conflict("unique score event required")
        if self.compute(db,trial,b,result["evaluator"],cutoff=result["journal_head"])!=result:raise Conflict("trial score historical replay mismatch")
        return result
    def audit(self,token,trial):
        g=Governance(self.k);principal,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator required")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db);self.install(db);b=self.load(db,trial)
            row=db.execute("SELECT id FROM allocation_trial_score WHERE trial=?",(trial,)).fetchone()
            if not row:raise Missing("trial score absent")
            result=self.verify_score(db,trial,row[0])
            if principal in (b["proposer"],result["evaluator"]):raise Forbidden("separate audit principal required")
            body={"trial":trial,"score":row[0],"auditor":principal,"journal_head":result["journal_head"],"reproduced":True,"authority":"none"}
            key=digest(body)
            if db.execute("INSERT OR IGNORE INTO allocation_trial_audit VALUES (?,?)",(key,canonical(body))).rowcount:
                self.k.event(db,principal,"allocation.trial_audited",{"id":key,"trial":trial})
            return {"id":key,**body}
    def report(self,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);now=self.k.clock()
            inventory=db.execute("SELECT id FROM allocation_trial ORDER BY id LIMIT 129").fetchall()
            if len(inventory)>128:raise Conflict("trial reporting inventory bound")
            groups={}
            for row in inventory:
                trial=row[0];b=self.load(db,trial);key=(b["predictor"]["release"],b["horizon"])
                group=groups.setdefault(key,{"predictor_release":key[0],"horizon":key[1],"registered":0,"matured_unscored":0,"immature":0,"scored":0,"audited":0,
                      "winning_trials":0,"losing_trials":0,"tied_trials":0,
                      "arms":{a:{x:0 for x in ("opportunities","selected","started","delivered_campaigns","completed_calls","pending_cap","failed_cap","conservative_cost_upper_bound","observed_invocations")} for a in ARMS}})
                group["registered"]+=1
                score=db.execute("SELECT id FROM allocation_trial_score WHERE trial=?",(trial,)).fetchone()
                if not score:
                    group["matured_unscored" if now>=b["deadline"] else "immature"]+=1
                    continue
                result=self.verify_score(db,trial,score[0]);group["scored"]+=1
                valid=set()
                for event,p in verified_events(db):
                    if event["kind"]!="allocation.trial_audited" or p.get("trial")!=trial:continue
                    row=db.execute("SELECT body FROM allocation_trial_audit WHERE id=?",(p["id"],)).fetchone()
                    if not row:raise Missing("trial audit absent")
                    a=json.loads(row[0])
                    if digest(a)!=p["id"] or a["trial"]!=trial or a["score"]!=score[0] or a["journal_head"]!=result["journal_head"] or a["auditor"]!=event["actor"] or a["auditor"] in (b["proposer"],result["evaluator"]) or not a["reproduced"]:raise Conflict("trial audit binding")
                    valid.add(p["id"])
                group["audited"]+=int(bool(valid))
                delta=result["delivery_difference"]
                group["winning_trials"]+=int(delta>0);group["losing_trials"]+=int(delta<0);group["tied_trials"]+=int(delta==0)
                for arm in ARMS:
                    for field in group["arms"][arm]:group["arms"][arm][field]+=result["arms"][arm][field]
            for group in groups.values():
                for arm in ARMS:
                    a=group["arms"][arm]
                    a["deliveries_per_1000_conservative_calls"]=1000*a["delivered_campaigns"]/a["conservative_cost_upper_bound"] if a["conservative_cost_upper_bound"] else None
                group["complete"]=group["registered"]==group["scored"]==group["audited"]
            body={"groups":[groups[k] for k in sorted(groups)],"scope":"descriptive grouped matched-policy trials; incomplete trials retained; no causal or statistical superiority, no automatic advancement","authority":"none"}
            return {"id":digest(body),**body}
