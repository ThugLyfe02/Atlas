# ATLAS: target system and implementation gates

## Integration decision

Keep the upstream projects as separate processes and package-manager workspaces. Infinitary's verified architecture separates `src/core`, Electron main/preload/renderer, shared protocol, and paired iOS surfaces. Its `IntegrationsService` provides a common integration boundary; `docs/contract.json` is a generated versioned interface, not an invitation to manipulate app stores. Rakazo has API/worker/web clients, Postgres, provider-neutral adapters, dedicated computers and MCP/OpenAPI integrations. The first milestone uses the common tool surface. The next adds pinned, conformance-tested upstream adapter plugins and an independent worker identity per task. Avoid cross-writes to either project's persistence and never silently bypass their approval systems.

## Target architecture

```
Mission Control -> Executive planner -> typed DAG -> policy decision
                                     -> durable task ledger -> Infinitary adapter (worktrees)
                                                            -> Rakazo adapter (persistent bots)
                                     -> evidence receipts -> validation / memory ledger
                                     -> shadow evaluation -> operator promotion / rollback
```

The implemented kernel is a reference single-process transactional coordinator, not the final distributed deployment. It refuses automatic retries of ambiguous effectful tasks. A separately reconciled outcome does not automatically unblock dependent work; create a new explicitly reviewed mission when continuation is appropriate.

## Compounding intelligence engines

| Engine | Implementation in v0.1 | Production extension |
|---|---|---|
| Executive mission compiler | Typed DAG, cycle rejection, fixed task-type dispatch | LLM-generated plan with schema validation, capability-specific tool policy, plan cost estimates, dynamic replanning subject to unchanged authority |
| Epistemic intelligence | Hashed, labeled worker-reported receipts | Claim/evidence graph, source independence clustering, contradictory claims, abstention, provenance of derived claims, time decay |
| Temporal memory | Operator-recorded versioned facts, valid and knowledge time | Hybrid retrieval (PostgreSQL/pgvector + full text + ACL-filtered graph), deletion propagation, source visibility, memory consolidation with review |
| Model market | Pure policy-aware ranker with conservative Wilson confidence | Per-task model eval, provider registry, queue fairness, budget reservations, live reliability measurements, cost/quality/latency Pareto frontier, privacy-aware fallback |
| Counterfactual lab | Paired evaluation on provided scores, deterministic bootstrap | Replay frozen cases against old/new prompts, tools and models; holdout management, evaluator provenance, slice-level intervals, canary and rollback |
| Regression firewall | No unsafe candidate cases, no material per-case score regression, positive lower bound; no deployment | Independent CI gate using immutable eval manifest and signed results, permission boundary tests, red-team cases, sequential testing and multiple-comparison controls |
| Causal failure observatory | Durable event trail, status transitions and lease expiry evidence | OpenTelemetry trace DAG, action/evidence linkage, root-cause hypotheses tested by replay, separate correlation from causation |
| Governed self-improvement | Advisory reports only | Propose new skills/prompts in versioned repo; evaluate offline, isolate worktrees, require human approval, canary with rollback; no self-modification of policies/evaluator/approval authority |

## Additional components worth adopting, subject to licensing and compatibility review

- PostgreSQL and pgvector for durable tenant-scoped memory; explicit RLS and role separation. Keep object artifacts in an encrypted private object store (e.g. S3-compatible storage). Consider a dedicated graph store only if measured traversal workloads demand it.
- A durable workflow runtime (e.g. Temporal) once distributed scheduling and recovery exceed SQLite's operating envelope. Use transactional outbox/inbox, effect-level idempotency keys, leases, fencing, compensation and external reconciliation. Workflow engines do not themselves provide exactly-once external effects.
- A provider-neutral inference gateway (e.g. a vetted LiteLLM deployment or purpose-built gateway) plus a local inference runtime such as vLLM or llama.cpp. Contractually verify provider-specific retention terms per account, model, feature and endpoint; disallow unverified egress. API flags alone do not create ZDR.
- OpenTelemetry with redaction by default; policy-as-code with OPA or Cedar, immutable policy version snapshots, short-lived capability tokens and workload identity. Use egress proxies and per-task isolation; avoid mounting host Docker socket inside untrusted agent containers.
- A controlled evaluation harness and adversarial corpus. Do not allow agents to change the hidden evaluator, approval mechanism, data-access classification, budget controls, or safety regression criteria.

## Example: one mission, two runtimes

User asks to build a secure feature for a repository. The executive creates a research task (Rakazo), threat model (separate research task), implementation plan (operator review), worktree patch (Infinitary), and independent review (dedicated reviewer identity in production). Only an explicit, target-bound merge authorization permits a merge, and the upstream forge controls remain in force. Store artifact digests and actual test reports, with traceable source timestamps and evaluator identities. Release work cannot automatically learn authority from previously granted approvals. Success is a delivered, independently verified artifact rather than a confident agent response.

## Promotion gates

1. **Integration:** clean checkout of pinned commits; reproduce each upstream's test/build without real sign-ins or credentials; confirm actual MCP transport/auth flows, roles, client behavior and tool schemas; test both real runtimes on one non-sensitive mission. Verify deny/expired/replay cases. Until this gate, no claim of live integration.
2. **Security:** authenticated per-agent identity, tenant-level isolation, KMS-backed encryption, per-resource grants, deny-by-default egress, scoped secret broker, injection handling, signed audit checkpoints, retention/deletion and recovery drills. Threat-model connector responses and compromised workers; a model cannot decide its own authority.
3. **Reliability:** establish external effect identity and idempotency; simulate crash at every boundary (before, during, after provider effects); reconcile against external state. Prove queue fairness, concurrency, restart recovery and rate limits. Migrate to production persistence with rollback-safe migrations.
4. **Intelligence:** freeze independent evaluation dataset and provenance; compare baselines on quality, evidence accuracy, abstention, latency, cost and policy violations. Use meaningful per-domain slices and adequate statistical power. Never advertise superiority without measurements.
5. **Operations:** observe token usage/cost and queue backlogs, create explicit budgets and quotas, rehearse restore and rollback, document on-call playbooks and signed release procedures. No automatic promotion or self-granted autonomy.

## Differentiated product experiences

- Decision Inbox: exact proposed effect, target, evidence, risk, dependencies and alternatives; one operator action, not approval fatigue.
- Mission Graph: live ownership, dependencies, deadlines, stale leases, artifacts and blocker propagation.
- Organization Memory: source-backed decisions with as-of queries, contradictions and explicit retractions.
- Intelligence Lab: side-by-side runs across models, skill versions and workflows, with uncertainty and cost information.
- Opportunity Radar: user-configured private monitoring workflows that surface evidence and recommend action without unauthorized sends or transactions.
- Skill Forge: reusable signed runbooks compiled into permission-scoped task templates; offline regression tests and staged rollout.
