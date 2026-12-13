"""Local HTTP + MCP adapter. Authenticated, single trusted workspace only."""
import argparse
import hmac
import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from .core import Kernel, Conflict, Missing, Forbidden, canonical
from .evaluation import compare
from .routing import Model, rank_models

ROLES=("operator","infinitary","rakazo")
SCHEMAS={
 "submit_mission":("Submit a bounded DAG. All non-read tasks require separate operator approval.",{"spec":{"type":"object","required":["goal","tasks"],"additionalProperties":False,"properties":{"goal":{"type":"string","maxLength":4000},"tasks":{"type":"array","minItems":1,"maxItems":32,"items":{"type":"object","required":["id","title","instruction","kind","effect"],"additionalProperties":False,"properties":{"id":{"type":"string","pattern":"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$"},"title":{"type":"string"},"instruction":{"type":"string"},"kind":{"type":"string","enum":["engineering","research","operations","review"]},"effect":{"type":"string","enum":["read","change","send","spend","merge","delete"]},"depends_on":{"type":"array","items":{"type":"string"}},"target":{"type":"string","description":"Required exact target for every non-read effect."},"verify":{"type":"boolean"},"local_inference":{"type":"boolean"}}}}}},"idempotency_key":{"type":"string"}},["spec","idempotency_key"]),
 "list_missions":("List mission plans and worker-reported receipts in this workspace.",{},[]),
 "claim_task":("Claim one ready task for this backend. Returns a lease, or null. Never exceed the approved effect or target.",{"seconds":{"type":"integer","minimum":10,"maximum":3600},"local_inference":{"type":"boolean"}},[]),
 "renew_lease":("Renew an active task lease.",{"mission":{"type":"string"},"task":{"type":"string"},"lease":{"type":"string"},"seconds":{"type":"integer","minimum":10,"maximum":3600}},["mission","task","lease"]),
 "complete_task":("Report a result with source and observation receipts. Do not claim independent verification.",{"mission":{"type":"string"},"task":{"type":"string"},"lease":{"type":"string"},"success":{"type":"boolean"},"evidence":{"type":"array","items":{"type":"object","properties":{"source":{"type":"string"},"observation":{"type":"string"}},"required":["source","observation"],"additionalProperties":False}},"summary":{"type":"string"}},["mission","task","lease","success","evidence","summary"]),
 "recall_memory":("Find operator-recorded facts with optional valid-time and knowledge-time cutoffs (Unix seconds).",{"query":{"type":"string"},"as_of":{"type":"number"},"known_at":{"type":"number"}},["query"]),
 "decide_task":("Operator only: decide the exact task hash.",{"mission":{"type":"string"},"task":{"type":"string"},"spec_hash":{"type":"string"},"allow":{"type":"boolean"}},["mission","task","spec_hash","allow"]),
 "reconcile_uncertain":("Operator only: reconcile an uncertain task from independently inspected evidence. No retry.",{"mission":{"type":"string"},"task":{"type":"string"},"spec_hash":{"type":"string"},"occurred":{"type":"boolean"},"source":{"type":"string"},"observation":{"type":"string"}},["mission","task","spec_hash","occurred","source","observation"]),
 "rank_models":("Operator only: rank operator-attested models without performing inference.",{"models":{"type":"array","items":{"type":"object"}},"required":{"type":"array","items":{"type":"string"}},"sensitivity":{"type":"string"},"tokens":{"type":"integer"},"max_cents":{"type":"number"},"max_ms":{"type":"number"}},["models","required","sensitivity","tokens","max_cents","max_ms"]),
 "record_fact":("Operator only: record a sourced fact.",{"subject":{"type":"string"},"predicate":{"type":"string"},"value":{"type":"string"},"source":{"type":"string"},"valid_from":{"type":"number"}},["subject","predicate","value","source"]),
 "verify_audit":("Operator only: verify event hash chain.",{},[]),
 "list_events":("Operator only: latest audit events.",{},[]),
 "evaluate_candidate":("Operator only: paired evaluation report; never deploys.",{"cases":{"type":"array","items":{"type":"object"}},"baseline_id":{"type":"string"},"candidate_id":{"type":"string"},"manifest_hash":{"type":"string"}},["cases","baseline_id","candidate_id","manifest_hash"]),
}
SCHEMAS["verify_result"]=("Operator review of an exact result hash; releases dependencies only if accepted.", {"mission":{"type":"string"},"task":{"type":"string"},"result_hash":{"type":"string"},"accept":{"type":"boolean"},"source":{"type":"string"},"observation":{"type":"string"}},["mission","task","result_hash","accept","source","observation"])
OP_ONLY={"verify_result","submit_mission","list_missions","recall_memory","rank_models","reconcile_uncertain","decide_task","record_fact","verify_audit","list_events","evaluate_candidate"}
SCHEMAS.update({
 "cortex_add":("Record an immutable evidence claim with existing parent IDs and freshness TTL.",{"claim":{"type":"string"},"source":{"type":"string"},"parents":{"type":"array","items":{"type":"string"}},"ttl_seconds":{"type":"integer"}},["claim","source","parents","ttl_seconds"]),
 "cortex_status":("Check transitive evidence freshness and revocations.",{"node":{"type":"string"}},["node"]),
 "cortex_revoke":("Revoke evidence and contain affected active tasks.",{"node":{"type":"string"},"reason":{"type":"string"}},["node","reason"]),
})
OP_ONLY.update({"cortex_add","cortex_status","cortex_revoke"})
_spec=SCHEMAS["submit_mission"][1]["spec"]["properties"]
_spec["attempt_budget"]={"type":"integer","minimum":1,"maximum":96}
_spec["tasks"]["items"]["properties"]["evidence_nodes"]={"type":"array","items":{"type":"string"},"maxItems":32}
SCHEMAS.update({
 "qualification_freeze":("Freeze full exact-output evaluation cases by content hash.",{"cases":{"type":"array","items":{"type":"object"}}},["cases"]),
 "qualification_run":("Score supplied outputs on a frozen suite. Never deploys.",{"suite":{"type":"string"},"baseline_id":{"type":"string"},"candidate_id":{"type":"string"},"baseline_outputs":{"type":"object"},"candidate_outputs":{"type":"object"}},["suite","baseline_id","candidate_id","baseline_outputs","candidate_outputs"]),
})
OP_ONLY.update({"qualification_freeze","qualification_run"})
SCHEMAS.update({
 "recovery_tick":("Reconcile expired leases and project incidents.",{},[]),
 "recovery_replay":("Replay recent recorded lease decisions against a candidate policy without executing tasks.",{"policy":{"type":"object"}},["policy"]),
 "recovery_incidents":("List recent durable failure observations.",{},[]),
 "evolution_status":("Read active recovery policy and generation.",{},[]),
 "evolution_propose":("Qualify a bounded declarative recovery policy.",{"policy":{"type":"object"}},["policy"]),
 "evolution_activate":("Operator chooses a qualified policy using generation compare-and-swap.",{"candidate":{"type":"string"},"expected_generation":{"type":"integer"},"reason":{"type":"string"}},["candidate","expected_generation","reason"]),
})
OP_ONLY.update({n for n in SCHEMAS if n.startswith(("recovery_","evolution_"))})
SCHEMAS.update({
 "lab_campaign":("Execute finite recovery policy research with journal-derived regressions.",{},[]),
 "lab_register_skill":("Register operator-attested reusable instructions with evidence dependencies.",{"name":{"type":"string"},"instructions":{"type":"string"},"evidence":{"type":"array","items":{"type":"string"}}},["name","instructions","evidence"]),
 "lab_recall_skill":("Read an unretired skill with usable evidence.",{"skill":{"type":"string"}},["skill"]),
 "lab_retire_skill":("Retire a reusable skill.",{"skill":{"type":"string"}},["skill"]),
 "lab_observe":("Freeze an operator-reported calibration observation.",{"case":{"type":"string"},"model":{"type":"string"},"confidence":{"type":"number"},"correct":{"type":"boolean"},"source":{"type":"string"}},["case","model","confidence","correct","source"]),
 "lab_calibration":("Report Brier score and calibration error.",{"model":{"type":"string"}},["model"]),
 "resource_configure":("Configure immutable mission accounting cap.",{"mission":{"type":"string"},"cap":{"type":"integer"}},["mission","cap"]),
 "resource_reserve":("Reserve accounting units before external work.",{"mission":{"type":"string"},"key":{"type":"string"},"amount":{"type":"integer"}},["mission","key","amount"]),
 "resource_settle":("Operator settles a reservation from inspected usage.",{"reservation":{"type":"string"},"actual":{"type":"integer"}},["reservation","actual"]),
 "resource_status":("Inspect resource accounting balances.",{"mission":{"type":"string"}},["mission"]),
})
OP_ONLY.update(n for n in SCHEMAS if n.startswith(("lab_","resource_")))
WORKER_ONLY={"claim_task","renew_lease","complete_task"}

