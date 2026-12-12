# ATLAS — sovereign intelligence control plane

**Version 0.4.0 | 2026-12-12 | runnable single-workspace prototype**

ATLAS is designed to connect the engineering-oriented Infinitary and persistent agent-oriented Rakazo through a neutral, durable mission ledger. The source trees are **not included**: actual `git clone` attempts for both failed with DNS resolution errors in the build environment. Their public repository documentation and selected source manifests were inspected through the GitHub connector. `upstreams.reviewed.json` records candidate commit IDs returned by the connector, not certified releases. No remote repositories were changed or created.

## Run locally (no third-party Python packages)

Requires Python 3.11+ and Git for the optional upstream bootstrap. Tested on Python 3.13.5. The local server is intentionally loopback-only; this prototype is for synthetic or non-sensitive data in a single trusted workspace.

```sh
python -m unittest discover -s tests -v
python -m scripts.demo
python -m atlas.interface --init-tokens
python -m atlas.interface
```

Open `http://127.0.0.1:8765`. Use the `operator` value from `state/tokens.json` in the operator token field. The three tokens are different and created with restrictive permissions on Unix. Keep them private. The UI supports typed mission submission, exact task approval/denial, evidence inspection, memory search and hash-chain verification. It is not a full replacement for either upstream UI. Mission submission is manual; the prototype does not use an LLM to plan work.

The deterministic demo uses an isolated temporary database and synthetic receipts only. It does not create any real changes, invoke providers, or persist data into the console's database.

## Retrieve upstreams without merging their histories

After reviewing the commit candidates, run from this directory on a networked machine:

```sh
INFINITARY_REF=2a5ca49550e1c21d686de67065d122880bc5edd8 \
RAKAZO_REF=1f917c190681dc821b85b8300538c7d80ee50f06 \
bash scripts/clone_upstreams.sh
```

Review the checked-out commits, notices, release/signature provenance, dependency lockfiles, generated binaries and package installation scripts. The bootstrap does not install or execute either project. It records checked-out commit hashes in `upstreams.lock` only after both succeed. Pin a release or reviewed commit, not a moving branch. Infinitary and Rakazo use different pnpm versions; use independent package-manager workspaces and their documented Node versions, not one shared lockfile. This environment had Node 22.16, no pnpm, and no Docker executable, so building those upstreams was not possible even after inspecting manifests. Use upstream instructions at the chosen commits. Retain upstream licenses and NOTICE/third-party attribution if redistributing their code. No upstream code is copied into ATLAS.

## Connect the workers

See `integrations/worker-runbook.md`. Both repositories advertise MCP integrations; Rakazo also supports OpenAPI sources. ATLAS provides basic authenticated JSON-RPC tools at `/mcp`, and an OpenAPI discovery document at `/openapi.json`. These are proposed integration paths; neither real app has been connected or tested here. Use separate backend bearer tokens. All clients share this one workspace: there is no tenant isolation. In v0.2, mission submission, global mission listing and memory recall are operator-only over the HTTP/MCP interface; workers receive their claimed tasks and dependency results. The operator token must never be given to an agent. A private TLS bridge may be needed for Rakazo containers; its configuration is not included. No external URL is fetched or command executed by ATLAS. Upstream runtime must independently enforce tool permissions, sandboxing, budget, and egress restrictions. Do not interpret a task's declared effect as an external enforcement mechanism.

## Implemented modules

| File | Function |
|---|---|
| `atlas/core.py` | SQLite WAL durable mission DAG, stable idempotency, deterministic backend selection, exact-hash operator gates, atomic claims, hashed fencing leases, bounded read retries, ambiguous-effect stop/reconcile, evidence receipts, bitemporal fact retrieval, hash-linked event journal |
| `atlas/interface.py` | Loopback JSON API, role-scoped MCP tools, basic HTTP MCP handler, OpenAPI discovery, token initialization |
| `atlas/console.html` | Local mission control, approval and denial, evidence inspection, memory query and audit verification |
| `atlas/routing.py` | Advisory deterministic model ranking by allowed data handling, capabilities, context, estimated latency/cost, conservative empirical confidence |
| `atlas/evaluation.py` | Paired-score bootstrap regression check against case-ID manifest, hard candidate safety gate, no auto-deploy |
| `scripts/clone_upstreams.sh` | Fetch and detach two independent source checkouts at explicit revisions |
| `scripts/demo.py` | Offline synthetic cross-backend demonstration |
| `tests/test_kernel.py` | Offline tests (including live loopback HTTP requests) |

