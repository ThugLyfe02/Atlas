"""Prospective, complete-window predictive qualification and advisory succession.

The gate is a conservative operational acceptance contract, not a statistical
claim of independent trials. It never grants execution or allocation authority.
"""
import hashlib
import json
from pathlib import Path
from .core import canonical,digest,identifier,Conflict,Forbidden,Missing
from .governance import Governance
from .research_predictor import ResearchPredictor,VERSION
from .cortex import Cortex
from .lab import verified_events

MIN_FORECASTS=20
MIN_SUITES=40
MAX_FORECASTS=128
DRIFT_WINDOW=10
GRACE=86400

def runtime():
    root=Path(__file__).resolve().parent
    return {n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in ("research_predictor.py","research_calibration.py","predictor_qualification.py")}

def metrics(blocks):
    # Equal weighting across all suite-level predictions, with separate block counts.
    n=base=candidate=wins=losses=started=positive=0
    for block in blocks:
        a=z=0
        for r in block:
            if type(r["outcome"]) is not bool or type(r["started"]) is not bool:raise ValueError("invalid outcome")
            for key in ("baseline_bps","candidate_bps"):
                if type(r[key]) is not int or not 0<=r[key]<=10000:raise ValueError("invalid probability")
            y=10000*int(r["outcome"])
            a+=(r["baseline_bps"]-y)**2;z+=(r["candidate_bps"]-y)**2
            n+=1;started+=int(r["started"]);positive+=int(r["outcome"])
        base+=a;candidate+=z;wins+=int(z<a);losses+=int(z>a)
    # No p-values: research outcomes can share dependencies and are correlated.
    eligible=(len(blocks)>=MIN_FORECASTS and n>=MIN_SUITES and started*5>=4*n
              and 0<positive<n and wins>losses and base>0 and candidate*100<=base*95)
    return {"forecasts":len(blocks),"suites":n,"started":started,"positive":positive,
            "winning_forecasts":wins,"losing_forecasts":losses,"tied_forecasts":len(blocks)-wins-losses,
            "baseline_brier":base/(n*100000000) if n else None,"candidate_brier":candidate/(n*100000000) if n else None,
            "baseline_loss_units":base,"candidate_loss_units":candidate,"eligible":eligible,
            "scope":"operational acceptance threshold, not independent statistical significance"}