SCHEMAS.update({
 "identity_issue":("Operator provisions a mission-scoped worker credential; returned once.",{"principal":{"type":"string"},"backend":{"type":"string"},"mission":{"type":"string"},"ttl":{"type":"integer"}},["principal","backend","mission","ttl"]),
 "identity_revoke":("Operator revokes a workload and fences its leases.",{"principal":{"type":"string"}},["principal"]),
})
OP_ONLY.update({"identity_issue","identity_revoke"})

SCHEMAS.update({
 "meter_configure":("Configure requested output-token budget before execution.",{"mission":{"type":"string"},"cap":{"type":"integer"},"per_attempt":{"type":"integer"}},["mission","cap","per_attempt"]),
 "meter_status":("Read conservative inference reservations.",{"mission":{"type":"string"}},["mission"]),
 "inference_dispatch":("Consume a one-shot inference dispatch authorization.",{"mission":{"type":"string"},"task":{"type":"string"},"lease":{"type":"string"}},["mission","task","lease"]),
})
OP_ONLY.update({"meter_configure","meter_status"})
WORKER_ONLY.add("inference_dispatch")

SCHEMAS.update({
 "factory_genome":("Register a read-only experimental workflow genome.",{"name":{"type":"string"},"stages":{"type":"array","items":{"type":"object"}},"budget":{"type":"integer"}},["name","stages","budget"]),
 "factory_recombine":("Combine disjoint experimental workflows without inheriting permissions.",{"left":{"type":"string"},"right":{"type":"string"},"name":{"type":"string"}},["left","right","name"]),
 "factory_freeze":("Freeze a split evaluation corpus.",{"cases":{"type":"array","items":{"type":"object"}}},["cases"]),
 "factory_trial":("Compare supplied holdout outputs; no execution or deployment.",{"baseline":{"type":"string"},"candidate":{"type":"string"},"suite":{"type":"string"},"baseline_outputs":{"type":"object"},"candidate_outputs":{"type":"object"}},["baseline","candidate","suite","baseline_outputs","candidate_outputs"]),
 "factory_prioritize":("Rank bounded research investments using operator estimates.",{"items":{"type":"array","items":{"type":"object"}},"budget":{"type":"integer"}},["items","budget"]),
})
OP_ONLY.update(n for n in SCHEMAS if n.startswith("factory_"))

SCHEMAS.update({
 "observatory_snapshot":("Read journal-derived intelligence telemetry.",{},[]),
 "observatory_lineage":("Trace immutable workflow ancestry.",{"genome":{"type":"string"}},["genome"]),
 "observatory_overlap":("Find shared declared sources.",{"claims":{"type":"array","items":{"type":"object"}}},["claims"]),
 "observatory_pareto":("Compare supplied quality, cost and latency measures.",{"rows":{"type":"array","items":{"type":"object"}}},["rows"]),
})
OP_ONLY.update(n for n in SCHEMAS if n.startswith("observatory_"))

SCHEMAS.update({
 "governance_issue":("Provision a separate governance credential.",{"principal":{"type":"string"},"role":{"type":"string"},"ttl":{"type":"integer"}},["principal","role","ttl"]),
 "governance_revoke":("Revoke a governance credential.",{"principal":{"type":"string"}},["principal"]),
 "experiment_run":("Execute a bounded declarative experiment.",{"suite":{"type":"string"},"baseline":{"type":"array","items":{"type":"string"}},"max_candidates":{"type":"integer"}},["suite","baseline","max_candidates"]),
})
OP_ONLY.update({"governance_issue","governance_revoke","experiment_run"})

SCHEMAS.update({"compound_study":["Operator-only study; no runtime or deployment authority granted.",{"baseline":{"type":"string"},"candidate":{"type":"string"},"cohort":{"type":"string"},"rows":{"type":"array","items":{}}},["baseline","candidate","cohort","rows"]],"compound_asset":["Operator-only asset; no runtime or deployment authority granted.",{"name":{"type":"string"},"study":{"type":"string"},"evidence":{"type":"array","items":{}},"parents":{"type":"array","items":{}}},["name","study","evidence","parents"]],"compound_recall":["Operator-only recall; no runtime or deployment authority granted.",{"asset":{"type":"string"}},["asset"]],"compound_retire":["Operator-only retire; no runtime or deployment authority granted.",{"asset":{"type":"string"}},["asset"]],"compound_failures":["Operator-only failures; no runtime or deployment authority granted.",{},[]],"adapter_register":["Operator-only register; no runtime or deployment authority granted.",{"engine":{"type":"string"},"revision":{"type":"string"},"artifact":{"type":"string"},"author":{"type":"string"}},["engine","revision","artifact","author"]],"adapter_attest":["Operator-only attest; no runtime or deployment authority granted.",{"manifest":{"type":"string"},"reviewer":{"type":"string"},"gates":{"type":"object"},"receipt":{"type":"string"}},["manifest","reviewer","gates","receipt"]],"adapter_status":["Operator-only status; no runtime or deployment authority granted.",{"manifest":{"type":"string"},"qualification":{"type":"string"}},["manifest","qualification"]],"adapter_revoke":["Operator-only revoke; no runtime or deployment authority granted.",{"manifest":{"type":"string"}},["manifest"]]})
OP_ONLY.update(n for n in SCHEMAS if n.startswith(("compound_","adapter_")))

SCHEMAS.update({
 "campaign_run":("Execute local bounded research; consume a frozen holdout.",{"suite":{"type":"string"},"baseline":{"type":"array","items":{"type":"string"}},"max_candidates":{"type":"integer"}},["suite","baseline","max_candidates"]),
 "campaign_preserve":("Preserve an eligible local campaign as a non-authoritative intellectual asset.",{"campaign":{"type":"string"},"evidence":{"type":"array","items":{"type":"string"}}},["campaign","evidence"]),
 "campaign_inventory":("List local executed campaign summaries.",{},[]),
})
OP_ONLY.update(n for n in SCHEMAS if n.startswith("campaign_"))

SCHEMAS.update({
 "crm_configure":("Configure standing internal autonomy limits.",{"enabled":{"type":"boolean"},"max_per_tick":{"type":"integer"},"total_cap":{"type":"integer"}},["enabled","max_per_tick","total_cap"]),
 "crm_put":("Create or revise a local opportunity.",{"opportunity":{"type":"string"},"expected_revision":{"type":"integer"},"body":{"type":"object"}},["opportunity","expected_revision","body"]),
 "crm_tick":("Execute bounded local internal reviews.",{},[]),
 "crm_inventory":("Inspect local opportunity and work records.",{},[]),
})
OP_ONLY.update(n for n in SCHEMAS if n.startswith("crm_"))

SCHEMAS.update({
 "economy_configure":("Set standing mission attempt reservation limits.",{"enabled":{"type":"boolean"},"cap":{"type":"integer"}},["enabled","cap"]),
 "economy_tick":("Reconcile and admit bounded read-only CRM missions.",{},[]),
 "economy_inventory":("Inspect economic mission states and reservations.",{},[]),
})
OP_ONLY.update(n for n in SCHEMAS if n.startswith("economy_"))

SCHEMAS.update({
 "institution_configure":("Configure bounded standing research admission.",{"enabled":{"type":"boolean"},"cap":{"type":"integer"}},["enabled","cap"]),
 "institution_tick":("Generate deduplicated research from integrity-checked operational events.",{},[]),
 "institution_snapshot":("Inspect institutional functions, proposals, economic states and assets.",{},[]),
})
OP_ONLY.update(n for n in SCHEMAS if n.startswith("institution_"))

SCHEMAS.update({
 "treasury_inventory":("Inspect reproduced local intellectual assets.",{},[]),
 "treasury_recall":("Recall a currently usable reproduced asset.",{"asset":{"type":"string"}},["asset"]),
 "treasury_revoke":("Revoke a reproduced asset.",{"asset":{"type":"string"}},["asset"]),
})
OP_ONLY.update(n for n in SCHEMAS if n.startswith("treasury_"))

SCHEMAS["frontier_inventory"]=("Inspect longitudinal qualification receipts.",{},[])
OP_ONLY.add("frontier_inventory")

SCHEMAS["meta_inventory"]=("Inspect controlled component ablations.",{},[])
OP_ONLY.add("meta_inventory")