## API example (operator)

```sh
# Set OPERATOR_TOKEN locally without committing it or passing it to a bot.
# Example: read it with your own local secret management tool.
curl -sS http://127.0.0.1:8765/v1/submit_mission \
  -H "Authorization: Bearer $OPERATOR_TOKEN" \
  -H 'Content-Type: application/json' \
  --data '{"idempotency_key":"research-001","spec":{"goal":"Research an architecture","tasks":[{"id":"r","title":"Research","instruction":"Read sources and document uncertainty","kind":"research","effect":"read"}]}}'
```

Worker tools: `claim_task`, `renew_lease`, `complete_task`; operator-only `submit_mission`, `list_missions`, `recall_memory`, `verify_result`, `decide_task`, `reconcile_uncertain`, `record_fact`, `verify_audit`, `list_events`, `rank_models`, `evaluate_candidate`. Claiming and completion are restricted to backend identities. A successful task must provide evidence receipts, which remain worker-reported until independently corroborated. Bitemporal records represent one current value per subject/predicate, with past validity and knowledge-time queries; they are not a full graph database. Audit verification checks the event hash chain, not the integrity of every materialized row, and an attacker with full storage access can rewrite the chain. Production needs independent signed checkpoints.

## Production safety boundary

This is not production-ready, not a full merged product, and not ZDR-certified. Data is stored in plaintext SQLite, protected only by local OS permissions when launched with the CLI. No encryption at rest, KMS, RBAC per user, remote provider invocation, durable external outbox, per-worker isolation, distributed coordination, rate limiter, real budget reservation, automatic plan creation, SDK conformance suite, independent evaluator, or external connector enforcement is included. Lease fencing rejects stale completion locally; it cannot prevent an already-running upstream operation from finishing. The model routing and evaluation APIs are advisory and rely on operator-supplied observations and attestations. Do not send sensitive or regulated data to this prototype. See `docs/ARCHITECTURE.md` for the hardening and product roadmap.

## v0.2 — evidence gates and local inference

Set `verify: true` on a task to require review of the exact result hash before downstream work is admitted. Rejection blocks descendants; acceptance records an operator attestation and releases dependencies. This is not automated independent verification. Existing plans without the flag retain v0.1 semantics and idempotency.

A read-only research task can opt in to the loopback inference worker with `local_inference: true` and `verify: true`. The normal claim path excludes these tasks. Start a trusted, locally configured OpenAI-compatible model server first; model weights and server are not bundled. The worker makes a real HTTP inference request, never executes tool calls, refuses redirects, disables HTTP proxies, and accepts only explicit IPv4 loopback endpoints. A loopback service may itself forward requests externally, so this does not establish ZDR; inspect and constrain the model server separately.

Submit this plan from the console (operator credential):

```json
{"goal":"Review supplied architecture","tasks":[{"id":"analysis","title":"Analyze","instruction":"Identify tradeoffs in a durable SQLite mission ledger.","kind":"research","effect":"read","verify":true,"local_inference":true}]}
```

Provision a private file containing **only** the Rakazo worker bearer token, with no operator or Infinitary token. Use a separate OS identity where possible. Execute one claim and inference cycle:

```sh
python -m atlas.local_worker --model YOUR_INSTALLED_MODEL --model-base http://127.0.0.1:11434/v1 --worker-token-file /path/to/private/worker-token
```

The worker is a standalone adapter, not the Rakazo runtime. It currently shares the Rakazo backend credential; the opt-in flag partitions the queue but is not a distinct cryptographic identity. Run it under trusted operator control. Review the result in Mission Control and provide an independent source and observation before accepting it. Inference responses are worker-reported, not source corroboration. No real model was installed or invoked during verification; a controlled HTTP fixture exercised the actual adapter. Socket timeouts are not hard end-to-end deadlines.

