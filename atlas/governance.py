"""Credential-bound review operations. Trusted local provisioning; no deployment."""
import secrets
import json
from .core import canonical,digest,identifier,Forbidden,Conflict,Missing
from .tribunal import Tribunal

class Governance:
    def __init__(self,k): self.k=k
    def install(self,db):
        db.execute("CREATE TABLE IF NOT EXISTS governance_identity(id TEXT PRIMARY KEY, role TEXT NOT NULL, token_hash TEXT UNIQUE NOT NULL, expires REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0)")
    def issue(self,principal,role,ttl,actor):
        if actor!="operator": raise Forbidden("operator only")
        identifier(principal)
        if role not in ("proposer","evaluator","security","release") or type(ttl) is not int or not 60<=ttl<=86400: raise ValueError("invalid scope")
        token="atlas_g_"+secrets.token_urlsafe(32)
        with self.k.tx() as db:
            self.install(db)
            if db.execute("SELECT 1 FROM governance_identity WHERE id=?",(principal,)).fetchone(): raise Conflict("principal exists")
            db.execute("INSERT INTO governance_identity VALUES(?,?,?,?,0)",(principal,role,digest(token),self.k.clock()+ttl))
            self.k.event(db,actor,"governance.issued",{"principal":principal,"role":role})
        return token
    def authenticate(self,token):
        if not isinstance(token,str) or not token.startswith("atlas_g_"): raise Forbidden("invalid credential")
        with self.k.tx() as db:
            self.install(db)
            row=db.execute("SELECT * FROM governance_identity WHERE token_hash=?",(digest(token),)).fetchone()
            if not row or row["revoked"] or row["expires"]<=self.k.clock(): raise Forbidden("credential unavailable")
            return row["id"],row["role"]
    def _guard(self,token,principal,role):
        def check(db):
            self.install(db)
            r=db.execute("SELECT * FROM governance_identity WHERE token_hash=?",(digest(token),)).fetchone()
            if not r or r["id"]!=principal or r["role"]!=role or r["revoked"] or r["expires"]<=self.k.clock():
                raise Forbidden("credential unavailable at mutation")
        return check
    def revoke(self,principal,actor):
        if actor!="operator": raise Forbidden("operator only")
        with self.k.tx() as db:
            self.install(db)
            row=db.execute("SELECT revoked FROM governance_identity WHERE id=?",(principal,)).fetchone()
            if not row: raise Missing("principal absent")
            if not row[0]:
                db.execute("UPDATE governance_identity SET revoked=1 WHERE id=?",(principal,))
                self.k.event(db,actor,"governance.revoked",{"principal":principal})
        return {"revoked":True}
    def dispatch(self,token,name,args):
        principal,role=self.authenticate(token)
        if not isinstance(args,dict): raise ValueError("object required")
        if name=="witness_equivocation_report":
            from .witness_quorum import WitnessQuorum
            if set(args)!={"left","right"}:raise ValueError("invalid equivocation arguments")
            return WitnessQuorum(self.k).report_equivocation(token,**args)
        if name=="witness_quorum_configure":
            from .witness_quorum import WitnessQuorum
            if set(args)!={"log","public_keys","minimum","initial"}:raise ValueError("invalid witness policy arguments")
            return WitnessQuorum(self.k).configure(token,**args)
        if name=="qualification_age_configure":
            from .qualification_freshness import QualificationFreshness
            if set(args)!={"kind","max_seconds"}:raise ValueError("invalid age arguments")
            return QualificationFreshness(self.k).configure(token,**args)
        if name in ("package_quorum_configure","package_countersign"):
            from .package_quorum import PackageQuorum
            required={"minimum"} if name=="package_quorum_configure" else {"package","key","signature"}
            if set(args)!=required:raise ValueError("invalid quorum arguments")
            q=PackageQuorum(self.k)
            return (q.configure if name=="package_quorum_configure" else q.countersign)(token,**args)
        if name in ("package_key_register","package_sign","package_signing_enable","package_key_revoke"):
            from .package_signing import PackageSigning
            fields={"package_key_register":{"publisher","public"},"package_sign":{"package","key","signature"},"package_signing_enable":set(),"package_key_revoke":{"key"}}
            if set(args)!=fields[name]:raise ValueError("invalid signing arguments")
            s=PackageSigning(self.k)
            return {"package_key_register":s.register,"package_sign":s.attest,"package_signing_enable":s.enable,"package_key_revoke":s.revoke}[name](token,**args)
        if name in ("package_publish","package_revoke"):
            from .intelligence_packages import IntelligencePackages
            required={"name","release_version","asset","receipt","min_correct_bps","dependencies","rights_evidence"} if name=="package_publish" else {"package"}
            if set(args)!=required:raise ValueError("invalid package arguments")
            p=IntelligencePackages(self.k)
            return (p.publish if name=="package_publish" else p.revoke)(token,**args)
        if name in ("allocation_trial_freeze","allocation_trial_score","allocation_trial_audit"):
            from .allocation_trial import AllocationTrial
            required={"pairs","budget_each","risk_each","predictor_slot","horizon"} if name=="allocation_trial_freeze" else {"trial"}
            if set(args)!=required:raise ValueError("invalid allocation trial arguments")
            t=AllocationTrial(self.k)
            return {"allocation_trial_freeze":t.freeze,"allocation_trial_score":t.score,"allocation_trial_audit":t.audit}[name](token,**args)
        if name in ("predictor_window_freeze","predictor_qualify","predictor_release","predictor_select","predictor_revoke"):
            from .predictor_qualification import PredictorQualification
            fields={"predictor_window_freeze":{"horizon","window_seconds","max_age"},"predictor_qualify":{"window"},"predictor_release":{"qualification","evidence"},"predictor_select":{"slot","release","expected_generation"},"predictor_revoke":{"release"}}
            if set(args)!=fields[name]:raise ValueError("invalid predictor governance arguments")
            q=PredictorQualification(self.k)
            return {"predictor_window_freeze":q.freeze,"predictor_qualify":q.qualify,"predictor_release":q.release,"predictor_select":q.select,"predictor_revoke":q.revoke}[name](token,**args)
        if name=="research_prediction_audit":
            from .research_predictor import ResearchPredictor
            if set(args)!={"prediction"}:raise ValueError("invalid prediction audit arguments")
            return ResearchPredictor(self.k).audit(token,**args)
        if name in ("methodology_select","methodology_revoke"):
            from .methodology_selection import MethodologySelection
            required={"slot","release","expected_generation"} if name=="methodology_select" else {"release"}
            if set(args)!=required:raise ValueError("invalid methodology selection arguments")
            m=MethodologySelection(self.k)
            return (m.select if name=="methodology_select" else m.revoke)(token,**args)
        if name in ("methodology_freeze","methodology_evaluate","methodology_qualify","methodology_release"):
            from .methodology_registry import MethodologyRegistry
            required={"methodology_freeze":{"suites","budget"},"methodology_evaluate":{"plan","suite"},"methodology_qualify":{"plan"},"methodology_release":{"qualification","evidence"}}[name]
            if set(args)!=required:raise ValueError("invalid methodology arguments")
            m=MethodologyRegistry(self.k)
            return {"methodology_freeze":m.freeze,"methodology_evaluate":m.evaluate,"methodology_qualify":m.qualify,"methodology_release":m.release}[name](token,**args)
        if name=="capability_frontier_compare":
            from .capability_frontier import CapabilityFrontier
            if set(args)!={"baseline","candidates","suite","min_correct_bps"}:raise ValueError("invalid frontier arguments")
            return CapabilityFrontier(self.k).compare(token,**args)
        if name=="compiled_build_audit":
            from .compiled_build_audit import CompiledBuildAudit
            if set(args)!={"receipt"}:raise ValueError("invalid build audit arguments")
            return CompiledBuildAudit(self.k).audit(token,**args)
        if name=="capability_qualify":
            from .capability_compiler import CapabilityCompiler
            if set(args)!={"plan","suite","min_correct_bps"}:raise ValueError("invalid compiler arguments")
            return CapabilityCompiler(self.k).qualify(token,**args)
        if name=="competence_audit":
            from .reproducibility_audit import ReproducibilityAudit
            if set(args)!={"receipt"}:raise ValueError("invalid audit arguments")
            return ReproducibilityAudit(self.k).audit(token,**args)
        if name=="competence_measure":
            from .competence_benchmark import CompetenceBenchmark
            if set(args)!={"asset","suite"}:raise ValueError("invalid benchmark arguments")
            return CompetenceBenchmark(self.k).run(token,**args)
        if name=="witness_attest":
            from .execution_witness import ExecutionWitness
            if set(args)!={"mission","task","result_hash","provider_ref","evidence"}:raise ValueError("invalid witness arguments")
            return ExecutionWitness(self.k).attest(token,**args)
        if name=="circuit_reset":
            from .circuit_breaker import CircuitBreaker
            if set(args)!={"mission","expected_generation","evidence"}:raise ValueError("invalid reset arguments")
            return CircuitBreaker(self.k).reset(token,**args)
        if name in ('cost_observe','cost_settle'):
            from .cost_reconciliation import CostReconciliation
            required={'reservation','line_ref','amount','evidence_hash'} if name=='cost_observe' else {'reservation'}
            if set(args)!=required:raise ValueError('invalid cost arguments')
            c=CostReconciliation(self.k)
            return (c.observe if name=='cost_observe' else c.settle)(token,**args)
        if name in ("qualification_renewal_propose","qualification_renewal_approve"):
            from .qualification_renewal import QualificationRenewal
            required={"asset","receipts","expected_generation"} if name=="qualification_renewal_propose" else {"proposal"}
            if set(args)!=required:raise ValueError("invalid renewal arguments")
            q=QualificationRenewal(self.k)
            return (q.propose if name=="qualification_renewal_propose" else q.approve)(token,**args)
        if name in ("sealed_policy","sealed_retire_cohort"):
            from .sealed_evaluation import SealedEvaluation
            required={"minimum"} if name=="sealed_policy" else {"cohort","reason"}
            if set(args)!=required:raise ValueError("invalid policy arguments")
            s=SealedEvaluation(self.k)
            return (s.configure if name=="sealed_policy" else s.retire_cohort)(token,**args)
        if name in ("sealed_register","sealed_revoke","sealed_challenge","sealed_admit"):
            from .sealed_evaluation import SealedEvaluation
            required={"sealed_register":{"public"},"sealed_revoke":{"key"},"sealed_challenge":{"nomination","key","cohort","ttl"},"sealed_admit":{"body","signature"}}[name]
            if set(args)!=required:raise ValueError("invalid sealed evaluation arguments")
            s=SealedEvaluation(self.k)
            return {"sealed_register":s.register,"sealed_revoke":s.revoke,"sealed_challenge":s.challenge,"sealed_admit":s.admit}[name](token,**args)
        if name=="research_retire":
            from .research_recovery import ResearchRecovery
            if set(args)!={"suite","reservation","evidence"}:raise ValueError("invalid retirement arguments")
            return ResearchRecovery(self.k).retire(token,**args)
        if name=="tournament_run":
            from .research_tournament import Tournament
            if set(args)!={"baseline","challengers","suite"}:raise ValueError("invalid tournament arguments")
            return Tournament(self.k).run(token,**args)
        if name=="flywheel_select":
            from .flywheel import Flywheel
            if set(args)!={"slot","result","expected_generation"}:raise ValueError("invalid selection arguments")
            return Flywheel(self.k).select(token,**args)
        if name=="shadow_review":
            from .promotion_gate import PromotionGate
            if set(args)!={"result","accepted","evidence"}:raise ValueError("invalid review arguments")
            return PromotionGate(self.k).review(token,**args)
        if name in ("shadow_freeze","shadow_execute"):
            from .shadow_campaign import ShadowCampaign
            required={"baseline","candidate","suite"} if name=="shadow_freeze" else {"plan"}
            if set(args)!=required:raise ValueError("invalid shadow arguments")
            s=ShadowCampaign(self.k)
            return (s.freeze if name=="shadow_freeze" else s.execute)(token,**args)
        if name in ("regression_propose","regression_approve"):
            from .regression_foundry import RegressionFoundry
            required={"audit"} if name=="regression_propose" else {"proposal","indices","evidence"}
            if set(args)!=required:raise ValueError("invalid regression arguments")
            f=RegressionFoundry(self.k)
            return (f.propose if name=="regression_propose" else f.approve)(token,**args)
        if name=="mutation_audit":
            from .mutation_lab import MutationLab
            if set(args)!={"asset"}:raise ValueError("invalid mutation arguments")
            return MutationLab(self.k).audit(token,**args)
        if name in ("antibody_extract","antibody_repair"):
            from .antibody import Antibody
            required={"trial"} if name=="antibody_extract" else {"asset","suite","cap"}
            if set(args)!=required:raise ValueError("invalid antibody arguments")
            a=Antibody(self.k)
            return (a.extract if name=="antibody_extract" else a.repair)(token,**args)
        if name=="linker_evaluate":
            from .linker import Linker
            if set(args)!={"assets","suite"}:raise ValueError("invalid linker arguments")
            return Linker(self.k).evaluate(token,**args)
        if name in ("succession_propose","succession_select"):
            from .succession import Succession
            required={"slot","primary","fallback","asset","trial"} if name=="succession_propose" else {"plan","expected_generation"}
            if set(args)!=required:raise ValueError("invalid succession arguments")
            s=Succession(self.k)
            return (s.propose if name=="succession_propose" else s.select)(token,**args)
        if name=="reuse_compress":
            from .reuse import Reuse
            if set(args)!={"asset","suite"}:raise ValueError("invalid reuse arguments")
            return Reuse(self.k).compress(token,**args)
        if name in ("semantic_freeze","semantic_evaluate"):
            from .semantic import Semantic
            required={"cases","baseline","candidate"} if name=="semantic_freeze" else {"suite","baseline_outputs","candidate_outputs"}
            if set(args)!=required:raise ValueError("invalid semantic arguments")
            s=Semantic(self.k)
            return (s.freeze if name=="semantic_freeze" else s.evaluate)(token,**args)
        if name=="meta_ablate":
            from .meta_science import MetaScience
            if set(args)!={"asset","suite"}: raise ValueError("invalid ablation arguments")
            return MetaScience(self.k).ablate(token,**args)
        if name=="frontier_evaluate":
            from .frontier import Frontier
            if set(args)!={"asset","suite"}: raise ValueError("invalid frontier arguments")
            return Frontier(self.k).evaluate(token,**args)
        if name in ("treasury_nominate","treasury_reproduce","treasury_release"):
            from .treasury import Treasury
            treasury=Treasury(self.k)
            required={"treasury_nominate":{"campaign"},"treasury_reproduce":{"nomination","suite"},"treasury_release":{"reproduction","evidence"}}[name]
            if not required<=set(args) or set(args)- (required|({"parents","conserve"} if name=="treasury_nominate" else {"isolated"} if name=="treasury_reproduce" else {"sealed_receipt","sealed_receipts"} if name=="treasury_release" else set())): raise ValueError("invalid treasury arguments")
            return {"treasury_nominate":treasury.nominate,"treasury_reproduce":treasury.reproduce,"treasury_release":treasury.release}[name](token,**args)
        t=Tribunal(self.k)
        guard=self._guard(token,principal,role)
        if role=="proposer" and name=="propose" and set(args)=={"artifact_hash","suite_hash","slot"}:
            return {"candidate":t.propose(principal,authorize=guard,**args)}
        if role in ("evaluator","security") and name=="review" and set(args)=={"candidate","accepted","receipt"}:
            t.review(principal=principal,role=role,authorize=guard,**args); return {"recorded":True}
        if role=="release" and name=="select" and set(args)=={"candidate","expected_generation"}:
            return t.activate(principal=principal,actor="operator",authorize=guard,**args)
        raise Forbidden("operation not permitted")