SCHEMAS["treasury_export"]=("Export redacted qualified local program receipt.",{"asset":{"type":"string"}},["asset"])
SCHEMAS["research_compare"]=("Compare two bounded search methods under matched evaluation-call budgets.",{"suite":{"type":"string"},"cap":{"type":"integer"}},["suite","cap"])
OP_ONLY.update({"treasury_export","research_compare"})

SCHEMAS["gepa_run"]=("Run optional GEPA local research under a bounded metric-call budget.",{"suite":{"type":"string"},"budget":{"type":"integer"},"model_backed":{"type":"boolean"},"parent":{"type":"string"},"adaptive":{"type":"boolean"},"methodology_slot":{"type":"string"},"allocation":{"type":"string"}},["suite","budget"])
OP_ONLY.add("gepa_run")

SCHEMAS.update({
 "capital_register":("Register evidence-linked intellectual property metadata.",{"asset":{"type":"string"},"owner":{"type":"string"},"license_ref":{"type":"string"},"artifact":{"type":"string"}},["asset","owner","license_ref","artifact"]),
 "capital_freeze":("Freeze a paired economic qualification cohort.",{"asset":{"type":"string"},"cohort":{"type":"string"},"cases":{"type":"array","items":{"type":"object"}},"baseline":{"type":"string"},"candidate":{"type":"string"},"margin_bps":{"type":"integer"}},["asset","cohort","cases","baseline","candidate","margin_bps"]),
 "capital_settle":("Record bounded paired outcomes without release authority.",{"trial":{"type":"string"},"rows":{"type":"array","items":{"type":"object"}},"evidence":{"type":"array","items":{"type":"string"}}},["trial","rows","evidence"]),
 "capital_inspect":("Inspect capital and current evidence validity.",{"asset":{"type":"string"}},["asset"]),
 "capital_quarantine":("Monotonically quarantine a capital record.",{"asset":{"type":"string"},"reason":{"type":"string"}},["asset","reason"])
})
OP_ONLY.update(n for n in SCHEMAS if n.startswith("capital_"))

SCHEMAS["effect_inventory"]=("Inspect durable external-effect handoffs; never retry automatically.",{},[])
OP_ONLY.add("effect_inventory")

SCHEMAS.update({
 "causal_propose":("Register an evidence-bound causal hypothesis.",{"exposure":{"type":"string"},"outcome":{"type":"string"},"confounders":{"type":"array"},"evidence":{"type":"array"}},["exposure","outcome","confounders","evidence"]),
 "causal_observe":("Record a supporting or contradicting observation.",{"hypothesis":{"type":"string"},"direction":{"type":"string"},"fingerprint":{"type":"string"},"evidence":{"type":"array"},"method":{"type":"string"}},["hypothesis","direction","fingerprint","evidence","method"]),
 "causal_inspect":("Inspect current evidence and contradiction status.",{"hypothesis":{"type":"string"}},["hypothesis"])
})
OP_ONLY.update(n for n in SCHEMAS if n.startswith("causal_"))

SCHEMAS.update({
 "operational_snapshot":("Capture verified journal and task state metrics.",{},[]),
 "operational_compare":("Compare two journal-anchored observations.",{"earlier":{"type":"string"},"later":{"type":"string"}},["earlier","later"]),
 "operational_capacity":("Inspect current eligible economic observations.",{"asset":{"type":"string"}},["asset"]),
 "operational_simulate":("Run a bounded FIFO queue counterfactual.",{"work":{"type":"array"},"scenarios":{"type":"array"}},["work","scenarios"])
})
OP_ONLY.update(n for n in SCHEMAS if n.startswith("operational_"))

SCHEMAS["reuse_inspect"]=("Inspect bounded capability compression evidence.",{"trial":{"type":"string"}},["trial"])
OP_ONLY.add("reuse_inspect")

SCHEMAS["succession_inspect"]=("Inspect evidence-qualified route succession metadata.",{"slot":{"type":"string"}},["slot"])
OP_ONLY.add("succession_inspect")

SCHEMAS["assurance_report"]=("Summarize journal-derived control evidence without certification.",{},[])
OP_ONLY.add("assurance_report")

SCHEMAS["linker_inspect"]=("Inspect qualified component composition evidence.",{"trial":{"type":"string"}},["trial"])
OP_ONLY.add("linker_inspect")

SCHEMAS["antibody_inspect"]=("Inspect historical counterexample repair evidence.",{"repair":{"type":"string"}},["repair"])
OP_ONLY.add("antibody_inspect")

SCHEMAS["cache_execute"]=("Execute qualified deterministic program with dependency-aware exact reuse.",{"asset":{"type":"string"},"inputs":{"type":"array","items":{"type":"string"}}},["asset","inputs"])
OP_ONLY.add("cache_execute")

SCHEMAS["mutation_inspect"]=("Inspect historical regression mutation sensitivity.",{"audit":{"type":"string"}},["audit"])
OP_ONLY.add("mutation_inspect")

SCHEMAS.update({
 "research_event_claim":("Lease a durable research event.",{"seconds":{"type":"integer"}},["seconds"]),
 "research_event_ack":("Acknowledge a fenced research delivery.",{"event":{"type":"string"},"fence":{"type":"string"}},["event","fence"]),
 "research_event_status":("Inspect durable research delivery states.",{},[])
})
OP_ONLY.update(("research_event_claim","research_event_ack","research_event_status"))

SCHEMAS.update({
 "dependency_impact":("Inspect transitive evidence blast radius.",{"evidence":{"type":"string"}},["evidence"]),
 "research_allocate":("Optimize bounded research portfolio using supplied estimates.",{"items":{"type":"array","items":{"type":"object"}},"budget":{"type":"integer"},"risk_cap":{"type":"integer"}},["items","budget","risk_cap"])
})
OP_ONLY.update(("dependency_impact","research_allocate"))

SCHEMAS.update({
 "institutional_replay":("Replay local mission claim history and shadow recovery decisions.",{"mission":{"type":"string"},"policy":{"type":"object"}},["mission","policy"]),
 "disagreement_analyze":("Analyze matched correctness and joint errors.",{"cases":{"type":"array"},"agents":{"type":"object"}},["cases","agents"])
})
OP_ONLY.update(("institutional_replay","disagreement_analyze"))

SCHEMAS.update({
 "asset_manifest":("Create a current local research dependency manifest.",{"asset":{"type":"string"}},["asset"]),
 "asset_manifest_verify":("Verify a pinned local manifest.",{"asset":{"type":"string"},"expected":{"type":"string"}},["asset","expected"]),
 "maturity_report":("Report journal-derived activity coverage without production claims.",{},[])
})
OP_ONLY.update(("asset_manifest","asset_manifest_verify","maturity_report"))

SCHEMAS.update({
 "knowledge_hygiene":("Inspect exact duplicate claims without merging evidence.",{},[]),
 "opportunity_discover":("Discover research opportunities from verified failure events.",{},[]),
 "opportunity_plan":("Optimize a portfolio of observed failure classes.",{"items":{"type":"array"},"budget":{"type":"integer"},"risk_cap":{"type":"integer"}},["items","budget","risk_cap"])
})
OP_ONLY.update(("knowledge_hygiene","opportunity_discover","opportunity_plan"))

SCHEMAS["promotion_inspect"]=("Inspect independently reviewed shadow research eligibility.",{"result":{"type":"string"}},["result"])
OP_ONLY.add("promotion_inspect")

SCHEMAS["research_returns"]=("Report measured local shadow CPU and current eligibility.",{},[])
OP_ONLY.add("research_returns")

SCHEMAS["flywheel_sweep"]=("Revalidate research selections and enqueue durable requalification notices.",{"limit":{"type":"integer"},"after":{"type":"string"}},[])
OP_ONLY.add("flywheel_sweep")

SCHEMAS["information_value"]=("Rank proposed binary experiments by expected information gain per cost.",{"prior":{"type":"object"},"experiments":{"type":"array"}},["prior","experiments"])
OP_ONLY.add("information_value")

SCHEMAS.update({
 "requalification_configure":("Configure persistent local research requalification schedule.",{"enabled":{"type":"boolean"},"interval_seconds":{"type":"integer"}},["enabled","interval_seconds"]),
 "requalification_tick":("Run one due research requalification page.",{"limit":{"type":"integer"}},[])
})
OP_ONLY.update(("requalification_configure","requalification_tick"))

SCHEMAS["capital_yield"]=("Inspect journal-derived intellectual asset utilization.",{},[])
OP_ONLY.add("capital_yield")

