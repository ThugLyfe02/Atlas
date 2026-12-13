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

def optimize_local(cases,budget,model_proposer=None,baseline=None,regressions=None,adaptive=False):
    baseline=["identity"] if baseline is None else baseline
    regressions=[] if regressions is None else regressions
    from gepa import optimize
    from gepa.core.adapter import EvaluationBatch
    train=[c for c in cases if c["split"]=="train"];val=[c for c in cases if c["split"]=="validation"]
    class Adapter:
        propose_new_texts=None
        def __init__(self):self.calls=0
        def evaluate(self,batch,candidate,capture_traces=False):
            cost=len(batch)+len(regressions)
            if self.calls+cost>budget:raise RuntimeError("metric budget exhausted")
            self.calls+=cost
            program=json.loads(candidate["program"])
            outputs=[transform(c["input"],program) for c in batch]
            preserved=all(transform(c["input"],program)==c["expected"] for c in regressions)
            scores=[float(preserved and y==c["expected"]) for c,y in zip(batch,outputs)]
            return EvaluationBatch(outputs=outputs,scores=scores,num_metric_calls=cost,trajectories=[{"input":c["input"],"expected":c["expected"],"output":y,"correct":s==1} for c,y,s in zip(batch,outputs,scores)] if capture_traces else None)
        def make_reflective_dataset(self,candidate,eval_batch,components_to_update):
            return {"program":eval_batch.trajectories or []}
    adapter=Adapter()
    def propose(candidate,reflective_dataset,components_to_update,**kwargs):
        return {"program":canonical(["strip","lower"])}
    if adaptive:
        from .adaptive_proposer import AdaptiveProposer
        if model_proposer is not None:raise ValueError("choose one proposer")
        adaptive_proposer=AdaptiveProposer()
        def propose(candidate,reflective_dataset,components_to_update,**kwargs):
            rows=reflective_dataset.get("program",[])
            # At most 36 one-edit programs for a length-three DSL.
            # Reserve room for downstream GEPA metric calls before proposing.
            if adapter.calls+36*len(rows)+2*(max(len(train),len(val))+len(regressions))>budget:return candidate.copy()
            before=adaptive_proposer.evaluations
            result=adaptive_proposer(candidate,reflective_dataset,components_to_update,**kwargs)
            adapter.calls+=adaptive_proposer.evaluations-before
            return result
    result=optimize(seed_candidate={"program":canonical(baseline)},trainset=train,valset=val,adapter=adapter,custom_candidate_proposer=model_proposer or propose,max_metric_calls=max(max(len(train),len(val))+len(regressions),budget//4-2*max(len(train),len(val))) if adaptive else budget-2*max(len(train),len(val)),reflection_minibatch_size=2,seed=0,display_progress_bar=False)
    return json.loads(result.best_candidate["program"]),adapter.calls

class GEPAResearch:
    def __init__(self,k):self.k=k
    def run(self,suite,budget,actor,model_backed=False,parent=None,adaptive=False,methodology_slot=None,allocation=None):
        if allocation is not None and methodology_slot is None:raise ValueError("allocation requires governed methodology")
        if methodology_slot is not None and (model_backed or adaptive or parent is not None):raise ValueError("qualified methodology requires unmodified root search")
        if type(adaptive) is not bool or (adaptive and model_backed):raise ValueError("choose one proposal mode")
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
            from .novelty import Novelty
            Novelty(self.k).check(db,suite,cases)
            selection=None
            if methodology_slot is not None:
                from .methodology_selection import MethodologySelection
                selection=MethodologySelection(self.k).admission(db,methodology_slot,cases,budget)
                adaptive=True
            if allocation is not None:
                from .methodology_allocation import MethodologyAllocation
                MethodologyAllocation(self.k).bind(db,allocation,suite,selection,budget)
            hold=[c for c in cases if c["split"]=="holdout"]
            if budget<2*len(hold)+4*len(cases):raise ValueError("insufficient budget")
            baseline=["identity"]; regression_cases={}; fingerprint=None
            if parent is not None:
                from .treasury import Treasury
                from .conservation import constraints
                from .antibody import Antibody
                t=Treasury(self.k);t.install(db)
                baseline=t._usable(db,parent)[0]["program"]
                regression_cases=constraints(db,self.k,[parent])
                if not 1<=len(regression_cases)<=100:raise Conflict("bounded inherited regression corpus required")
                fingerprint=digest(sorted(regression_cases))
                if not all(transform(c["input"],baseline)==c["expected"] for c in regression_cases.values()):raise Conflict("parent violates inherited regression")
                if {digest(c["input"]) for c in cases}&{digest(c["input"]) for c in regression_cases.values()}:raise Conflict("historical regression overlap")
                history=Antibody(self.k);history.install(db);history.exclude(db,parent,suite,[])
            reservation={"reservation":secrets.token_hex(32),"scope":"GEPA reserved holdout","parent":parent,"regression_corpus":fingerprint}
            if selection is not None:
                reservation["methodology_selection"]=selection
                reservation["budget"]=budget
            if allocation is not None:reservation["allocation"]=allocation
            from .research_admission import ResearchAdmission
            ResearchAdmission(self.k).reserve(db,reservation["reservation"],budget)
            db.execute("INSERT INTO experiment_holdout VALUES (?,?)",(suite,canonical(reservation)))
            payload={"suite":suite,"reservation":reservation["reservation"]}
            if allocation is not None:payload["allocation"]=allocation
            self.k.event(db,actor,"gepa.reserved",payload)
        try:
            visible=[c for c in cases if c["split"]!="holdout"]
            if adaptive and parent is None:
                candidate,calls=optimize_local(visible,budget-2*len(hold),adaptive=True)
            elif adaptive:
                candidate,calls=optimize_local(visible,budget-2*len(hold)-len(regression_cases),baseline=baseline,regressions=list(regression_cases.values()),adaptive=True)
                calls+=len(regression_cases)
                if not all(transform(c["input"],candidate)==c["expected"] for c in regression_cases.values()):raise Conflict("candidate violates inherited regression")
            elif parent is None:
                candidate,calls=optimize_local(visible,budget-2*len(hold),proposer)
            else:
                candidate,calls=optimize_local(visible,budget-2*len(hold)-len(regression_cases),proposer,baseline,list(regression_cases.values()))
                calls+=len(regression_cases)
                if not all(transform(c["input"],candidate)==c["expected"] for c in regression_cases.values()):raise Conflict("candidate violates inherited regression")
            if proposer and not proposer.valid:raise Conflict("no valid model proposals")
            if type(calls) is not int or not 0<=calls<=budget-2*len(hold):raise Conflict("metric budget violated")
            rows=[dict(id=c["id"],baseline=transform(c["input"],baseline)==c["expected"],candidate=transform(c["input"],candidate)==c["expected"],baseline_cost=len(baseline),candidate_cost=len(candidate),critical=c["critical"]) for c in hold]
            body={"suite":suite,"baseline":baseline,"candidate":candidate,"metric_calls":calls+2*len(hold),"budget":budget,"report":paired_gain(rows),"scope":"real GEPA engine with deterministic proposal callback and local transforms","deployment_authorized":False}
            if allocation is not None:body["allocation"]=allocation
            if selection is not None:body["methodology_selection"]=selection
            if adaptive:body.update(methodology="visible-trace-one-edit-v1",scope="GEPA bounded adaptive local search including proposal evaluation calls")
            if proposer:
                body.update(scope="GEPA local DSL with loopback model proposals",model=proposer.model,proposal_calls=proposer.calls,valid_proposals=proposer.valid,requested_output_token_cap=proposer.limit*64)
            if parent is not None:body.update(parent=parent,regression_corpus=fingerprint,regression_count=len(regression_cases))
            key=digest(body)
            with self.k.tx() as db:
                row=db.execute("SELECT report FROM experiment_holdout WHERE suite=?",(suite,)).fetchone()
                if not row or json.loads(row[0])!=reservation:raise Conflict("research reservation lost")
                if selection is not None:
                    from .methodology_selection import MethodologySelection
                    if MethodologySelection(self.k).admission(db,methodology_slot,cases,budget)!=selection:raise Conflict("methodology selection changed during search")
                if parent is not None:
                    from .treasury import Treasury
                    from .conservation import constraints
                    Treasury(self.k)._usable(db,parent)
                    if digest(sorted(constraints(db,self.k,[parent])))!=fingerprint:raise Conflict("regression corpus changed during search")
                db.execute("CREATE TABLE IF NOT EXISTS gepa_campaign(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
                db.execute("INSERT INTO gepa_campaign VALUES (?,?)",(key,canonical(body)))
                db.execute("UPDATE experiment_holdout SET report=? WHERE suite=?",(canonical({"id":key,"scope":body["scope"]}),suite))
                from .research_outbox import ResearchOutbox
                ResearchAdmission(self.k).settle(db,reservation["reservation"],body["metric_calls"])
                from .research_commons import ResearchCommons
                ResearchCommons(self.k).register(db,"gepa",key,body)
                ResearchOutbox(self.k).emit(db,"gepa.completed",key)
                self.k.event(db,actor,"gepa.executed",{"id":key,"suite":suite})
            return {"id":key,**body}
        except BaseException:
            # Never recycle a reserved evaluation corpus after uncertain execution.
            with self.k.tx() as db:
                row=db.execute("SELECT report FROM experiment_holdout WHERE suite=?",(suite,)).fetchone()
                if row and json.loads(row[0])==reservation:
                    db.execute("UPDATE experiment_holdout SET report=? WHERE suite=?",(canonical({**reservation,"scope":"GEPA failed; holdout retired"}),suite))
                    from .research_outbox import ResearchOutbox
                    ResearchAdmission(self.k).fail(db,reservation["reservation"])
                    ResearchOutbox(self.k).emit(db,"gepa.failed",suite)
                    self.k.event(db,actor,"gepa.failed",{"suite":suite,"reservation":reservation["reservation"]})
            raise
