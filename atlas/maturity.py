"""Evidence-first maturity rubric. Unknown gates never count as passed."""
from .core import digest,Forbidden
from .lab import verified_events
GATES={
 "signed_package_admission":("package.key_registered","package.signing_required","package.signed","package.key_revoked"),
 "package_supply_chain":("package.published","package.resolved","package.revoked"),
 "compiled_mission":("compiled.qualified","compiled.bound","compiled.task_executed"),
 "pipeline_optimization":("compiled.optimized",),
 "qualified_execution":("qualification.locked","qualified.input_bound","qualified.executed"),
 "reproducibility_audit":("competence.audited",),
 "competence_measurement":("competence.measured",),
 "recovery_capacity":("stress_capital.configured","stress_capital.designated"),
 "functional_solvency":("solvency.configured",),
 "mission_containment":("circuit.opened","circuit.closed"),
 "execution_witness":("witness.enabled","witness.attested"),
 "qualification_renewal":("qualification.renewed",),
 "adapter_admission":("adapter.bound","effect.reserved","effect.receipt"),
 "shared_resources":("workspace_budget.configured","task.claimed"),
 "cost_reconciliation":("cost.bound","cost.observed","cost.reconciled"),
 "durability":("mission.created","task.claimed","lease.expired"),
 "effect_accountability":("effect.reserved","effect.receipt","task.reconciled"),
 "research_conservation":("treasury.reproduced","treasury.released","regression.approved"),
 "intelligence_economics":("capital.frozen","capital.settled"),
 "provider_succession":("succession.proposed","succession.selected"),
 "causal_research":("causal.proposed","causal.observed"),
 "semantic_assurance":("semantic.frozen","semantic.evaluated"),
 "scheduled_requalification":("requalification.configured","requalification.swept"),
 "research_flywheel":("flywheel.selected","flywheel.requalification_required"),
 "tournament_qualification":("tournament.executed",),
 "shadow_qualification":("shadow.frozen","shadow.executed","shadow.reviewed"),
}
def maturity(k,actor):
    if actor!="operator":raise Forbidden("operator only")
    with k.tx() as db:
        counts={};head="0"*64
        for r,p in verified_events(db):
            counts[r["kind"]]=counts.get(r["kind"],0)+1;head=r["hash"]
        gates={}
        for name,kinds in GATES.items():
            observed=[x for x in kinds if counts.get(x,0)]
            gates[name]={"observed":observed,"missing":sorted(set(kinds)-set(observed)),"activity_coverage_percent":round(100*len(observed)/len(kinds),1),"production_qualified":False}
        body={"journal_head":head,"components":gates,"scope":"event-type activity coverage only; not engineering completion or control effectiveness","external_qualification":"unknown","deployment_authorized":False}
        return {"id":digest(body),**body}