SCHEMAS["effect_enforce"]=("Enable irreversible scoped effect receipt enforcement before mission execution.",{"mission":{"type":"string"}},["mission"])
OP_ONLY.add("effect_enforce")

SCHEMAS.update({
 "research_consume":("Atomically triage a fenced research event.",{"event":{"type":"string"},"fence":{"type":"string"}},["event","fence"]),
 "research_inbox":("Inspect persisted research triage receipts.",{},[]),
 "research_admission_configure":("Configure workspace evaluation-call admission.",{"cap":{"type":"integer"},"parallel":{"type":"integer"}},["cap","parallel"]),
 "research_admission_status":("Inspect workspace research admission.",{},[])
})
OP_ONLY.update(("research_consume","research_inbox","research_admission_configure","research_admission_status"))

SCHEMAS.update({
 "research_runner_tick":("Execute bounded local research triage.",{"limit":{"type":"integer"}},["limit"]),
 "research_quarantine":("Inspect quarantined research deliveries.",{},[])
})
OP_ONLY.update(("research_runner_tick","research_quarantine"))

SCHEMAS["adapter_bind"]=("Bind reviewed adapter metadata to a strict scoped mission before claims.",{"mission":{"type":"string"},"manifest":{"type":"string"},"qualification":{"type":"string"},"principal":{"type":"string"}},["mission","manifest","qualification","principal"])
OP_ONLY.add("adapter_bind")

SCHEMAS.update({
 "workspace_budget_configure":("Configure shared immutable attempt and concurrency budget.",{"cap":{"type":"integer"},"parallel":{"type":"integer"}},["cap","parallel"]),
 "workspace_budget_status":("Inspect shared attempt admission.",{},[])
})
OP_ONLY.update(("workspace_budget_configure","workspace_budget_status"))

SCHEMAS["cost_bind"]=("Bind a held resource reservation to provider and currency.",{"reservation":{"type":"string"},"provider":{"type":"string"},"currency":{"type":"string"}},["reservation","provider","currency"])
OP_ONLY.add("cost_bind")

SCHEMAS.update({
 "execution_trace":("Inspect redacted mission trace and result integrity.",{"mission":{"type":"string"}},["mission"]),
 "institutional_index":("Inspect current asset qualification and known evidence expiry.",{},[])
})
OP_ONLY.update(("execution_trace","institutional_index"))

SCHEMAS.update({
 "circuit_trip":("Open a mission circuit and fence active work.",{"mission":{"type":"string"},"expected_generation":{"type":"integer"},"reason":{"type":"string"}},["mission","expected_generation","reason"]),
 "circuit_status":("Inspect the current mission circuit.",{"mission":{"type":"string"}},["mission"])
})
OP_ONLY.update(("circuit_trip","circuit_status"))

SCHEMAS.update({
 "incident_research_tick":("Project verified incidents into durable research triage.",{"limit":{"type":"integer"}},["limit"]),
 "incident_research_inventory":("Inspect incident research classes.",{},[])
})
OP_ONLY.update(("incident_research_tick","incident_research_inventory"))

SCHEMAS["witness_enable"]=("Require separate evaluator attestation before accepting strict effect results.",{"mission":{"type":"string"}},["mission"])
OP_ONLY.add("witness_enable")

SCHEMAS.update({
 "solvency_configure":("Pin functional coverage contract for qualified local alternatives.",{"slot":{"type":"string"},"assets":{"type":"array"},"cases":{"type":"array"},"minimum":{"type":"integer"},"expected_generation":{"type":"integer"}},["slot","assets","cases","minimum","expected_generation"]),
 "solvency_inspect":("Inspect coverage and hypothetical evidence withdrawal.",{"slot":{"type":"string"},"withdraw":{"type":"array"}},["slot"])
})
OP_ONLY.update(("solvency_configure","solvency_inspect"))

SCHEMAS["intelligence_balance"]=("Inspect current intellectual asset counts and unresolved qualification obligations.",{},[])
OP_ONLY.add("intelligence_balance")

SCHEMAS.update({
 "stress_capital_configure":("Reserve a portion of workspace attempts for recovery.",{"reserve":{"type":"integer"}},["reserve"]),
 "stress_capital_designate":("Designate an unstarted read-only recovery mission.",{"mission":{"type":"string"}},["mission"])
})
OP_ONLY.update(("stress_capital_configure","stress_capital_designate"))

SCHEMAS["capital_preservation_plan"]=("Prioritize unavailable intellectual assets by observed use and dependency impact.",{"limit":{"type":"integer"}},[])
OP_ONLY.add("capital_preservation_plan")

SCHEMAS["robust_portfolio"]=("Select minimum-cost alternatives under declared shared failure scenarios.",{"options":{"type":"array"},"scenarios":{"type":"array"},"budget":{"type":"integer"},"minimum":{"type":"integer"}},["options","scenarios","budget","minimum"])
OP_ONLY.add("robust_portfolio")

SCHEMAS["competence_inspect"]=("Inspect a local competence benchmark and revalidate eligibility.",{"receipt":{"type":"string"}},["receipt"])
OP_ONLY.add("competence_inspect")

SCHEMAS.update({
 "qualification_lock_bind":("Bind an unstarted read mission to current research assurance and measured competence.",{"mission":{"type":"string"},"asset":{"type":"string"},"receipt":{"type":"string"},"min_correct_bps":{"type":"integer"}},["mission","asset","receipt","min_correct_bps"]),
 "qualification_lock_status":("Revalidate a pinned mission qualification.",{"mission":{"type":"string"}},["mission"])
})
OP_ONLY.update(("qualification_lock_bind","qualification_lock_status"))

SCHEMAS.update({
 "debt_allocate":("Allocate bounded estimated recovery resources with live prerequisites.",{"options":{"type":"object"},"budget":{"type":"integer"}},["options","budget"]),
 "debt_observe":("Measure current qualification against an immutable recovery plan.",{"plan":{"type":"string"}},["plan"])
})
OP_ONLY.update(("debt_allocate","debt_observe"))

SCHEMAS["qualified_input_bind"]=("Pin inputs for a verified local DSL task.",{"mission":{"type":"string"},"task":{"type":"string"},"inputs":{"type":"array"}},["mission","task","inputs"])
OP_ONLY.add("qualified_input_bind")

SCHEMAS.update({
 "research_commons_lookup":("Find prior exact task-semantic research outcomes.",{"suite":{"type":"string"}},["suite"]),
 "research_commons_backfill":("Index historical local campaign receipts in bounded batches.",{"limit":{"type":"integer"}},[])
})
OP_ONLY.update(("research_commons_lookup","research_commons_backfill"))

SCHEMAS.update({
 "evaluator_mutation_audit":("Test evaluator receipt protocol against malformed variants.",{},[]),
 "confidence_calibration":("Calculate descriptive calibration from supplied labeled outcomes.",{"rows":{"type":"array"}},["rows"])
})
OP_ONLY.update(("evaluator_mutation_audit","confidence_calibration"))

SCHEMAS["novelty_enable"]=("Enable irreversible exact local research overlap admission.",{},[])
OP_ONLY.add("novelty_enable")

SCHEMAS.update({
 "capability_compile":("Compile a bounded qualified local text pipeline.",{"components":{"type":"array"}},["components"]),
 "capability_execute":("Execute a separately qualified local pipeline.",{"receipt":{"type":"string"},"inputs":{"type":"array"}},["receipt","inputs"])
})
OP_ONLY.update(("capability_compile","capability_execute"))

SCHEMAS.update({
 "methodology_trial_run":("Compare fixed and adaptive GEPA under equal evaluation caps.",{"suite":{"type":"string"},"budget":{"type":"integer"}},["suite","budget"]),
 "methodology_trial_inspect":("Inspect immutable methodology comparison.",{"trial":{"type":"string"}},["trial"])
})
OP_ONLY.update(("methodology_trial_run","methodology_trial_inspect"))

SCHEMAS["compiled_task_bind"]=("Bind independently qualified composition to immutable task inputs.",{"mission":{"type":"string"},"task":{"type":"string"},"receipt":{"type":"string"},"inputs":{"type":"array"}},["mission","task","receipt","inputs"])
OP_ONLY.add("compiled_task_bind")

SCHEMAS.update({
 "package_resolve":("Resolve eligible local packages; optionally minimize changes from a historical lock.",{"roots":{"type":"array"},"previous_lock":{"type":"string"}},["roots"]),
 "package_compile":("Compile an immutable resolved package lock.",{"lock":{"type":"string"}},["lock"]),
 "package_inspect":("Inspect current package lock validity.",{"lock":{"type":"string"}},["lock"])
})
OP_ONLY.update(("package_resolve","package_compile","package_inspect"))