CI configuration is included but has not run on GitHub. Local regression results are in `tests/verification.txt`.

## v0.3 — CORTEX, attempt budgets and frozen qualification

All prior APIs remain supported. New operator-only REST/MCP methods:

- `cortex_add`: `{claim, source, parents: [], ttl_seconds}` returns the content-addressed node ID. Parent nodes must exist and be usable; TTL is 1–31,536,000 seconds. Nodes are operator-attested, not independently verified. Revocations cannot be undone. New evidence must receive a new ID.
- `cortex_status`: `{node}` returns transitive blockers and the stored claim.
- `cortex_revoke`: `{node, reason}` records a revocation, returns descendants, and reconciles active tasks atomically.
- `qualification_freeze`: `{cases: [{id, input, expected, critical}, ...]}` freezes 20–2,000 complete cases by content hash. Expected outputs are canonical JSON values; strings compare exactly.
- `qualification_run`: `{suite, baseline_id, candidate_id, baseline_outputs, candidate_outputs}` scores two complete case-ID-to-output maps against the frozen expected values, stores the report, and returns the report hash. A critical mismatch disqualifies the candidate. No candidate is automatically deployed. Outputs remain operator supplied; this is not independent model execution or holdout certification.

Mission specs may add `attempt_budget` (1–96). Each successful lease claim charges one unit atomically; retries are charged and no refunds are issued. Exhausted queued work is blocked on the next claim attempt. This is a cap on admitted attempts, not token, GPU, dollar or actual resource consumption. Omitted budgets preserve v0.2 behavior.

Tasks may add `evidence_nodes: [node_id, ...]` (up to 32 direct dependencies); transitive task dependencies inherit the union. Invalid evidence blocks admission and completion, fences active leases and prevents verification acceptance. Completed records are historical and their current `evidence_usable` is exposed by `list_missions`. Running or awaiting-review effectful tasks become `uncertain` on invalidation. This cannot cancel work already executing externally or reverse external side effects. Reconciliation runs on control-plane activity, not continuously. The old `record_fact` store is separate; evidence must be explicitly registered and linked to obtain these guarantees.

Example (operator API; replace token and node with actual values):

```bash
curl -s http://127.0.0.1:8765/v1/cortex_add \
  -H "Authorization: Bearer $ATLAS_OPERATOR_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"claim":"Reviewed requirement","source":"internal requirement v1","parents":[],"ttl_seconds":3600}'
```

Use the returned `id` as an evidence node in a mission task. To inspect or revoke it, use `cortex_status` or `cortex_revoke`. New tools are API/MCP accessible; the existing HTML console has not been extended to edit evidence or qualification suites.

Verification: 41 local unittest cases passed; the existing synthetic mission demo completed with a valid journal. Remote CI, live upstream integration and real model inference remain unverified. No third-party Python dependencies were added. GitHub DNS remains unavailable in the build environment. Plaintext SQLite and backend-wide worker credentials remain prototype limitations.

## v0.4 — ANTIBODY, LAZARUS and bounded evolution

This release preserves the prior APIs and adds an executable recovery-policy lifecycle. A separate, trusted local process can reconcile abandoned leases even when no worker is claiming work:

```sh
python -m atlas.recovery --db state/atlas.db --interval 5 --ticks 120
```

Run under the same trusted operator OS boundary as the control plane; direct database access bypasses HTTP authentication. This command performs at most 120 ticks and does not install a service, restart providers, or execute external actions. Each tick transactionally reconciles work and projects up to 1,000 journal events into durable incidents. A cursor makes projection idempotent across restarts and concurrent invocations. Incremental hash-chain checks validate the newly scanned segment, not previously scanned history; use `verify_audit` for a full chain check. No independent signed anchor exists. Recovery stops on an integrity exception. The console's Recovery observatory exposes current policy and incidents and allows a manual tick.

Operator-only API/MCP methods (same authenticated JSON POST convention as above):

