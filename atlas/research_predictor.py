"""Prospective research delivery forecasts, trained only on previously scored records.

A pooled Laplace baseline and a fixed hierarchical shrinkage candidate predict
the same delivery target, on the same horizon. No automatic promotion, model
selection, financial return, or generalization guarantee. Local clock and
journal remain trusted; legacy unjournaled scores are not training evidence.
"""
import json
from .core import canonical,digest,Conflict,Forbidden,Missing
from .research_calibration import ResearchCalibration,brier
from .methodology_allocation import MethodologyAllocation
from .lab import verified_events

VERSION="hierarchical-release-lane-v1"
STRENGTH=8

def fit(rows):
    counts={}
    seen=set();total=success=0
    for r in rows:
        if r["suite"] in seen or type(r["outcome"]) is not bool or r["lane"] not in ("exploration","exploitation"):raise ValueError("invalid training rows")
        seen.add(r["suite"]);total+=1;success+=int(r["outcome"])
        key=r["release"]+":"+r["lane"]
        c=counts.setdefault(key,[0,0]);c[0]+=1;c[1]+=int(r["outcome"])
    return {"version":VERSION,"strength":STRENGTH,"total":total,"success":success,"groups":counts}

def predict(model,release,lane):
    # Integer probabilities; fixed prior and shrinkage, no tuned parameters.
    n,y=model["total"],model["success"]
    g,s=model["groups"].get(release+":"+lane,[0,0])
    baseline=(10000*(y+1)+(n+2)//2)//(n+2)
    den=(g+STRENGTH)*(n+2)
    candidate=(10000*(s*(n+2)+STRENGTH*(y+1))+den//2)//den
    return {"baseline_bps":baseline,"candidate_bps":candidate,"group_observations":g}

class ResearchPredictor:
    def __init__(self,k):self.k=k
    def install(self,db):
        ResearchCalibration(self.k).install(db)
        db.execute("CREATE TABLE IF NOT EXISTS research_prediction(id TEXT PRIMARY KEY,forecast TEXT UNIQUE NOT NULL REFERENCES research_forecast(id),body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS research_prediction_score(id TEXT PRIMARY KEY,prediction TEXT UNIQUE NOT NULL REFERENCES research_prediction(id),body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS research_prediction_audit(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
    def plan_features(self,db,plan):
        p=MethodologyAllocation(self.k).load(db,plan)
        exploration=set(p.get("exploration",{}).get("selected",[]))
        out={}
        for o in p["options"]:
            if o["suite"] not in p["selected"]:continue
            out[o["suite"]]={"release":o["binding"]["release"],"lane":"exploration" if o["suite"] in exploration else "exploitation"}
        if set(out)!=set(p["selected"]):raise Conflict("allocation feature binding")
        return out
    def load_score(self,db,forecast,score_id):
        r=db.execute("SELECT f.body AS forecast,s.body AS score,s.id AS id FROM research_forecast f JOIN research_forecast_score s ON s.forecast=f.id WHERE f.id=?",(forecast,)).fetchone()
        if not r:raise Missing("forecast score absent")
        f=json.loads(r["forecast"]);s=json.loads(r["score"])
        if digest(f)!=forecast or digest(s)!=score_id or r["id"]!=score_id or s["forecast"]!=forecast or s["plan"]!=f["plan"]:raise Conflict("forecast score integrity")
        features=self.plan_features(db,f["plan"])
        if set(features)!=set(f["predictions"]) or len(s["rows"])!=len(features) or {r["suite"] for r in s["rows"]}!=set(features):raise Conflict("forecast score coverage")
        for row in s["rows"]:
            if type(row["released_by_deadline"]) is not bool or row["forecast_bps"]!=f["predictions"][row["suite"]]:raise Conflict("forecast outcome schema")
        if brier(s["rows"])!=s["brier_score"]:raise Conflict("forecast score arithmetic")
        return f,s,features
    def training(self,db,horizon,now,cutoff=None):
        rows=[];sources=[];seen=set();head="0"*64;closed=cutoff=="0"*64
        for event,p in verified_events(db):
            if closed:continue
            head=event["hash"]
            if head==cutoff:closed=True
            if event["kind"]!="research.forecast_scored":continue
            if p["forecast"] in seen:raise Conflict("duplicate score event")
            seen.add(p["forecast"])
            f,s,features=self.load_score(db,p["forecast"],p["id"])
            if p["deadline"]!=f["deadline"] or event["ts"]<f["deadline"] or event["prev"]!=s["journal_head"]:raise Conflict("score chronology")
            if event["ts"]>now or f["deadline"]>now or f["deadline"]-f["created"]!=horizon:continue
            sources.append(p["id"])
            for r in s["rows"]:rows.append({"suite":r["suite"],**features[r["suite"]],"outcome":r["released_by_deadline"]})
            if len(rows)>10000:raise Conflict("prediction training inventory bound")
        if cutoff is not None and head!=cutoff:raise Conflict("training journal anchor missing")
        return rows,sources,head
    def freeze(self,plan,horizon,actor,predictor_slot=None):
        if actor!="operator":raise Forbidden("operator only")
        if type(horizon) is not int or not 60<=horizon<=30*86400:raise ValueError("forecast horizon")
        with self.k.tx() as db:
            self.install(db);now=self.k.clock();selection=None
            if predictor_slot is not None:
                from .predictor_qualification import PredictorQualification
                selection=PredictorQualification(self.k).admission(db,predictor_slot,horizon)
            rows,sources,head=self.training(db,horizon,now)
            model=fit(rows);features=self.plan_features(db,plan)
            if not features:raise Conflict("empty allocation")
            estimates={s:predict(model,**v) for s,v in sorted(features.items())}
            f=ResearchCalibration(self.k).freeze_in_tx(db,plan,{s:r["candidate_bps"] for s,r in estimates.items()},horizon,actor)
            if f["journal_head"]!=head or f["created"]<now:raise Conflict("prediction snapshot changed")
            body={"forecast":f["id"],"plan":plan,"model":model,"training_scores":sources,"training_hash":digest(rows),"training_journal_head":head,"training_as_of":now,"horizon":horizon,"estimates":estimates,"authority":"none","scope":"prospective local delivery forecast; no automatic allocation or promotion"}
            if selection is not None:body["predictor_selection"]=selection
            key=digest(body);db.execute("INSERT INTO research_prediction VALUES (?,?,?)",(key,f["id"],canonical(body)))
            self.k.event(db,actor,"research.prediction_frozen",{"id":key,"forecast":f["id"]})
            return {"id":key,**body}
    def load(self,db,prediction):
        row=db.execute("SELECT forecast,body FROM research_prediction WHERE id=?",(prediction,)).fetchone()
        if not row:raise Missing("prediction absent")
        b=json.loads(row["body"])
        if digest(b)!=prediction or b["forecast"]!=row["forecast"]:raise Conflict("prediction integrity")
        return b
    def verify(self,db,prediction):
        p=self.load(db,prediction)
        row=db.execute("SELECT body,plan FROM research_forecast WHERE id=?",(p["forecast"],)).fetchone()
        if not row:raise Missing("prediction forecast absent")
        f=json.loads(row["body"])
        if digest(f)!=p["forecast"] or row["plan"]!=p["plan"] or f["plan"]!=p["plan"] or f["journal_head"]!=p["training_journal_head"]:raise Conflict("prediction forecast binding")
        as_of=p.get("training_as_of",f["created"])
        if as_of>f["created"] or f["deadline"]-f["created"]!=p["horizon"]:raise Conflict("prediction horizon binding")
        rows,sources,head=self.training(db,p["horizon"],as_of,p["training_journal_head"])
        model=fit(rows)
        if sources!=p["training_scores"] or digest(rows)!=p["training_hash"] or model!=p["model"]:raise Conflict("prediction training replay mismatch")
        features=self.plan_features(db,p["plan"])
        estimates={s:predict(model,**v) for s,v in sorted(features.items())}
        if estimates!=p["estimates"] or {s:r["candidate_bps"] for s,r in estimates.items()}!=f["predictions"]:raise Conflict("prediction replay mismatch")
        # The original forecast and predictor must be consecutive journal events.
        frozen=False;registered=False;frozen_hash=None
        for event,payload in verified_events(db):
            if event["kind"]=="research.forecast_frozen" and payload.get("id")==p["forecast"]:
                if frozen or event["prev"]!=head or payload.get("plan")!=p["plan"]:raise Conflict("forecast registration binding")
                frozen=True;frozen_hash=event["hash"]
            if event["kind"]=="research.prediction_frozen" and payload.get("id")==prediction:
                if registered or not frozen or event["prev"]!=frozen_hash or payload.get("forecast")!=p["forecast"]:raise Conflict("predictor registration binding")
                registered=True
        if not registered:raise Conflict("predictor registration absent")
        return p
    def audit(self,token,prediction):
        from .governance import Governance
        g=Governance(self.k);principal,role=g.authenticate(token)
        if role!="evaluator":raise Forbidden("evaluator required")
        with self.k.tx() as db:
            g._guard(token,principal,role)(db);self.install(db)
            p=self.verify(db,prediction)
            body={"prediction":prediction,"auditor":principal,"training_hash":p["training_hash"],"training_journal_head":p["training_journal_head"],"training_scores":p["training_scores"],"reproduced":True,"scope":"credential-separated deterministic historical replay; not external attestation or predictive superiority"}
            key=digest(body)
            if db.execute("INSERT OR IGNORE INTO research_prediction_audit VALUES (?,?)",(key,canonical(body))).rowcount:
                self.k.event(db,principal,"research.prediction_audited",{"id":key,"prediction":prediction})
            return {"id":key,**body}
    def score(self,prediction,actor):
        if actor!="operator":raise Forbidden("operator only")
        # Score closes the immutable underlying delivery forecast first.
        with self.k.tx() as db:
            self.install(db);p=self.verify(db,prediction)
        outcome=ResearchCalibration(self.k).score(p["forecast"],actor)
        with self.k.tx() as db:
            self.install(db);p=self.load(db,prediction)
            f,s,features=self.load_score(db,p["forecast"],outcome["id"])
            if p["plan"]!=f["plan"] or set(p["estimates"])!=set(features):raise Conflict("prediction plan binding")
            rows=[]
            for r in s["rows"]:
                suite=r["suite"];e=p["estimates"][suite]
                if e!=predict(p["model"],**features[suite]) or e["candidate_bps"]!=r["forecast_bps"]:raise Conflict("prediction arithmetic")
                rows.append({"suite":suite,"baseline_bps":e["baseline_bps"],"candidate_bps":e["candidate_bps"],"outcome":r["released_by_deadline"]})
            def loss(arm):
                return sum((r[arm]-10000*int(r["outcome"]))**2 for r in rows)
            base=loss("baseline_bps");candidate=loss("candidate_bps");den=len(rows)*100000000
            body={"prediction":prediction,"forecast_score":outcome["id"],"rows":rows,"baseline_brier":base/den,"candidate_brier":candidate/den,"paired_loss_delta":(candidate-base)/den,"scope":"descriptive prospective paired loss, no superiority test or promotion"}
            key=digest(body)
            old=db.execute("SELECT id FROM research_prediction_score WHERE prediction=?",(prediction,)).fetchone()
            if old and old[0]!=key:raise Conflict("prediction score immutable")
            if not old:
                db.execute("INSERT INTO research_prediction_score VALUES (?,?,?)",(key,prediction,canonical(body)))
                self.k.event(db,actor,"research.prediction_scored",{"id":key,"prediction":prediction})
            return {"id":key,**body}
    def report(self,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);base=trial=n=0;groups=0;wins=ties=0
            rows=db.execute("SELECT id,prediction,body FROM research_prediction_score ORDER BY id LIMIT 10001").fetchall()
            if len(rows)>10000:raise Conflict("prediction score inventory bound")
            for row in rows:
                b=json.loads(row["body"])
                if digest(b)!=row["id"] or b["prediction"]!=row["prediction"]:raise Conflict("prediction score integrity")
                self.load(db,row["prediction"]);groups+=1
                a=sum((r["baseline_bps"]-10000*int(r["outcome"]))**2 for r in b["rows"])
                z=sum((r["candidate_bps"]-10000*int(r["outcome"]))**2 for r in b["rows"])
                base+=a;trial+=z;n+=len(b["rows"]);wins+=int(z<a);ties+=int(z==a)
            total=db.execute("SELECT count(*) FROM research_prediction").fetchone()[0]
            body={"registered":total,"scored_forecasts":groups,"unscored_forecasts":total-groups,"scored_suites":n,"candidate_brier":trial/(n*100000000) if n else None,"baseline_brier":base/(n*100000000) if n else None,"candidate_winning_forecasts":wins,"tied_forecasts":ties,"scope":"observed prospective comparisons; correlated forecasts, no statistical superiority or automatic promotion"}
            return {"id":digest(body),**body}