SCHEMAS.update({
 "pipeline_optimize":("Create a conservative stage-preserving optimized plan.",{"plan":{"type":"string"}},["plan"]),
 "pipeline_differential":("Compare stage fingerprints and final outputs on bounded inputs.",{"baseline":{"type":"string"},"candidate":{"type":"string"},"inputs":{"type":"array"}},["baseline","candidate","inputs"])
})
OP_ONLY.update(("pipeline_optimize","pipeline_differential"))

SCHEMAS["methodology_selection_status"]=("Inspect current governed methodology selection.",{"slot":{"type":"string"}},["slot"])
OP_ONLY.add("methodology_selection_status")

SCHEMAS.update({
 "package_inventory":("Inspect redacted package bill of materials.",{"lock":{"type":"string"}},["lock"]),
 "package_impact":("Trace historical affected locks, plans, qualifications and mission tasks.",{"package":{"type":"string"}},["package"])
})
OP_ONLY.update(("package_inventory","package_impact"))

SCHEMAS.update({
 "pipeline_cache_execute":("Reuse exact qualified local pipeline outputs after revalidation.",{"receipt":{"type":"string"},"inputs":{"type":"array"}},["receipt","inputs"]),
 "pipeline_cache_purge":("Purge local compiled pipeline cache.",{},[])
})
OP_ONLY.update(("pipeline_cache_execute","pipeline_cache_purge"))

SCHEMAS["methodology_yield"]=("Measure historical methodology derivation, qualified assets and observed reuse.",{},[])
OP_ONLY.add("methodology_yield")

SCHEMAS.update({
 "methodology_allocate":("Plan research using conservative observed campaign conversion.",{"options":{"type":"array"},"budget":{"type":"integer"},"risk_cap":{"type":"integer"},"exploration_budget":{"type":"integer"},"exploration_risk":{"type":"integer"}},["options","budget","risk_cap"]),
 "methodology_allocation_observe":("Observe actual execution of an immutable research allocation.",{"plan":{"type":"string"}},["plan"])
})
OP_ONLY.update(("methodology_allocate","methodology_allocation_observe"))

SCHEMAS.update({
 "package_transparency_checkpoint":("Create a redacted Merkle checkpoint for package journal events.",{},[]),
 "package_transparency_prove":("Prove package event inclusion in an exact historical checkpoint.",{"checkpoint":{"type":"object"},"event_seq":{"type":"integer"}},["checkpoint","event_seq"])
})
OP_ONLY.update(("package_transparency_checkpoint","package_transparency_prove"))

SCHEMAS.update({
 "research_forecast_freeze":("Preregister allocation delivery probabilities and a fixed horizon.",{"plan":{"type":"string"},"predictions":{"type":"object"},"horizon":{"type":"integer"}},["plan","predictions","horizon"]),
 "research_forecast_score":("Score a closed preregistered research delivery forecast.",{"forecast":{"type":"string"}},["forecast"])
})
OP_ONLY.update(("research_forecast_freeze","research_forecast_score"))

SCHEMAS["pipeline_economics_measure"]=("Compare matched direct and warm-cache execution costs including admission overhead.",{"receipt":{"type":"string"},"inputs":{"type":"array"},"repetitions":{"type":"integer"}},["receipt","inputs","repetitions"])
OP_ONLY.add("pipeline_economics_measure")

SCHEMAS.update({
 "research_prediction_freeze":("Freeze a prospective learned forecast and pooled baseline.",{"plan":{"type":"string"},"horizon":{"type":"integer"},"predictor_slot":{"type":"string"}},["plan","horizon"]),
 "research_prediction_score":("Compare prospective predictor against its frozen baseline.",{"prediction":{"type":"string"}},["prediction"]),
 "research_prediction_report":("Report prospective predictive loss without automatic promotion.",{},[])
})
OP_ONLY.update(("research_prediction_freeze","research_prediction_score","research_prediction_report"))

SCHEMAS["package_transparency_consistency"]=("Prove append-only extension between exact package checkpoints.",{"old":{"type":"object"},"new":{"type":"object"}},["old","new"])
OP_ONLY.add("package_transparency_consistency")

SCHEMAS["qualification_containment_sweep"]=("Fence invalid pinned capabilities and downstream tasks in bounded mission batches.",{"limit":{"type":"integer"},"after":{"type":"string"}},[])
OP_ONLY.add("qualification_containment_sweep")

SCHEMAS["pipeline_adaptive_execute"]=("Route exact qualified local execution using conservative matched cost evidence.",{"receipt":{"type":"string"},"inputs":{"type":"array"},"economics":{"type":"string"},"max_age_seconds":{"type":"integer"},"metric":{"type":"string"}},["receipt","inputs"])
OP_ONLY.add("pipeline_adaptive_execute")

SCHEMAS["predictor_selection_status"]=("Inspect governed predictor eligibility and recent prospective surveillance.",{"slot":{"type":"string"}},["slot"])
OP_ONLY.add("predictor_selection_status")

SCHEMAS.update({
 "dependency_schedule_configure":("Configure generation-fenced qualification containment surveillance.",{"enabled":{"type":"boolean"},"interval_seconds":{"type":"integer"},"expected_generation":{"type":"integer"}},["enabled","interval_seconds","expected_generation"]),
 "dependency_schedule_tick":("Run one due bounded containment page.",{"limit":{"type":"integer"}},[]),
 "dependency_schedule_status":("Inspect persisted dependency surveillance state.",{},[])
})
OP_ONLY.update(("dependency_schedule_configure","dependency_schedule_tick","dependency_schedule_status"))

SCHEMAS["witness_quorum_accept"]=("Accept separately signed checkpoint endorsements against the pinned policy.",{"checkpoint":{"type":"object"},"receipts":{"type":"array"},"proof":{"type":"object"}},["checkpoint","receipts"])
OP_ONLY.add("witness_quorum_accept")

SCHEMAS["capability_frontier_select"]=("Inspect an eligible measured capability selection without changing mission bindings.",{"report":{"type":"string"}},["report"])
OP_ONLY.add("capability_frontier_select")

SCHEMAS["allocation_trial_report"]=("Report all matched allocation trials, including incomplete outcomes.",{},[])
OP_ONLY.add("allocation_trial_report")

def tool_schema(name):
    desc,props,required=SCHEMAS[name]
    return {"name":name,"description":desc,"inputSchema":{"type":"object","properties":props,"required":required,"additionalProperties":False}}

def allowed(name,role):
    return name in SCHEMAS and (name not in OP_ONLY or role=="operator") and (name not in WORKER_ONLY or role in {"rakazo","infinitary"})

