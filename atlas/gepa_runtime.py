"""Real GEPA search over ATLAS's allowlisted local transformation programs.
Deterministic proposal callback; no LLM, network, arbitrary code, or deployment.
"""
import json
import secrets
from .core import canonical,digest,Conflict,Forbidden
from .factory import Factory
from .campaign import Campaign
from .experiments import transform
from .compounding import paired_gain

def optimize_local(cases,budget,model_proposer=None,baseline=None):
    baseline=["identity"] if baseline is None else baseline
    from gepa import optimize
    from gepa.core.adapter import EvaluationBatch
    train=[c for c in cases if c["split"]=="train"];val=[c for c in cases if c["split"]=="validation"]
    class Adapter:
        propose_new_texts=None
        def __init__(self):self.calls=0
        def evaluate(self,batch,candidate,capture_traces=False):
            if self.calls+len(batch)>budget:raise RuntimeError("metric budget exhausted")
            self.calls+=len(batch)
            program=json.loads(candidate["program"])
            outputs=[transform(c["input"],program) for c in batch]
            scores=[float(y==c["expected"]) for c,y in zip(batch,outputs)]
            return EvaluationBatch(outputs=outputs,scores=scores,trajectories=[{"input":c["input"],"expected":c["expected"],"output":y,"correct":s==1} for c,y,s in zip(batch,outputs,scores)] if capture_traces else None)
        def make_reflective_dataset(self,candidate,eval_batch,components_to_update):
            return {"program":eval_batch.trajectories or []}
    adapter=Adapter()
    def propose(candidate,reflective_dataset,components_to_update,**kwargs):
        return {"program":canonical(["strip","lower"])}
    result=optimize(seed_candidate={"program":canonical(baseline)},trainset=train,valset=val,adapter=adapter,custom_candidate_proposer=model_proposer or propose,max_metric_calls=budget-2*max(len(train),len(val)),reflection_minibatch_size=2,seed=0,display_progress_bar=False)
    return json.loads(result.best_candidate["program"]),adapter.calls

class GEPAResearch:
    def __init__(self,k):self.k=k
    def run(self,suite,budget,actor,model_backed=False):
        if actor!="operator":raise Forbidden("operator only")
        if type(model_backed) is not bool:raise ValueError("model_backed flag")
        proposer=None
        if model_backed:
            from .model_proposer import ModelProposer
            proposer=ModelProposer.configured()
        if type(budget) is not int or not 100<=budget<=10000:raise ValueError("metric budget")
        with self.k.tx() as db:
            f=Factory(self.k);f.install(db);Campaign(self.k).install(db)
            if db.execute("SELECT 1 FROM experiment_holdout WHERE suite=?",(suite,)).fetchone():raise Conflict("holdout consumed")
            cases=f.load(db,"factory_suite",suite)["cases"]
            if len(cases)>100 or any(not isinstance(c["input"],str) or not isinstance(c["expected"],str) or len(c["input"])>1000 or len(c["expected"])>3000 for c in cases):raise ValueError("bounded text cohort")
            hold=[c for c in cases if c["split"]=="holdout"]
            if budget<2*len(hold)+4*len(cases):raise ValueError("insufficient budget")
            reservation={"reservation":secrets.token_hex(32),"scope":"GEPA reserved holdout"}
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical(reservation)))
            self.k.event(db,actor,"gepa.reserved",{"suite":suite,"reservation":reservation["reservation"]})
        try:
            candidate,calls=optimize_local([c for c in cases if c["split"]!="holdout"],budget-2*len(hold),proposer)
            if proposer and not proposer.valid:raise Conflict("no valid model proposals")
            if type(calls) is not int or not 0<=calls<=budget-2*len(hold):raise Conflict("metric budget violated")
            rows=[dict(id=c["id"],baseline=transform(c["input"],["identity"])==c["expected"],candidate=transform(c["input"],candidate)==c["expected"],baseline_cost=1,candidate_cost=len(candidate),critical=c["critical"]) for c in hold]
            body={"suite":suite,"baseline":["identity"],"candidate":candidate,"metric_calls":calls+2*len(hold),"budget":budget,"report":paired_gain(rows),"scope":"real GEPA engine with deterministic proposal callback and local transforms","deployment_authorized":False}
            if proposer:
                body.update(scope="GEPA local DSL with loopback model proposals",model=proposer.model,proposal_calls=proposer.calls,valid_proposals=proposer.valid,requested_output_token_cap=proposer.limit*64)
            key=digest(body)
            with self.k.tx() as db:
                row=db.execute("SELECT report FROM experiment_holdout WHERE suite=?",(suite,)).fetchone()
                if not row or json.loads(row[0])!=reservation:raise Conflict("research reservation lost")
                db.execute("CREATE TABLE IF NOT EXISTS gepa_campaign(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
                db.execute("INSERT INTO gepa_campaign VALUES (?,?)",(key,canonical(body)))
                db.execute("UPDATE experiment_holdout SET report=? WHERE suite=?",(canonical({"id":key,"scope":body["scope"]}),suite))
                self.k.event(db,actor,"gepa.executed",{"id":key,"suite":suite})
            return {"id":key,**body}
        except BaseException:
            # Never recycle a reserved evaluation corpus after uncertain execution.
            with self.k.tx() as db:
                row=db.execute("SELECT report FROM experiment_holdout WHERE suite=?",(suite,)).fetchone()
                if row and json.loads(row[0])==reservation:
                    db.execute("UPDATE experiment_holdout SET report=? WHERE suite=?",(canonical({**reservation,"scope":"GEPA failed; holdout retired"}),suite))
                    self.k.event(db,actor,"gepa.failed",{"suite":suite,"reservation":reservation["reservation"]})
            raise