class PredictorQualification:
    def __init__(self,k):self.k=k
    def install(self,db):
        ResearchPredictor(self.k).install(db)
        for sql in (
            "CREATE TABLE IF NOT EXISTS predictor_window(id TEXT PRIMARY KEY,body TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS predictor_qualification(id TEXT PRIMARY KEY,window TEXT UNIQUE NOT NULL,body TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS predictor_release(id TEXT PRIMARY KEY,qualification TEXT UNIQUE NOT NULL,body TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS predictor_selection(id TEXT PRIMARY KEY,body TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS predictor_active(slot TEXT PRIMARY KEY,generation INTEGER NOT NULL,receipt TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS predictor_revoked(id TEXT PRIMARY KEY REFERENCES predictor_release(id))"):
            db.execute(sql)
    def load(self,db,table,key):
        if table not in ("predictor_window","predictor_qualification","predictor_release","predictor_selection"):raise ValueError("invalid table")
        row=db.execute("SELECT body FROM "+table+" WHERE id=?",(key,)).fetchone()
        if not row:raise Missing("predictor record absent")
        b=json.loads(row[0])
        if digest(b)!=key:raise Conflict("predictor record integrity")
        return b
    def freeze(self,token,horizon,window_seconds,max_age):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="proposer":raise Forbidden("proposer required")
        if type(horizon) is not int or not 60<=horizon<=30*86400 or type(window_seconds) is not int or not 60<=window_seconds<=90*86400 or type(max_age) is not int or not 60<=max_age<=90*86400:raise ValueError("window bounds")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            head="0"*64
            for row,_ in verified_events(db):head=row["hash"]
            now=self.k.clock()
            for row in db.execute("SELECT id,body FROM predictor_window"):
                prior=json.loads(row["body"])
                if digest(prior)!=row["id"]:raise Conflict("window integrity")
                if prior["horizon"]==horizon and prior["end"]>now:raise Conflict("overlapping predictor window")
            body={"proposer":p,"horizon":horizon,"start":now,"end":now+window_seconds,"max_age":max_age,"journal_head":head,"runtime":runtime(),"version":VERSION,"min_forecasts":MIN_FORECASTS,"min_suites":MIN_SUITES,"minimum_started_bps":8000,"relative_loss_reduction_bps":500,"authority":"none"}
            key=digest(body);db.execute("INSERT INTO predictor_window VALUES (?,?)",(key,canonical(body)))
            self.k.event(db,p,"predictor.window_frozen",{"id":key})
            return {"id":key,**body}
    def events(self,db,window,b):
        frozen=False;predictions=[];scores={};audits={}
        predictor=ResearchPredictor(self.k)
        for row,p in verified_events(db):
            kind=row["kind"]
            if kind=="predictor.window_frozen" and p.get("id")==window:
                if frozen or row["prev"]!=b["journal_head"] or row["actor"]!=b["proposer"]:raise Conflict("window registration integrity")
                frozen=True;continue
            if not frozen:continue
            if kind=="research.prediction_frozen":
                if not b["start"]<=row["ts"]<b["end"]:continue
                pred=predictor.load(db,p["id"])
                if pred["horizon"]!=b["horizon"] or pred["model"]["version"]!=b["version"]:continue
                if pred["forecast"]!=p["forecast"]:raise Conflict("prediction event binding")
                predictions.append(p["id"])
                if len(predictions)>MAX_FORECASTS:raise Conflict("window inventory bound")
            elif kind=="research.prediction_scored":
                if p["prediction"] in scores:raise Conflict("duplicate prediction score event")
                scores[p["prediction"]]=p["id"]
            elif kind=="research.prediction_audited":
                audits.setdefault(p["prediction"],[]).append((p["id"],row["actor"]))
        if not frozen or len(predictions)!=len(set(predictions)):raise Conflict("window journal integrity")
        return predictions,scores,audits
    def score_rows(self,db,prediction,score_id):
        p=ResearchPredictor(self.k);record=p.verify(db,prediction)
        row=db.execute("SELECT prediction,body FROM research_prediction_score WHERE id=?",(score_id,)).fetchone()
        if not row:raise Missing("prediction score absent")
        s=json.loads(row["body"])
        if digest(s)!=score_id or row["prediction"]!=prediction or s["prediction"]!=prediction:raise Conflict("prediction score binding")
        forecast,outcome,features=p.load_score(db,record["forecast"],s["forecast_score"])
        scored=False;prediction_scored=False
        for event,payload in verified_events(db):
            if event["kind"]=="research.forecast_scored" and payload.get("forecast")==record["forecast"]:
                if scored or payload.get("id")!=s["forecast_score"] or event["prev"]!=outcome["journal_head"] or event["ts"]<forecast["deadline"] or payload.get("deadline")!=forecast["deadline"]:raise Conflict("forecast outcome journal binding")
                scored=True
            if event["kind"]=="research.prediction_scored" and payload.get("prediction")==prediction:
                if not scored or prediction_scored or payload.get("id")!=score_id:raise Conflict("prediction outcome journal binding")
                prediction_scored=True
        if not prediction_scored:raise Conflict("score journal evidence missing")
        expected=[]
        for r in outcome["rows"]:
            suite=r["suite"];e=record["estimates"][suite]
            expected.append({"suite":suite,"baseline_bps":e["baseline_bps"],"candidate_bps":e["candidate_bps"],"outcome":r["released_by_deadline"]})
        if s["rows"]!=expected:raise Conflict("score outcome mismatch")
        # Legacy scores have no allocation-specific reservation evidence. A
        # completed allocation-bound campaign is sufficient for coverage.
        started={r["suite"]:r.get("allocation_started",r["allocation_completed"]) for r in outcome["rows"]}
        rows=[{**r,"started":started[r["suite"]]} for r in expected]
        m=metrics([rows])
        delta=(m["candidate_loss_units"]-m["baseline_loss_units"])/(len(rows)*100000000)
        if s["baseline_brier"]!=m["baseline_brier"] or s["candidate_brier"]!=m["candidate_brier"] or s["paired_loss_delta"]!=delta:raise Conflict("score loss mismatch")
        return record,rows
    def evaluate(self,db,window,b,reviewer):
        if b["runtime"]!=runtime() or b["version"]!=VERSION:raise Conflict("predictor runtime changed")
        if self.k.clock()<b["end"]+b["horizon"]:raise Conflict("prospective window not matured")
        predictions,scores,audits=self.events(db,window,b)
        blocks=[];receipts=[];principals=set();seen=set()
        for pred in predictions:
            if pred not in scores:raise Conflict("every matching forecast must be scored")
            record,rows=self.score_rows(db,pred,scores[pred])
            identities=[]
            for aid,actor in audits.get(pred,[]):
                row=db.execute("SELECT body FROM research_prediction_audit WHERE id=?",(aid,)).fetchone()
                if not row:raise Missing("prediction audit absent")
                a=json.loads(row[0])
                if digest(a)!=aid or a["prediction"]!=pred or a["auditor"]!=actor or not a["reproduced"] or a["training_hash"]!=record["training_hash"] or a["training_journal_head"]!=record["training_journal_head"] or a["training_scores"]!=record["training_scores"]:raise Conflict("audit binding")
                if actor not in (b["proposer"],reviewer):identities.append(aid);principals.add(actor)
            if not identities:raise Conflict("every prediction requires a separate replay audit")
            for row in rows:
                if row["suite"] in seen:raise Conflict("duplicate evaluated suite")
                seen.add(row["suite"])
            blocks.append(rows);receipts.append({"prediction":pred,"score":scores[pred],"audits":sorted(set(identities))})
        result=metrics(blocks)
        result["eligible"]=bool(result["eligible"] and len(principals)>=2)
        return receipts,result,sorted(principals)
    def qualify(self,token,window):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db);b=self.load(db,"predictor_window",window)
            if p==b["proposer"]:raise Forbidden("separate reviewer required")
            receipts,result,principals=self.evaluate(db,window,b,p)
            body={"window":window,"reviewer":p,"auditors":principals,"receipts":receipts,"metrics":result,"authority":"none"}
            key=digest(body)
            old=db.execute("SELECT id FROM predictor_qualification WHERE window=?",(window,)).fetchone()
            if old and old[0]!=key:raise Conflict("qualification immutable")
            if not old:
                db.execute("INSERT INTO predictor_qualification VALUES (?,?,?)",(key,window,canonical(body)))
                self.k.event(db,p,"predictor.qualified",{"id":key,"eligible":result["eligible"]})
            return {"id":key,**body}
    def release(self,token,qualification,evidence):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="release":raise Forbidden("release required")
        if not isinstance(evidence,list) or not 1<=len(evidence)<=32 or any(not isinstance(e,str) for e in evidence):raise ValueError("evidence required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db)
            q=self.load(db,"predictor_qualification",qualification);w=self.load(db,"predictor_window",q["window"])
            if p in [w["proposer"],q["reviewer"],*q["auditors"]]:raise Forbidden("separate release authority")
            if not q["metrics"]["eligible"] or w["runtime"]!=runtime() or self.k.clock()>=w["end"]+w["horizon"]+w["max_age"]:raise Conflict("qualification not current")
            c=Cortex(self.k);c.install(db)
            if not all(c.check(db,e,self.k.clock())["usable"] for e in evidence):raise Conflict("release evidence unavailable")
            body={"qualification":qualification,"window":q["window"],"release":p,"evidence":sorted(set(evidence)),"expires":w["end"]+w["horizon"]+w["max_age"],"authority":"advisory-only"}
            key=digest(body)
            old=db.execute("SELECT id FROM predictor_release WHERE qualification=?",(qualification,)).fetchone()
            if old and old[0]!=key:raise Conflict("release immutable")
            if not old:
                db.execute("INSERT INTO predictor_release VALUES (?,?,?)",(key,qualification,canonical(body)))
                self.k.event(db,p,"predictor.released",{"id":key})
            return {"id":key,**body}
    def drift(self,db,w):
        p=ResearchPredictor(self.k);now=self.k.clock();predictions=[];scores={}
        for row,event in verified_events(db):
            if row["kind"]=="research.prediction_frozen" and row["ts"]>=w["end"]:
                b=p.load(db,event["id"])
                if b["horizon"]==w["horizon"] and b["model"]["version"]==w["version"]:
                    f=db.execute("SELECT body FROM research_forecast WHERE id=?",(b["forecast"],)).fetchone()
                    if not f:raise Missing("drift forecast absent")
                    forecast=json.loads(f[0])
                    if digest(forecast)!=b["forecast"]:raise Conflict("drift forecast integrity")
                    if forecast["deadline"]<=now:predictions.append((event["id"],forecast["deadline"]))
            elif row["kind"]=="research.prediction_scored":scores[event["prediction"]]=event["id"]
        if len(predictions)>10000:raise Conflict("surveillance inventory bound")
        recent=predictions[-DRIFT_WINDOW:];blocks=[]
        overdue=sum(pred not in scores and now>=deadline+GRACE for pred,deadline in predictions)
        for pred,deadline in recent:
            if pred not in scores:continue
            _,rows=self.score_rows(db,pred,scores[pred]);blocks.append(rows)
        m=metrics(blocks)
        adverse=len(blocks)==DRIFT_WINDOW and (m["candidate_loss_units"]>m["baseline_loss_units"] or m["started"]*5<4*m["suites"])
        return {"recent_matured":len(recent),"scored":len(blocks),"all_matured_since_window":len(predictions),"overdue_unscored":overdue,"adverse":adverse,"metrics":m,"blocked":bool(adverse or overdue),"scope":"recent observed loss and coverage, not proof of distribution shift"}
    def validate(self,db,release):
        self.install(db);b=self.load(db,"predictor_release",release)
        if db.execute("SELECT 1 FROM predictor_revoked WHERE id=?",(release,)).fetchone():raise Conflict("predictor revoked")
        q=self.load(db,"predictor_qualification",b["qualification"]);w=self.load(db,"predictor_window",q["window"])
        if b["window"]!=q["window"] or not q["metrics"]["eligible"] or w["runtime"]!=runtime() or self.k.clock()>=b["expires"]:raise Conflict("predictor qualification stale")
        c=Cortex(self.k);c.install(db)
        if not all(c.check(db,e,self.k.clock())["usable"] for e in b["evidence"]):raise Conflict("predictor evidence unavailable")
        d=self.drift(db,w)
        if d["blocked"]:raise Conflict("predictor surveillance blocked")
        return b,w,d
    def select(self,token,slot,release,expected_generation):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="release":raise Forbidden("release required")
        identifier(slot)
        if type(expected_generation) is not int or expected_generation<0:raise ValueError("generation")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);b,w,_=self.validate(db,release)
            q=self.load(db,"predictor_qualification",b["qualification"])
            if p in [w["proposer"],q["reviewer"],*q["auditors"]]:raise Forbidden("separate selection authority")
            old=db.execute("SELECT generation,receipt FROM predictor_active WHERE slot=?",(slot,)).fetchone()
            gen=old["generation"] if old else 0
            if gen!=expected_generation:raise Conflict("stale predictor selection generation")
            body={"slot":slot,"generation":gen+1,"release":release,"selector":p,"previous":old["receipt"] if old else None,"authority":"advisory-only"}
            key=digest(body);db.execute("INSERT INTO predictor_selection VALUES (?,?)",(key,canonical(body)))
            db.execute("INSERT INTO predictor_active VALUES (?,?,?) ON CONFLICT(slot) DO UPDATE SET generation=excluded.generation,receipt=excluded.receipt",(slot,gen+1,key))
            self.k.event(db,p,"predictor.selected",{"id":key,"slot":slot})
            return {"id":key,**body}
    def admission(self,db,slot,horizon):
        self.install(db);identifier(slot)
        row=db.execute("SELECT generation,receipt FROM predictor_active WHERE slot=?",(slot,)).fetchone()
        if not row:raise Missing("predictor selection absent")
        b=self.load(db,"predictor_selection",row["receipt"])
        if b["slot"]!=slot or b["generation"]!=row["generation"]:raise Conflict("predictor selection integrity")
        _,w,d=self.validate(db,b["release"])
        if horizon!=w["horizon"]:raise Conflict("forecast horizon outside qualification")
        return {"selection":row["receipt"],"slot":slot,"generation":b["generation"],"release":b["release"],"authority":"advisory-only"}
    def status(self,slot,actor):
        if actor!="operator":raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db);identifier(slot)
            row=db.execute("SELECT receipt FROM predictor_active WHERE slot=?",(slot,)).fetchone()
            if not row:raise Missing("predictor selection absent")
            b=self.load(db,"predictor_selection",row[0]);r=self.load(db,"predictor_release",b["release"]);w=self.load(db,"predictor_window",r["window"])
            d=self.drift(db,w)
            try:self.admission(db,slot,w["horizon"]);usable=True
            except (Conflict,Missing,Forbidden):usable=False
            return {"selection":row[0],"currently_qualified":usable,"expires":r["expires"],"surveillance":d,"allocation_authorized":False}
    def revoke(self,token,release):
        g=Governance(self.k);p,role=g.authenticate(token)
        if role!="security":raise Forbidden("security required")
        with self.k.tx() as db:
            g._guard(token,p,role)(db);self.install(db);self.load(db,"predictor_release",release)
            if db.execute("INSERT OR IGNORE INTO predictor_revoked VALUES (?)",(release,)).rowcount:self.k.event(db,p,"predictor.revoked",{"id":release})
            return {"revoked":True}