def dispatch(k,role,name,a):
    if not allowed(name,role): raise Forbidden("tool not permitted")
    if not isinstance(a,dict): raise ValueError("arguments must be object")
    _,props,required=SCHEMAS[name]
    if set(a)-set(props) or set(required)-set(a): raise ValueError("unexpected or missing arguments")
    if name in ("evaluator_mutation_audit","confidence_calibration"):
        from .evaluator_assurance import mutation_audit,calibration
        return mutation_audit() if name=="evaluator_mutation_audit" else calibration(**a)
    if name=="capability_frontier_select":
        from .capability_frontier import CapabilityFrontier
        return CapabilityFrontier(k).select(actor=role,**a)
    if name=="pipeline_adaptive_execute":
        from .adaptive_pipeline import AdaptivePipeline
        return AdaptivePipeline(k).execute(actor=role,**a)
    if name=="pipeline_economics_measure":
        from .pipeline_economics import PipelineEconomics
        return PipelineEconomics(k).measure(actor=role,**a)
    if name in ("pipeline_cache_execute","pipeline_cache_purge"):
        from .pipeline_cache import PipelineCache
        p=PipelineCache(k)
        return (p.execute if name=="pipeline_cache_execute" else p.purge)(actor=role,**a)
    if name in ("pipeline_optimize","pipeline_differential"):
        from .pipeline_optimizer import PipelineOptimizer
        p=PipelineOptimizer(k)
        return (p.create if name=="pipeline_optimize" else p.differential)(actor=role,**a)
    if name in ("dependency_schedule_configure","dependency_schedule_tick","dependency_schedule_status"):
        from .dependency_surveillance import DependencySurveillance
        s=DependencySurveillance(k)
        return {"dependency_schedule_configure":s.configure,"dependency_schedule_tick":s.tick,"dependency_schedule_status":s.status}[name](actor=role,**a)
    if name=="qualification_containment_sweep":
        from .dependency_fence import sweep
        return sweep(k,actor=role,**a)
    if name=="witness_quorum_accept":
        from .witness_quorum import WitnessQuorum
        return WitnessQuorum(k).accept(actor=role,**a)
    if name=="package_transparency_consistency":
        from .transparency_consistency import prove
        return prove(k,actor=role,**a)
    if name in ("package_transparency_checkpoint","package_transparency_prove"):
        from .package_transparency import PackageTransparency
        t=PackageTransparency(k)
        return (t.checkpoint if name=="package_transparency_checkpoint" else t.prove)(actor=role,**a)
    if name in ("package_inventory","package_impact"):
        from .package_inventory import inventory,impact
        return (inventory if name=="package_inventory" else impact)(k,actor=role,**a)
    if name in ("package_resolve","package_compile","package_inspect"):
        from .intelligence_packages import IntelligencePackages
        p=IntelligencePackages(k)
        return {"package_resolve":p.resolve,"package_compile":p.compile,"package_inspect":p.inspect}[name](actor=role,**a)
    if name=="compiled_task_bind":
        from .compiled_execution import CompiledExecution
        return CompiledExecution(k).bind(actor=role,**a)
    if name in ("capability_compile","capability_execute"):
        from .capability_compiler import CapabilityCompiler
        c=CapabilityCompiler(k)
        return (c.compile if name=="capability_compile" else c.execute)(actor=role,**a)
    if name=="qualified_input_bind":
        from .qualified_execution import QualifiedExecution
        return QualifiedExecution(k).bind(**a,actor=role)
    if name in ("qualification_lock_bind","qualification_lock_status"):
        from .qualification_lock import QualificationLock
        q=QualificationLock(k)
        return (q.bind if name=="qualification_lock_bind" else q.status)(actor=role,**a)
    if name=="competence_inspect":
        from .competence_benchmark import CompetenceBenchmark
        return CompetenceBenchmark(k).inspect(**a,actor=role)
    if name=="robust_portfolio":
        from .robust_portfolio import select
        return select(**a)
    if name in ("stress_capital_configure","stress_capital_designate"):
        from .stress_capital import StressCapital
        s=StressCapital(k)
        return (s.configure if name=="stress_capital_configure" else s.designate)(actor=role,**a)
    if name in ("debt_allocate","debt_observe"):
        from .debt_allocation import DebtAllocation
        d=DebtAllocation(k)
        return (d.plan if name=="debt_allocate" else d.observe)(actor=role,**a)
    if name in ("research_commons_lookup","research_commons_backfill"):
        from .research_commons import ResearchCommons
        r=ResearchCommons(k)
        return (r.lookup if name=="research_commons_lookup" else r.backfill)(actor=role,**a)
    if name=="methodology_selection_status":
        from .methodology_selection import MethodologySelection
        return MethodologySelection(k).status(actor=role,**a)
    if name in ("methodology_trial_run","methodology_trial_inspect"):
        from .methodology_trial import MethodologyTrial
        m=MethodologyTrial(k)
        return (m.run if name=="methodology_trial_run" else m.inspect)(actor=role,**a)
    if name=="novelty_enable":
        from .novelty import Novelty
        return Novelty(k).enable(role)
    if name=="capital_preservation_plan":
        from .capital_preservation import CapitalPreservation
        return CapitalPreservation(k).plan(actor=role,**a)
    if name=="intelligence_balance":
        from .intelligence_balance import report
        return report(k,role)
    if name in ("solvency_configure","solvency_inspect"):
        from .intelligence_solvency import IntelligenceSolvency
        s=IntelligenceSolvency(k)
        return (s.configure if name=="solvency_configure" else s.inspect)(actor=role,**a)
    if name=="witness_enable":
        from .execution_witness import ExecutionWitness
        return ExecutionWitness(k).enable(**a,actor=role)
    if name in ("incident_research_tick","incident_research_inventory"):
        from .incident_research import IncidentResearch
        x=IncidentResearch(k)
        return (x.tick if name=="incident_research_tick" else x.inventory)(actor=role,**a)
    if name in ("circuit_trip","circuit_status"):
        from .circuit_breaker import CircuitBreaker
        c=CircuitBreaker(k)
        return (c.trip if name=="circuit_trip" else c.status)(actor=role,**a)
    if name=="execution_trace":
        from .execution_trace import trace
        return trace(k,actor=role,**a)
    if name=="institutional_index":
        from .institutional_index import report
        return report(k,role)
    if name=="cost_bind":
        from .cost_reconciliation import CostReconciliation
        return CostReconciliation(k).bind(**a,actor=role)
    if name in ("workspace_budget_configure","workspace_budget_status"):
        from .workspace_budget import WorkspaceBudget
        w=WorkspaceBudget(k)
        return (w.configure if name=="workspace_budget_configure" else w.status)(actor=role,**a)
    if name=="adapter_bind":
        from .adapter_gateway import AdapterGateway
        return AdapterGateway(k).bind(**a,actor=role)
    if name=="effect_enforce":
        from .effect_policy import EffectPolicy
        return EffectPolicy(k).enable(**a,actor=role)
    if name=="allocation_trial_report":
        from .allocation_trial import AllocationTrial
        return AllocationTrial(k).report(role)
    if name=="predictor_selection_status":
        from .predictor_qualification import PredictorQualification
        return PredictorQualification(k).status(actor=role,**a)
    if name in ("research_prediction_freeze","research_prediction_score","research_prediction_report"):
        from .research_predictor import ResearchPredictor
        p=ResearchPredictor(k)
        return {"research_prediction_freeze":p.freeze,"research_prediction_score":p.score,"research_prediction_report":p.report}[name](actor=role,**a)
    if name in ("research_forecast_freeze","research_forecast_score"):
        from .research_calibration import ResearchCalibration
        c=ResearchCalibration(k)
        return (c.freeze if name=="research_forecast_freeze" else c.score)(actor=role,**a)
    if name in ("methodology_allocate","methodology_allocation_observe"):
        from .methodology_allocation import MethodologyAllocation
        m=MethodologyAllocation(k)
        return (m.plan if name=="methodology_allocate" else m.observe)(actor=role,**a)
    if name=="methodology_yield":
        from .methodology_yield import report
        return report(k,role)
    if name=="capital_yield":
        from .capital_yield import report
        return report(k,role)
    if name in ("requalification_configure","requalification_tick"):
        from .requalification_scheduler import RequalificationScheduler
        s=RequalificationScheduler(k)
        return (s.configure if name=="requalification_configure" else s.tick)(actor=role,**a)
    if name=="information_value":
        from .information_value import evaluate
        return evaluate(**a)
    if name=="flywheel_sweep":
        from .flywheel import Flywheel
        return Flywheel(k).sweep(actor=role,**a)
    if name=="research_returns":
        from .research_returns import report
        return report(k,role)
    if name=="promotion_inspect":
        from .promotion_gate import PromotionGate
        return PromotionGate(k).inspect(**a,actor=role)
    if name=="knowledge_hygiene":
        from .knowledge_hygiene import inspect
        return inspect(k,role)
    if name.startswith("opportunity_"):
        from .research_opportunity import discover,plan
        return (discover if name=="opportunity_discover" else plan)(k,actor=role,**a)
    if name in ("asset_manifest","asset_manifest_verify"):
        from .asset_manifest import manifest,verify
        return (manifest if name=="asset_manifest" else verify)(k,actor=role,**a)
    if name=="maturity_report":
        from .maturity import maturity
        return maturity(k,role)
    if name=="institutional_replay":
        from .institutional_replay import replay
        return replay(k,actor=role,**a)
    if name=="disagreement_analyze":
        from .disagreement import analyze
        return analyze(**a)
    if name=="dependency_impact":
        from .dependency_intelligence import impact
        return impact(k,actor=role,**a)
    if name=="research_allocate":
        from .research_portfolio import allocate
        return allocate(**a)
    if name in ("research_runner_tick","research_quarantine"):
        from .research_runner import ResearchRunner
        r=ResearchRunner(k)
        return (r.tick if name=="research_runner_tick" else r.quarantine)(**a,actor=role)
    if name in ("research_consume","research_inbox"):
        from .research_consumer import ResearchConsumer
        o=ResearchConsumer(k)
        return (o.consume if name=="research_consume" else o.inventory)(**a,actor=role)
    if name in ("research_admission_configure","research_admission_status"):
        from .research_admission import ResearchAdmission
        o=ResearchAdmission(k)
        return (o.configure if name=="research_admission_configure" else o.status)(**a,actor=role)
    if name.startswith("research_event_"):
        from .research_outbox import ResearchOutbox
        o=ResearchOutbox(k)
        return {"research_event_claim":o.claim,"research_event_ack":o.ack,"research_event_status":o.status}[name](**a,actor=role)
    if name=="mutation_inspect":
        from .mutation_lab import MutationLab
        return MutationLab(k).inspect(**a,actor=role)
    if name=="cache_execute":
        from .cognitive_cache import CognitiveCache
        return CognitiveCache(k).execute(**a,actor=role)
    if name=="antibody_inspect":
        from .antibody import Antibody
        return Antibody(k).inspect(**a,actor=role)
    if name=="linker_inspect":
        from .linker import Linker
        return Linker(k).inspect(**a,actor=role)
    if name=="assurance_report":
        from .assurance_report import report
        return report(k,role)
    if name=="succession_inspect":
        from .succession import Succession
        return Succession(k).inspect(**a,actor=role)
    if name=="reuse_inspect":
        from .reuse import Reuse
        return Reuse(k).inspect(**a,actor=role)
    if name.startswith("operational_"):
        from .operational_intelligence import OperationalIntelligence,simulate_queue
        if name=="operational_simulate":return simulate_queue(**a)
        o=OperationalIntelligence(k)
        return {"operational_snapshot":o.snapshot,"operational_compare":o.compare,"operational_capacity":o.capacity}[name](**a,actor=role)
    if name.startswith("causal_"):
        from .causal import Causal
        c=Causal(k)
        return {"causal_propose":c.propose,"causal_observe":c.observe,"causal_inspect":c.inspect}[name](**a,actor=role)
    if name=="effect_inventory":
        from .handoff import Handoff
        return Handoff(k).inventory(role)
    if name.startswith("capital_"):
        from .capital import Capital
        c=Capital(k)
        return {"capital_register":c.register,"capital_freeze":c.freeze,"capital_settle":c.settle,"capital_inspect":c.inspect,"capital_quarantine":c.quarantine}[name](**a,actor=role)
    if name=="meta_inventory":
        from .meta_science import MetaScience
        return MetaScience(k).inventory(role)
    if name=="frontier_inventory":
        from .frontier import Frontier
        return Frontier(k).inventory(role)
    if name=="gepa_run":
        from .gepa_runtime import GEPAResearch
        return GEPAResearch(k).run(**a,actor=role)
    if name=="treasury_export":
        from .portability import Portability
        return Portability(k).export(**a,actor=role)
    if name=="research_compare":
        from .research_economics import ResearchEconomics
        return ResearchEconomics(k).compare(**a,actor=role)
    if name.startswith("treasury_"):
        from .treasury import Treasury
        t=Treasury(k)
        return {"treasury_inventory":t.inventory,"treasury_recall":t.recall,"treasury_revoke":t.revoke}[name](**a,actor=role)
    if name.startswith("institution_"):
        from .institution import Institution
        i=Institution(k)
        return {"institution_configure":i.configure,"institution_tick":i.tick,"institution_snapshot":i.snapshot}[name](**a,actor=role)
    if name.startswith("economy_"):
        from .economy import Economy
        e=Economy(k)
        return {"economy_configure":e.configure,"economy_tick":e.tick,"economy_inventory":e.inventory}[name](**a,actor=role)
    if name.startswith("crm_"):
        from .crm import CRM
        c=CRM(k)
        return {"crm_configure":c.configure,"crm_put":c.put,"crm_tick":c.tick,"crm_inventory":c.inventory}[name](**a,actor=role)
    if name.startswith("campaign_"):
        from .campaign import Campaign
        c=Campaign(k)
        return {"campaign_run":c.run,"campaign_preserve":c.preserve,"campaign_inventory":c.inventory}[name](**a,actor=role)
    if name.startswith("compound_"):
        from .compounding import Compounding
        return getattr(Compounding(k),name[len("compound_"):])(**a,actor=role)
    if name.startswith("adapter_"):
        from .adapter_registry import AdapterRegistry
        return getattr(AdapterRegistry(k),name[len("adapter_"):])(**a,actor=role)
    if name.startswith("governance_"):
        from .governance import Governance
        g=Governance(k)
        return {"token":g.issue(**a,actor=role)} if name=="governance_issue" else g.revoke(**a,actor=role)
    if name=="experiment_run":
        from .experiments import Experiments
        return Experiments(k).run(**a,actor=role)
    if name.startswith("observatory_"):
        from .observatory import Observatory, pareto, source_overlap
        if name=="observatory_pareto": return pareto(**a)
        if name=="observatory_overlap": return source_overlap(**a)
        o=Observatory(k)
        return {"observatory_snapshot":o.snapshot,"observatory_lineage":o.lineage}[name](**a,actor=role)
    if name.startswith("factory_"):
        from .factory import Factory, prioritize
        factory=Factory(k)
        if name=="factory_prioritize": return prioritize(**a)
        return {"factory_genome":factory.genome,"factory_recombine":factory.recombine,"factory_freeze":factory.freeze,"factory_trial":factory.trial}[name](**a,actor=role)
    if name.startswith("meter_"):
        from .meter import Meter
        meter=Meter(k)
        if name=="meter_configure":
            meter.configure(**a,actor=role)
            return meter.status(a["mission"],role)
        return meter.status(**a,actor=role)
    if name=="inference_dispatch":
        from .meter import Meter
        return Meter(k).authorize_dispatch(**a,backend=role)
    if name.startswith("identity_"):
        from .identity import Identities
        i=Identities(k)
        return {"token":i.issue(**a,actor=role)} if name=="identity_issue" else i.revoke(**a,actor=role)
    if name.startswith("lab_"):
        from .lab import Lab
        lab=Lab(k)
        return {"lab_campaign":lab.campaign,"lab_register_skill":lab.register_skill,"lab_recall_skill":lab.recall_skill,"lab_retire_skill":lab.retire_skill,"lab_observe":lab.observe,"lab_calibration":lab.calibration}[name](**a,actor=role)
    if name.startswith("resource_"):
        from .resources import Resources
        r=Resources(k)
        return {"resource_configure":r.configure,"resource_reserve":r.reserve,"resource_settle":r.settle,"resource_status":r.status}[name](**a,actor=role)
    if name.startswith("recovery_"):
        from .recovery import tick, incidents, replay
        return {"recovery_tick":tick,"recovery_incidents":incidents,"recovery_replay":replay}[name](k,**a,actor=role)
    if name.startswith("evolution_"):
        from .evolution import Evolution
        e=Evolution(k)
        return {"evolution_status":e.status,"evolution_propose":e.propose,"evolution_activate":e.activate}[name](**a,actor=role)
    if name.startswith("qualification_"):
        from .qualification import Qualification
        return {"qualification_freeze":Qualification(k).freeze,"qualification_run":Qualification(k).run}[name](**a,actor=role)
    if name.startswith("cortex_"):
        from .cortex import Cortex
        return {"cortex_add":Cortex(k).add,"cortex_status":Cortex(k).status,"cortex_revoke":Cortex(k).revoke}[name](**a,actor=role)
    if name=="submit_mission": return k.submit(a["spec"],a["idempotency_key"],role)
    if name=="list_missions": return k.missions()
    if name=="claim_task": return k.claim(role,role,a.get("seconds",300),a.get("local_inference",False))
    if name=="renew_lease": return k.renew(a["mission"],a["task"],a["lease"],role,a.get("seconds",300))
    if name=="complete_task": return k.finish(a["mission"],a["task"],a["lease"],role,a["success"],a["evidence"],a["summary"])
    if name=="recall_memory": return k.recall(a["query"],a.get("as_of"),a.get("known_at"))
    if name=="decide_task": k.decide(a["mission"],a["task"],a["spec_hash"],a["allow"],role); return {"ok":True}
    if name=="verify_result": return k.verify_result(a["mission"],a["task"],a["result_hash"],a["accept"],a["source"],a["observation"],role)
    if name=="reconcile_uncertain": return k.reconcile_uncertain(a["mission"],a["task"],a["spec_hash"],a["occurred"],a["source"],a["observation"],role)
    if name=="rank_models":
        if not isinstance(a["models"],list) or len(a["models"])>100 or not isinstance(a["required"],list): raise ValueError("invalid registry")
        models=[Model(**{**m,"capabilities":frozenset(m["capabilities"])}) for m in a["models"]]
        return rank_models(models,a["required"],a["sensitivity"],a["tokens"],a["max_cents"],a["max_ms"])
    if name=="record_fact": return k.remember(a["subject"],a["predicate"],a["value"],a["source"],role,a.get("valid_from"))
    if name=="verify_audit": return k.audit()
    if name=="list_events": return k.events()
    if name=="evaluate_candidate": return compare(**a)
    raise Missing("unknown tool")