| Method | Arguments / behavior |
|---|---|
| `recovery_tick` | `{}`; reconcile and project incidents |
| `recovery_incidents` | `{}`; latest 100 incidents, excluding raw task instructions and outputs |
| `recovery_replay` | `{policy: {read_retry_limit: 2, retry_with_invalid_evidence: false}}`; re-execute recent recorded lease decisions, never tasks |
| `evolution_status` | `{}`; current policy ID, generation and body |
| `evolution_propose` | `{policy: {read_retry_limit: 2, retry_with_invalid_evidence: false}}`; execute fixed 48-case safety qualification and persist candidate |
| `evolution_activate` | `{candidate: "<policy_hash>", expected_generation: 0, reason: "operator review"}`; compare-and-swap activation; rollback uses the previous qualified ID and current generation |

The immutable retry bounds are 1–3 total attempts before an expired read lease fails; this policy controls expiry only, not explicit worker failure. Invalid evidence prevents read retry, and every ambiguous effectful lease remains uncertain. Mission budgets still apply independently when retry work is claimed. Policies are declarative JSON only; no generated source, executable hooks or authority changes. The operator may propose and qualify a policy, inspect replay results and explicitly activate it. There is no automatic promotion. The qualification executes actual policy logic over 48 enumerated inputs and compares results with safety invariants; it is not independent organizational review or proof of improved outcomes. Historical replay covers up to 100 latest incidents and skips pre-v0.4 lease records lacking input metadata; it estimates decision differences only, not causal or performance improvements. The incident ledger is a foundation for failure-derived regression cases, not yet a general automatic test generator.

Known limits: active policy corruption stops lease recovery rather than silently selecting a fallback; privileged database tampering can rewrite policies and journal; no per-agent identities, distributed recovery, real provider healing, model retraining, automatic code evolution or production deployment. Existing single-workspace limitations remain. The new UI has not been browser-automation tested.

## v0.5 — evidence-driven research and resource accounting

New operator-only REST/MCP tools (same authentication and `/v1/<tool>` dispatch as existing tools):

| Tool | Arguments | Behavior |
|---|---|---|
| `lab_campaign` | none | Executes all three allowed retry policies on 48 fixed cases each and unique observed lease-expiry input classes; verifies the entire journal first, persists a content-addressed report. |
| `lab_register_skill` | `name`, `instructions`, `evidence` (node IDs) | Records an operator-attested reusable instruction bundle. |
| `lab_recall_skill` | `skill` | Returns bundle only while all evidence is usable and skill is not retired. |
| `lab_retire_skill` | `skill` | Monotonic retirement. |
| `lab_observe` | `case`, `model`, `confidence`, `correct`, `source` | Freezes a single operator-reported model/case observation. |
| `lab_calibration` | `model` | Brier score and ten-bin expected calibration error, or null metrics with no data. |
| `resource_configure` | `mission`, `cap` | Sets an immutable integer accounting cap. |
| `resource_reserve` | `mission`, `key`, `amount` | Atomically reserves units; stable idempotency key. |
| `resource_settle` | `reservation`, `actual` | Settles inspected consumption up to reserved amount; releases remainder. |
| `resource_status` | `mission` | Returns cap, held, spent and available. |

Example Python operator harness:

```python
from atlas.core import Kernel
from atlas.lab import Lab
k = Kernel('state/atlas.db')
report = Lab(k).campaign('operator')
print(report['id'], len(report['candidates']))
```

The direct Python API is a trusted local operator interface, not an authentication boundary. The HTTP/MCP interface enforces existing role checks. No candidate is automatically activated. Historical cases are not a holdout, and passing safety invariants does not establish improved task outcomes. Skill recall is operator-mediated, does not automatically inject instructions or grant permissions, and does not independently establish skill competence. Calibration labels are supplied by the operator. Resource units must have a consistent operator-defined meaning; the ledger is not connected to claim admission, provider billing, GPU metering or token limits. Overruns retain their hold and require external reconciliation; no automatic release on crash. SQLite is still single-workspace plaintext storage. Existing backend credentials are unchanged. No upstream apps were installed; GitHub DNS remains unavailable. No remote CI run was performed. All new mechanisms use standard-library Python.

Verification: `python -m unittest discover -s tests -v` (64 tests including all 53 inherited tests). See `tests/verification.txt` for the execution log.