def rpc(k,role,msg):
    if not isinstance(msg,dict) or msg.get("jsonrpc")!="2.0" or not isinstance(msg.get("method"),str): return {"jsonrpc":"2.0","id":None,"error":{"code":-32600,"message":"Invalid Request"}}
    mid=msg.get("id"); method=msg["method"]; p=msg.get("params",{})
    if "id" not in msg: return None
    def result(data): return {"jsonrpc":"2.0","id":mid,"result":data}
    def error(code,message): return {"jsonrpc":"2.0","id":mid,"error":{"code":code,"message":message}}
    if not isinstance(p,dict): return error(-32602,"invalid params")
    if method=="initialize":
        offered=p.get("protocolVersion"); ver=offered if offered in ("2025-03-26","2025-06-18","2025-11-25") else "2025-06-18"
        return result({"protocolVersion":ver,"capabilities":{"tools":{}},"serverInfo":{"name":"atlas-control-plane","version":"0.4.0"}})
    if method=="ping": return result({})
    if method=="tools/list": return result({"tools":[tool_schema(n) for n in SCHEMAS if allowed(n,role)]})
    if method=="tools/call":
        try: value=dispatch(k,role,p.get("name"),p.get("arguments",{})); return result({"content":[{"type":"text","text":canonical(value)}]})
        except (ValueError,TypeError,KeyError) as e: return result({"content":[{"type":"text","text":str(e)}],"isError":True})
    return error(-32601,"method not found")

def openapi():
    paths={}
    for n in SCHEMAS:
        if n in OP_ONLY and not n.startswith(("recovery_","evolution_")) and n not in {"submit_mission","list_missions","recall_memory","verify_result","cortex_add","cortex_status","cortex_revoke","qualification_freeze","qualification_run"}: continue
        s=tool_schema(n)
        paths["/v1/"+n]={"post":{"operationId":n,"description":s["description"],"requestBody":{"required":True,"content":{"application/json":{"schema":s["inputSchema"]}}},"responses":{"200":{"description":"Tool result"},"400":{"description":"Invalid arguments"},"403":{"description":"Forbidden"},"409":{"description":"Conflict"}}}}
    return {"openapi":"3.0.3","info":{"title":"ATLAS","version":"0.4.0"},"security":[{"bearerAuth":[]}],"components":{"securitySchemes":{"bearerAuth":{"type":"http","scheme":"bearer"}}},"paths":paths}

def serve(k,tokens,host,port):
    if len(set(tokens.values()))!=len(ROLES) or set(tokens)!=set(ROLES) or any(len(v)<32 for v in tokens.values()): raise ValueError("separate >=32-character tokens required")
    class Handler(BaseHTTPRequestHandler):
        server_version="ATLAS/0.4"
        def log_message(self,*args): pass # do not log secrets or request data
        def role(self):
            self.workload_token=None
            self.governance_token=None
            auth=self.headers.get("Authorization","")
            if not auth.startswith("Bearer "): return None
            candidate=auth[7:]
            if candidate.startswith("atlas_g_"):
                from .governance import Governance
                try: Governance(k).authenticate(candidate)
                except Forbidden: return None
                self.governance_token=candidate
                return "governance"
            if candidate.startswith("atlas_w_"):
                from .identity import Identities
                try: scope=Identities(k).authenticate(candidate)
                except Forbidden: return None
                self.workload_token=candidate
                return scope["backend"]
            return next((r for r,t in tokens.items() if hmac.compare_digest(candidate.encode(),t.encode())),None)
        def reply(self,status,value=None,ctype="application/json"):
            body=canonical(value).encode() if ctype=="application/json" and status!=202 else (value.encode() if value is not None else b"")
            self.send_response(status); self.send_header("Content-Type",ctype); self.send_header("Content-Length",str(len(body))); self.send_header("Cache-Control","no-store"); self.send_header("X-Content-Type-Options","nosniff"); self.send_header("X-Frame-Options","DENY"); self.send_header("Referrer-Policy","no-referrer"); self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"); self.end_headers(); self.wfile.write(body)
        def valid_origin(self):
            origin=self.headers.get("Origin")
            return not origin or origin in (f"http://127.0.0.1:{self.server.server_port}",f"http://localhost:{self.server.server_port}")
        def do_GET(self):
            if not self.valid_origin(): return self.reply(403,{"error":"origin denied"})
            path=urlsplit(self.path).path
            if path=="/": return self.reply(200,Path(__file__).with_name("console.html").read_text(),"text/html; charset=utf-8")
            if path=="/health": return self.reply(200,{"ok":True,"mode":"single-workspace prototype"})
            if path=="/openapi.json": return self.reply(200,openapi())
            if path=="/mcp": return self.reply(405,{"error":"POST JSON-RPC only"})
            return self.reply(404,{"error":"not found"})
        def do_POST(self):
            if not self.valid_origin(): return self.reply(403,{"error":"origin denied"})
            role=self.role()
            if not role: return self.reply(401,{"error":"bearer token required"})
            try:
                if self.headers.get("Transfer-Encoding"): raise ValueError("transfer encoding unsupported")
                n=int(self.headers.get("Content-Length","0"))
                if not 0<n<=1048576: raise ValueError("request must be 1–1048576 bytes")
                if self.headers.get("Content-Type","").split(";")[0].strip()!="application/json": raise ValueError("JSON required")
                msg=json.loads(self.rfile.read(n),parse_constant=lambda s: (_ for _ in ()).throw(ValueError("nonfinite JSON")))
                path=urlsplit(self.path).path
                if self.governance_token:
                    from .governance import Governance
                    if not path.startswith("/governance/"): return self.reply(403,{"error":"governance endpoint only"})
                    return self.reply(200,Governance(k).dispatch(self.governance_token,path[len("/governance/"):],msg))
                if self.workload_token:
                    from .identity import Identities
                    identities=Identities(k)
                    if path=="/mcp":
                        if isinstance(msg,dict) and msg.get("method")=="tools/call" and "id" in msg:
                            try:
                                p=msg.get("params",{}); value=identities.dispatch(self.workload_token,p.get("name"),p.get("arguments",{})); answer={"jsonrpc":"2.0","id":msg["id"],"result":{"content":[{"type":"text","text":canonical(value)}]}}
                            except (ValueError,TypeError,KeyError) as e: answer={"jsonrpc":"2.0","id":msg["id"],"result":{"content":[{"type":"text","text":str(e)}],"isError":True}}
                        elif isinstance(msg,dict) and msg.get("method") in ("initialize","ping","tools/list","notifications/initialized"): answer=rpc(k,role,msg)
                        else: return self.reply(400,{"error":"unsupported scoped RPC"})
                        return self.reply(200,answer) if answer is not None else self.reply(202)
                    if not path.startswith("/v1/"): return self.reply(404,{"error":"not found"})
                    return self.reply(200,identities.dispatch(self.workload_token,path[4:],msg))
                if path=="/mcp":
                    answer=rpc(k,role,msg); return self.reply(200,answer) if answer is not None else self.reply(202)
                if not path.startswith("/v1/"): return self.reply(404,{"error":"not found"})
                return self.reply(200,dispatch(k,role,path[4:],msg))
            except Forbidden as e: self.reply(403,{"error":str(e)})
            except Missing as e: self.reply(404,{"error":str(e)})
            except Conflict as e: self.reply(409,{"error":str(e)})
            except (ValueError,TypeError,KeyError,UnicodeError) as e: self.reply(400,{"error":str(e)})
            except Exception: self.reply(500,{"error":"internal error"})
    class Server(ThreadingHTTPServer):
        def get_request(self):
            sock,addr=super().get_request(); sock.settimeout(15); return sock,addr
    return Server((host,port),Handler)

def main():
    p=argparse.ArgumentParser(); p.add_argument("--db",default="state/atlas.db"); p.add_argument("--port",type=int,default=8765); p.add_argument("--tokens",default="state/tokens.json"); p.add_argument("--init-tokens",action="store_true"); args=p.parse_args()
    os.umask(0o077); path=Path(args.tokens)
    if args.init_tokens:
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("x") as f: json.dump({r:secrets.token_urlsafe(32) for r in ROLES},f,indent=2)
        print(f"Created {path}; keep private."); return
    if path.stat().st_mode & 0o077: raise SystemExit("token file must be private (chmod 600)")
    tokens=json.loads(path.read_text()); server=serve(Kernel(args.db),tokens,"127.0.0.1",args.port)
    print(f"ATLAS console: http://127.0.0.1:{args.port} (loopback only)",flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__=="__main__": main()
