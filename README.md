# ATLAS | Autonomous Intelligence Institution

> Create better intelligence. Prove that it is better. Preserve what was learned. Build the next generation on that evidence.

ATLAS is a sovereign, evidence-oriented intelligence control plane and research institution. Its goal is to turn independently qualified methods of intelligence creation into durable intellectual capital, while supporting increasingly autonomous internal business operations under finite budgets and independently enforced authority.

**Status:** runnable single-workspace prototype; draft [PR #1](https://github.com/ThugLyfe02/Atlas/pull/1). Not a production deployment, a general autonomous business operator, or a demonstrated self-improving frontier model.

[![Regression](https://github.com/ThugLyfe02/Atlas/actions/workflows/ci.yml/badge.svg?branch=atlas%2Ffoundation)](https://github.com/ThugLyfe02/Atlas/actions/workflows/ci.yml)
[![Source integrity](https://github.com/ThugLyfe02/Atlas/actions/workflows/upstream-integrity.yml/badge.svg?branch=atlas%2Ffoundation)](https://github.com/ThugLyfe02/Atlas/actions/workflows/upstream-integrity.yml)
[![OPA runtime](https://github.com/ThugLyfe02/Atlas/actions/workflows/opa-runtime.yml/badge.svg?branch=atlas%2Ffoundation)](https://github.com/ThugLyfe02/Atlas/actions/workflows/opa-runtime.yml)

## North star

The primary proprietary asset is accumulated, reproducible knowledge of **how to create better intelligence**, including successful methods, negative results, boundaries of applicability, lineage and qualification evidence. Success is measured through held-out effectiveness, critical failures, actual resource expenditure, reusable capabilities, recovery and independently verified objectives—not agent counts or speculative compounding curves. See [scientific acceptance contract](docs/NORTH-STAR.md).

## Architecture

```mermaid
flowchart TD
  CRM[Local CRM objectives] --> ECO[Bounded economic admission]
  LOG[Verified journal] --> INST[Institutional research admission]
  ECO --> K[Durable mission kernel]
  INST --> K
  K --> P[Optional OPA claim deny gate]
  P --> W[Scoped worker leases]
  W --> V[Result verification]
  F[Factory / frozen cohorts] --> C[Local experiments and campaigns]
  C --> T[Treasury nomination / reproduction / release]
  T --> L[Frontier longitudinal checks]
  T --> M[Meta-science ablation]
  L --> Q[Quarantine]
  M --> Q
  T --> I[Qualified intellectual inheritance]
  Q --> I
  E[CORTEX evidence] --> I
  K --> LOG
  I --> O[Operator observatory]
```

Edges describe local control flow or data dependencies, not proof that all upstream services are deployed. Production agents and external evaluators require separate qualification.

## Quick start

Requires Python 3.11+ and Git. The core uses Python standard library modules. Use synthetic/non-sensitive data in a trusted local workspace.

```sh
git clone --branch atlas/foundation https://github.com/ThugLyfe02/Atlas.git
cd Atlas
python3 -m unittest discover -s tests -v
python3 -m scripts.demo
python3 -m atlas.interface --init-tokens
python3 -m atlas.interface
```

Open http://127.0.0.1:8765. Read the operator credential from the private local file `state/tokens.json`; never commit or share it with workers. The demo uses a temporary database, not the console's database. Re-running token initialization on an existing file is intentionally rejected.

## Source infrastructure

Retrieve the 22 separately pinned submodules with `git submodule update --init`. They are not flattened into ATLAS. Review all licenses, dependencies and build scripts before executing upstream code. Source checkout verification is distinct from live integration.

| Repository | Role | Integration boundary |
|---|---|---|
| [Infinitary](https://github.com/infinitary-labs/infinitary-apps) | Engineering workforce | Routing contract; synthetic HTTP tests |
| [Rakazo](https://github.com/elie222/rakazo) | Research and operations | Routing contract; synthetic HTTP tests |
| [OpenHands](https://github.com/OpenHands/software-agent-sdk) | Engineering sandbox | Source pin |
| [GEPA](https://github.com/gepa-ai/gepa) | Evolutionary optimization | Source pin |
| [DSPy](https://github.com/stanfordnlp/dspy) | Program optimization | Source pin |
| [NeMo Gym](https://github.com/NVIDIA-NeMo/Gym) | Training environments | Source pin |
| [Hindsight](https://github.com/hindsightai/hindsight) | Experiential memory | Source pin |
| [Graphiti](https://github.com/getzep/graphiti) | Temporal graph | Source pin |
| [Promptfoo](https://github.com/promptfoo/promptfoo) | Evaluation | Source pin |
| [Lean 4](https://github.com/leanprover/lean4) | Formal proofs | Source pin |
| [OASIS](https://github.com/camel-ai/oasis) | Organizational simulation | Source pin |
| [Temporal](https://github.com/temporalio/temporal) | Durable distributed execution | Source pin |
| [Ray](https://github.com/ray-project/ray) | Distributed compute | Source pin |
| [vLLM](https://github.com/vllm-project/vllm) | Inference | Source pin; local worker uses a generic loopback endpoint |
| [OPA](https://github.com/open-policy-agent/opa) | Policy | Optional actual subprocess claim gate; dedicated runtime CI |
| [in-toto](https://github.com/in-toto/in-toto) | Provenance | Source pin |
| [MLflow](https://github.com/mlflow/mlflow) | Experiments | Source pin |
| [OpenTelemetry Collector](https://github.com/open-telemetry/opentelemetry-collector) | Telemetry | Source pin |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | Interoperability | Optional official SDK stdio bridge; dedicated runtime CI |
| [React Flow](https://github.com/xyflow/xyflow) | Graph UI | Source pin |
| [ECharts](https://github.com/apache/echarts) | Visualization | Source pin |
| [Twenty](https://github.com/twentyhq/twenty) | CRM | Source pin; local CRM is separate |

Twenty is mixed AGPLv3/MIT/commercial with an application exception; use published interfaces and obtain license review. Do not assume every upstream is permissively licensed. The source pins are recorded in the lock manifests and Git tree.

## Optional OPA claim admission

Build the pinned OPA source in its own Go environment:

```sh
git submodule update --init vendor/opa
mkdir -p "$PWD/state"
ATLAS_ROOT="$PWD"
(cd vendor/opa && go build -o "$ATLAS_ROOT/state/opa" .)
export ATLAS_OPA_BINARY="$ATLAS_ROOT/state/opa"
export ATLAS_OPA_POLICY="$ATLAS_ROOT/policies/mission.rego"
python3 -m unittest discover -s tests -p test_opa_runtime.py -v
python3 -m atlas.interface
```

Both environment variables must be set to trusted absolute paths. Missing or invalid configured paths, subprocess errors, timeouts and non-true decisions deny claims. If neither variable is configured, the existing local behavior is preserved. The example policy permits only verified read-only claims for the two backend identities and at most three attempts. It is an extra deny gate, not a replacement for the mission kernel. It is not an OS sandbox and does not gate every external action. The binary and policy must be protected from untrusted modification; deployment integrity and policy lifecycle remain acceptance gates. Dedicated CI builds OPA from the submodule and exercises the actual binary; inspect the workflow result before claiming qualification.

## Implemented module map

| Area | Modules | Behavior |
|---|---|---|
| Mission execution | core, identity, routing, local_worker | SQLite DAGs, fenced leases, scoped identities, local inference |
| Governance | governance, tribunal, adapter_registry, opa_runtime | Role separation, review records, claim policy |
| Scientific research | factory, evaluation, qualification, experiments, campaign, evolution, adaptive | Frozen suites, bounded transformations, paired comparisons, workflow synthesis |
| Intellectual capital | compounding, treasury, frontier, meta_science, cortex | Evidence-linked assets, reproduction, ancestry, requalification, ablation, quarantine |
| Autonomous economy | crm, economy, crm_scheduler, institution, resources, meter | Local opportunity review, bounded research missions and accounting |
| Resilience | continuity, recovery, lab | Local backups, authenticated journal anchors, lease recovery, failure records |
| Experience | interface, console, observatory | Loopback REST/basic MCP, institutional and research dashboards |

## Scientific qualification lifecycle

1. An operator freezes a corpus and runs a bounded deterministic campaign.
2. A proposer credential nominates an eligible candidate, optionally with a previously qualified parent.
3. An evaluator credential executes a separate frozen cohort; exact-input overlap and reused holdouts are rejected.
4. A release credential preserves the reproduced improvement with valid evidence.
5. Frontier runs fresh longitudinal comparisons; MetaScience removes individual transformation steps and compares the results with multiplicity correction.
6. Critical failures quarantine assets; descendant recall and qualification check ancestral validity.

The present experimental language is a small allowlist of deterministic text transforms, not arbitrary executable code or LLM optimization. Shared-host credentials do not prove organizational or physical evaluator independence. Exact duplicate detection does not establish semantic dataset independence. Attempt counts and transformation steps are cost proxies, not provider expenditure.

## Portable intelligence and matched-budget research

The operator API exposes `treasury_export`, which exports a redacted content-addressed program receipt without credentials, raw datasets or evidence bodies. `Portability.replay` verifies against a separately trusted expected digest and the original frozen corpus; replay is not current source validity or permission to deploy.

`research_compare` executes breadth-first and stratified deterministic program search with identical candidate and evaluation-call budgets. It records actual comparisons, consumes the holdout once, and reports transform-step cost proxies, not provider billing or proof of general model improvement.

## Autonomous operations

The local CRM accepts revision-fenced opportunities. Standing CRM, economy and institution policies are disabled until configured. The trusted scheduler can execute deterministic reviews, create bounded read-only research/review missions, and propose investigations from recorded failure classes.

```sh
python3 -m atlas.crm_scheduler --db state/atlas.db --ticks 100 --interval 60
```

Configure policies through authenticated operator API operations first: `crm_configure`, `economy_configure`, `institution_configure`. Real worker execution and result verification are separate steps. The scheduler is bounded, not a deployed always-on service. No live Twenty sync, unsolicited messaging, external spending or autonomous permission expansion is provided.

## Official MCP SDK bridge

The pinned SDK's MCPServer API is used by `atlas.sdk_bridge`. The trusted local launcher supplies a mission-scoped workload token via `ATLAS_WORKLOAD_TOKEN` and an explicit database path. The bridge exposes only claim, renew and complete operations. It is not an operator server, does not listen on the network, and does not execute agent tools. Install the pinned SDK in its own environment with its locked dependencies. Dedicated CI exercises the real SDK client/server stdio transport; check the workflow outcome before claiming qualification. Actual Infinitary/Rakazo application interoperability remains separate.

## API and operator experience

- `GET /health`, `GET /openapi.json`, `GET /`
- `POST /v1/<operation>`: authenticated local operator or worker operations
- `POST /mcp`: basic JSON-RPC MCP surface, not certified SDK interoperability
- `POST /governance/<operation>`: separate governance credentials
- Treasury: `treasury_nominate`, `treasury_reproduce`, `treasury_release` via governance; inventory/recall/revoke via operator API
- Frontier: `frontier_evaluate` via governance; `frontier_inventory` via operator API
- Meta-science: `meta_ablate` via governance; `meta_inventory` via operator API

See [worker runbook](integrations/worker-runbook.md) for backend configuration boundaries. The console displays actual local records, not fabricated operating metrics. The operator is still required to verify ordinary agent task results.

## Verification and production gates

Run all regression tests and the demo. Source-integrity workflows verify all 22 pinned checkouts. OPA runtime workflow is separate. Do not interpret green local tests as production readiness. Remaining gates include isolated evaluators, actual Infinitary/Rakazo execution, official MCP interoperability, live Twenty synchronization, Temporal recovery, provider resource reconciliation, model-driven GEPA/DSPy experiments, NeMo training, memory integration, external provenance, formal proofs, distributed resource isolation, encrypted recovery, and interactive browser qualification.

See [institution](docs/INSTITUTION.md), [autonomous economy](docs/AUTONOMOS.md), [factory](docs/FACTORY.md), [campaign](docs/TRANSCENDENCE.md), and [North Star](docs/NORTH-STAR.md).

## Security and limitations

Loopback only; single trusted workspace, no tenant isolation. Protect credentials and data; this repository is public, so do not commit confidential research, real customer records or secrets. The journal detects inconsistent history but a fully privileged storage attacker can rewrite it without independently held anchors. External tools require separate sandboxing, network restrictions, effect authorization and operational supervision. No production deployment, uncontrolled self-modification, or autonomous acquisition of authority is authorized.

## Historical documentation

The original README is retained verbatim at [docs/HISTORICAL-README.md](docs/HISTORICAL-README.md) for historical traceability; it contains obsolete statements and is not the current operating guide.


## Institutional capital and operational qualification

The latest foundation extends the canonical kernel with [intellectual capital](docs/INSTITUTIONAL-CAPITAL.md), [durable effect handoffs](docs/EFFECT-HANDOFF.md), [causal and semantic assurance](docs/CAUSAL-SEMANTIC.md), [operational intelligence and simulation](docs/OPERATIONAL-INTELLIGENCE.md), [capability compression](docs/CAPABILITY-REUSE.md), and [provider succession](docs/SUCCESSION.md). The [qualification gates](docs/QUALIFICATION-GATES.md) identify the actual executable foundations and the live evidence still required. These research receipts do not grant production authority.

## Qualified component linking

The governance operation `linker_evaluate` composes two or three qualified local programs (within the existing three-step DSL bound), checks ancestry and fresh-cohort exclusions, and tests the composition against every component on a frozen holdout. The operator operation `linker_inspect` revalidates source dependencies. Eligible results can be nominated into Treasury, independently reproduced against every original component with multiplicity correction, and preserved by a separate release principal. No deployment authority is granted. GEPA receipts can also enter Treasury nomination and independent reproduction.

## Counterexample-guided repair

ANTIBODY derives executable regression cases from recorded Frontier failures, reproduces the original failed output, and searches the bounded local DSL for candidates satisfying all extracted regressions. Historical source cohorts are excluded from fresh evaluation; failed search attempts are preserved. Governance operations `antibody_extract` and `antibody_repair` are evaluator-only; `antibody_inspect` is operator-only. Eligible repair evidence may enter separate Treasury nomination, reproduction and release as a newly qualified root with historical repaired-from provenance, never restoring the revoked source. Historical regression and ancestry inputs remain excluded from fresh qualification. No deployment authority is granted.

## Capability conservation and evidence integrity

Treasury nomination accepts an optional `conserve: true` for successor or repair programs. It replays critical historical competencies and extracted critical counterexamples across ancestral sources before fresh reproduction and again at release. A changed corpus or failed regression blocks release. This is opt-in because domain transfer may intentionally change the task contract; historical regressions are not counted as independent statistical evidence. CORTEX checks content hashes, parent edges and expiry projections during evidence validation.

## Dependency-aware computation reuse

The operator-only `cache_execute` runs a qualified local program and memoizes exact inputs against its content-addressed asset lineage and runtime version. Every request rechecks live evidence and ancestor revocation before lookup, including enabled conservation contracts. Cached results are never used for scientific qualification. The engine reports actual avoided transform invocations (step units), not GPU, latency or monetary savings. Cache storage is bounded and intended for non-sensitive local data.

## Regression sensitivity laboratory

Evaluator-only `mutation_audit` executes deterministic deletion, substitution, insertion and adjacent-swap mutants against historical critical competency constraints. It records detected mutants, surviving mutants and counterexample fingerprints. Survivors are not assumed defective or equivalent; the score is raw historical corpus sensitivity, not an estimate of model reliability. Operator-only `mutation_inspect` revalidates evidence and corpus identity. No holdout or deployment authority is granted.

## Mutation-to-regression feedback

`regression_propose` uses a fixed synthetic probe corpus and greedy set cover to find compact behavioral distinctions for surviving program mutations. The reference program supplies proposed outputs, not independent ground truth. A separate release credential must explicitly approve selected probes with valid evidence via `regression_approve`. Approved probes extend historical conservation constraints; stale approval evidence blocks their use and previous mutation audits become stale when their corpus changes. These probes are never counted as independent holdout observations.

## Optional model-proposed GEPA search

Set trusted host environment variables `ATLAS_RESEARCH_MODEL_BASE` (explicit IPv4 loopback OpenAI-compatible HTTP base) and `ATLAS_RESEARCH_MODEL`, then invoke operator `gepa_run` with `model_backed: true`. GEPA sends training/validation traces only to the configured endpoint, accepts only the existing allowlisted DSL, and caps proposal attempts and requested output tokens. No tools, arbitrary code or deployment authority. The runtime test uses a deterministic transport fixture; live model quality and provider billing remain unverified. A durable holdout reservation commits before optimization; inference and candidate search run outside the SQLite write transaction. Settlement checks the reservation, and failed or interrupted reservations are never automatically recycled. Use a dedicated research workspace; live model quality and concurrency throughput are not yet qualified.

## Regression-constrained GEPA

The operator may pass `parent` to `gepa_run`. The qualified parent supplies the actual baseline; inherited critical and approved regression constraints are frozen before search, counted in evaluation budgets, and checked again during settlement. Historical inputs are excluded from new cohorts. A successful parent-bound receipt automatically requires conservation and the same parent in Treasury. This remains a bounded local DSL, not a general model architecture optimizer.

## Durable research delivery

GEPA settlement and failure retirement now atomically emit content-addressed research events into a local transactional outbox. Operator operations `research_event_claim`, `research_event_ack`, and `research_event_status` expose bounded leases, redelivery, stale-fence rejection and idempotent acknowledgments. Delivery is at least once; downstream consumers must deduplicate by event ID and reconcile external effects separately. No external consumer or Temporal deployment is implied.

## Research triage and admission

`research_consume` validates a fenced outbox lease and writes a durable local triage receipt atomically with acknowledgment. `research_inbox` lists receipts. GEPA outcomes and flywheel notices are supported; triage never automatically nominates, releases or dispatches work. Optional immutable workspace evaluation-call admission is configured with `research_admission_configure` (cap, parallel); GEPA reserves the full budget before search and settles actual recorded evaluation calls. Failed reservations retain their full charge; interrupted held reservations require operator investigation and cannot be automatically reused. This is not provider billing or distributed execution.

## Bounded research runner and interrupted-reservation retirement

Run `python -m atlas.research_runner --db state/atlas.db --ticks 100 --limit 20 --interval 5` under a trusted local operator. The runner processes bounded batches and quarantines validation failures with fenced, durable receipts, allowing subsequent valid events to proceed. Operator endpoints: `research_runner_tick`, `research_quarantine`. A security reviewer can retire an interrupted GEPA reservation via `research_retire` with the exact suite, reservation and live evidence attesting worker termination. The full budget remains charged, holdout remains permanently consumed, and stale optimizer settlement is fenced. Process death is externally attested, not independently detected; do not retire an active worker. No production dispatch or automatic refund.

## Process-separated Treasury cross-check

Evaluator operation `treasury_reproduce` optionally accepts `isolated: true`. The trusted local Python executable starts a separate interpreter with isolated import settings, a minimal environment, bounded input and timeout, and only frozen text cases and allowlisted programs. The parent verifies the request fingerprint and response schema and compares results against its own evaluation, including linked-component baselines. Disagreement rejects qualification. This is a same-host differential execution check, not a sandbox, private evaluator service, or independently controlled host. Isolated reproduction reserves the nomination and holdout before releasing the database writer lock. Evaluation runs outside the transaction; settlement rechecks credentials, ancestry, cohort freshness and conservation. Failed evaluations retire the holdout; an interrupted reservation requires reviewed retirement. Production concurrent-load qualification remains necessary.

## Concurrent kernel qualification

The 1,000-workflow campaign exposed SQLite writer starvation. Kernel transactions now use a shared per-database in-process writer lock, a bounded cross-process busy timeout, WAL without repeated mode changes, atomic schema installation, and status/expiry indexes. Reconciliation skips tasks with no evidence or dependency edges for those specific scans. The qualification workflow runs on pushes as well as PRs and emits failure JSON rather than an empty artifact on exceptions. This remains a single-host SQLite architecture, not a distributed throughput guarantee.

### Interrupted isolated evaluation recovery

The existing security-reviewed `research_retire` operation supports Treasury reservations as well as GEPA. It verifies the nomination reservation, permanently retires the exposed cohort, fences late settlement, and emits a durable Treasury failure notice that the research consumer recognizes. A new cohort may qualify the nomination; the retired cohort cannot be used again. The reviewer must attest that execution has stopped; same-host process death is not automatically proven.

## Sealed offline evaluator qualification

Security credentials register Ed25519 public keys (`sealed_register`), reserve a single-use salted private cohort commitment and nomination (`sealed_challenge`), or revoke keys (`sealed_revoke`). On a separately controlled evaluator machine, use `atlas.sealed_evaluation.commitment` and `evaluate_private` with private cases and a private key generated outside the repository. Only the signed aggregate matched results enter ATLAS via evaluator `sealed_admit`. Treasury release may bind a `sealed_receipt`; subsequent recall verifies the signature and current key revocation. OpenSSL is required. Private cases, salt and signing keys must remain outside the shared workspace. Commitments are single-use by exact identity, not proof of semantic or cross-salt corpus independence. A signature establishes key possession, not host independence, trustworthy labels or truthful execution. This gate is opt-in and does not replace existing independent reproduction or confer production authority.

### Mandatory sealed qualification

Security may set a monotonic workspace-wide minimum of 1–5 signed receipts using `sealed_policy`. Existing assets without the required quorum become unavailable for recall; configure only after planning migration. Multiple distinct registered keys and evaluator principals may qualify one nomination with distinct exact commitments. `sealed_retire_cohort` permanently invalidates a commitment and dependent assets. Legacy single-receipt APIs remain supported. Distinct keys and accounts do not prove independent organizations, and rotation currently requires a new nomination/release if an existing bound receipt is revoked.

### Append-only assurance renewal

Security may propose a replacement signed receipt set using `qualification_renewal_propose`; a separate release principal approves it via `qualification_renewal_approve`. Renewal preserves the immutable asset ID and ancestry, verifies current evidence and conservation, and uses generation fencing. A revoked asset itself cannot be restored. Receipt replacement can restore an asset whose old signing key was revoked only after fresh eligible receipts are available. Public-key fingerprints are rechecked during signature verification. The original release receipt remains historical; the current renewal projection controls recall. This does not prove organizational independence.

### Private overlap audit and assurance-aware manifests

An evaluator may pass a persistent `PrivateCohortLedger` to `evaluate_private` to reject previously reserved inputs even under a different cohort salt or case identity. The ledger stores HMACs of exact and NFKC/casefold/whitespace-normalized inputs with a stable evaluator-held 32-byte secret. It rejects namespace changes and reserves atomically before execution. It is local to the evaluator, optional, and cannot establish cross-evaluator or semantic independence. Keep the ledger and secret outside the shared repository. Asset manifests now include current assurance renewal generations, receipt identities and minimum policy, so an assurance change invalidates an old dependency manifest without changing the asset identity.

## Intellectual capital preservation

`capital_preservation_plan` persists a bounded content-addressed prioritization of locally unavailable, non-revoked Treasury assets. It derives actual invocation counts from verified journal events, traverses live descendant relationships without double-counting, and places assets with unavailable direct parents behind independently actionable candidates. It is a structural and utilization-based prioritization, not a causal or financial valuation, and never automatically renews or releases an asset.

## Dependency-aware research debt allocation

`debt_allocate` accepts up to 16 unavailable asset IDs with estimated integer recovery costs and a budget. It exhaustively optimizes feasible recovery subsets against verified historical invocation counts, honoring all live ancestor prerequisites and excluding permanent revocations. Shared downstream assets are counted once. `debt_observe` records actual current qualification against the immutable plan; it does not infer causation or actual spend. No plan confers execution or release authority. Inventory is bounded to 256 assets; estimated restoration is conditional on successful independent requalification.

## Research commons

Local Campaign and GEPA settlements now atomically index both successful and negative research receipts. `research_commons_lookup` matches exact input/label/split/critical semantics regardless of case IDs or ordering; `research_commons_backfill` migrates old results in bounded batches. The registry validates source receipts on lookup and never indexes private sealed benchmarks. Negative outcomes are advisory, not a prohibition on fresh research or evidence of universal failure.

## Strict research novelty admission

`novelty_enable` enables an irreversible workspace policy for Campaign and GEPA. Previously reserved holdout inputs cannot enter any new split; new holdout inputs cannot have appeared in any split of an earlier consumed or reserved suite. The check occurs before optimization or budget reservation, including renamed cohorts. It uses exact input hashes, not labels or outcomes, and does not export historical holdouts to the proposer. Historical inventory is bounded; this is not semantic or external contamination detection. Other engines retain their existing cohort policies.

## Adaptive GEPA methodology

`gepa_run` optionally accepts `adaptive: true` (mutually exclusive with model-backed proposals). The reflective proposer explores a bounded, deterministic one-edit neighborhood of the current DSL program using visible GEPA traces, avoids previously proposed programs, and charges proposal-side transform evaluations against the same local evaluation budget. This is an experimental local search method, not measured superiority or model-backed optimization. Strict novelty admission also applies to Treasury reproduction and matched search comparisons when enabled. Existing default GEPA behavior remains available.

## Matched-cap GEPA methodology qualification

`methodology_trial_run` runs real fixed and adaptive GEPA on identical visible data with equal per-arm evaluation caps, records actual search and total evaluation calls and diagnostic thread CPU, and evaluates both selected programs only once on a reserved holdout. Results are immutable via `methodology_trial_inspect`. The aggregate research reservation is committed before execution and conservatively charged on failure; interrupted reservations use reviewed `research_retire`. Equal caps do not imply equal actual consumption. No automatic methodology promotion. Adaptive GEPA uses a conservative internal GEPA metric ceiling to preserve space for proposal-side evaluation; the outer meter remains authoritative.

## Preregistered methodology qualification

`methodology_freeze` binds 3–8 disjoint cohorts, fixed per-arm cap, source-file hashes and a conservative all-cohort superiority criterion before execution. `methodology_evaluate` requires evaluator credentials and runs the exact planned trial; ordinary trial execution cannot consume reserved suites. `methodology_qualify` requires every planned trial, at least two distinct evaluator principals, separate security review, zero critical failures and Bonferroni-adjusted significance in every cohort. `methodology_release` requires separate release credentials and live evidence; it preserves a research-only receipt and does not switch runtime defaults. The source manifest does not attest the installed GEPA binary or separate physical infrastructure. Actual unmocked GEPA comparison is added to the pinned runtime CI workflow.

### Preregistration enforcement hardening

Preregistered methodology cohorts are protected independently of the optional novelty policy. Exact input overlap with any preregistered cohort is rejected before evaluation across Campaign, GEPA, Treasury, local experiments, frontier, ablation, reuse, composition, repair, shadow planning, tournaments, competence, compiler and supplied-output Factory trials. A SQLite trigger additionally rejects unauthorized holdout insertion for an exact preregistered suite. This is a local trusted-process control, not access isolation from a database administrator. Strict novelty checks extend across those additional engines when enabled.

## Governed methodology succession

`methodology_select` binds an independently released methodology to a named generation-fenced slot. `gepa_run` may explicitly use `methodology_slot`; this selects adaptive root search only, matches a qualified split shape and exact search-call ceiling (campaign budget equals trial budget plus holdout count), and records the selection in the resulting research receipt. Admission and settlement revalidate release, complete trial bindings, current source fingerprints, live evidence and revocation. `methodology_revoke` permanently retires a methodology release; `methodology_selection_status` reports current eligibility. Unavailable selections fail closed, never silently downgrade. Existing experimental fixed/adaptive modes remain explicitly available and are not claimed qualified. Scope does not establish generalization to every task distribution or production authority.

## Methodology intellectual yield

`methodology_yield` measures the historical derivation chain from governed GEPA campaigns through Treasury nomination, reproduction, release and observed cache invocations. Source bindings are validated on nomination and subsequent qualification/recall; revoking a methodology stops new governed execution but does not erase a separately reproduced asset's historical provenance or automatically invalidate it. Reports distinguish direct from descendant assets, current usability from past success, and recorded evaluation calls from monetary expenditure. Descendant attribution may overlap between different selections; it is not causal ROI. The integration regression exercises the entire chain using a controlled optimizer fixture.

## Evidence-informed methodology allocation

`methodology_allocate` connects governed selection to the exact research portfolio optimizer using conservative Wilson lower-bound campaign-to-release conversion, counted once per campaign and aggregated by immutable methodology release. Pending outcomes are identified but conservatively included in the denominator; no calibrated forecast or causal return is asserted. Options bind distinct non-overlapping frozen cohorts, live selections, exact evaluation budgets and operator-supplied value/risk. Budget quantization rounds costs upward. An optional `allocation` on `gepa_run` binds execution to a selected option, and `methodology_allocation_observe` reports actual completed calls and unresolved or outside-plan cohorts. Planning does not reserve funds or confer authority; normal research admission remains authoritative. A new methodology with no released history has zero proxy weight and can be researched through explicit experimental paths. The integration regression uses controlled optimizer fixtures.

### Conservative failure-inclusive methodology economics

New governed reservations persist their historical methodology binding and full cap before execution. The allocation history includes pending and permanently retired attempts in its conservative conversion denominator, with full uncertain caps reported separately from measured completed calls. Allocation observations distinguish pending, failed-retired and completed work. Earlier attempts without methodology reservation metadata cannot be reliably attributed and are not retroactively assigned. This avoids survivor-only accounting but does not establish causal ROI or calibrated probabilities.

## Research exploration reserve and delivery forecast calibration

`methodology_allocate` accepts optional `exploration_budget` and `exploration_risk`. A deterministic bounded greedy exploration lane considers already qualified methodologies with fewer than three recorded attempts, at most one option per release, without fabricating historical confidence. Exploitation retains exact integer portfolio optimization under the remaining ceilings; unspent exploration reserve is not reassigned. `research_forecast_freeze` preregisters operator-supplied probability basis points for every selected suite before execution, with a 60-second to 30-day deadline. `research_forecast_score` verifies the journal and scores whether an allocation-bound campaign produced at least one Treasury release by the deadline, using Brier loss. Nonexecution counts as a delivery miss, separately labeled. Scores are immutable and duplicate suite forecasts are rejected. This measures delivery forecast quality, not causal research effectiveness; clock and local journal are trusted, and no automatic probability learning is implied.

## Prospective research delivery predictor

`research_prediction_freeze` fits a fixed hierarchical release/lane shrinkage predictor from already journaled, matured scores with the exact same forecast horizon. A pooled Laplace-smoothed baseline is frozen alongside it. Both use integer probability basis points; cold start returns 0.5. Training source IDs, row fingerprint, source journal head, model counts and both predictions are committed atomically with the underlying forecast. `research_prediction_score` compares paired Brier losses after the deadline; `research_prediction_report` aggregates closed prospective comparisons and reports unscored forecasts separately. Older scores without a journaled score event are intentionally excluded. Neither prediction nor measured improvement grants allocation or promotion authority; local clock and journal remain trusted, correlated cohorts prevent naive significance claims, and the predictor must accumulate actual prospective evidence before superiority is asserted.

### Independent historical prediction replay

`research_prediction_audit` requires evaluator credentials and replays the exact historical training prefix, validates score-event chronology and journal bindings, reconstructs the fixed model and probabilities, and checks consecutive forecast/predictor registration events. Later outcome events cannot enter the historical replay. Scoring also requires successful replay. The receipt is credential-separated local reproducibility evidence, not proof of a separately administered evaluator or predictive superiority.

## Prospective predictor qualification and advisory succession

`predictor_window_freeze` preregisters a future observation interval, horizon, source fingerprint and fixed operational acceptance thresholds. Every matching prediction registered in that interval must be scored and independently replay-audited; missing results block qualification. Qualification requires at least 20 forecasts, 40 suites, 80% observed execution, both delivery outcomes, more winning than losing forecast blocks, at least 5% relative Brier loss reduction, and two distinct evaluator principals. This is an operational gate, not a significance test for correlated forecasts. `predictor_qualify`, `predictor_release`, `predictor_select` and `predictor_revoke` separate governance roles, bind live evidence, enforce expiry and generation fencing, and preserve immutable release history. `research_prediction_freeze` accepts an explicit `predictor_slot` for qualified advisory forecasting only. `predictor_selection_status` reports the most recent ten matured forecasts and blocks on adverse comparative loss/coverage or overdue unscored outcomes. No predictor can automatically allocate resources. Local clock, journal and source files remain trusted; physical evaluator independence and broad predictive generalization are not established.

### Prediction qualification coverage and surveillance hardening

Qualification windows cannot overlap for the same forecast horizon. New GEPA reservation events bind their allocation identity; forecast scores distinguish any observed attempt from an allocation-bound attempt. The predictor qualification coverage gate uses only allocation-bound execution (legacy scores can count verified allocation-bound completion). Qualification verifies both forecast and prediction score journal events and recomputes loss deltas. Surveillance checks all matured post-window forecasts for overdue scores, even those older than the rolling comparative window. These controls do not establish physical independence or causal performance.

## Preregistered predictive allocation comparison

`allocation_trial_freeze` (proposer credential) freezes 2–40 disjoint matched pairs of fresh research opportunities, a qualified advisory predictor selection, its time-separated training snapshot, equal per-arm evaluation/risk ceilings and a delivery horizon. Each pair has identical methodology binding, split shape, critical holdout count, cost, risk and operator value. A recorded random seed assigns one opportunity to each policy. The reference arm uses historical Wilson weights; the predictive arm uses the frozen shrinkage probability in the same bounded optimizer. Exploration is deliberately excluded from this comparison. All pool members are reserved against reuse; only selected suites may create an allocation-bound GEPA reservation. Shared research admission must already be configured; planning checks aggregate capacity but does not reserve the entire portfolio, so execution remains subject to ordinary live admission. Use returned plan IDs with `gepa_run` and the matching `methodology_slot`; trial admission requires the original live predictor selection and an open horizon. `allocation_trial_score` (evaluator credential) replays the original training prefix and both plans, then accounts for every opportunity, deadline-bound releases, actual recorded calls, failed/pending caps, critical failures and observed cache utilization. Unselected and unstarted opportunities remain in the denominator. No automatic advancement; matched declared attributes do not establish equivalent task difficulty or causal superiority. Raw database access and other trusted-process operations are not a confidentiality boundary.

### Independent trial replay and portfolio reporting

`allocation_trial_audit` requires a second evaluator principal and reconstructs the complete immutable outcome report at the original score-event journal prefix. Repeated scoring revalidates that historical prefix and rejects altered score records. `allocation_trial_report` groups trials by predictor release and horizon, preserves immature and matured-unscored trials, checks independently audited results, and reports conservative evaluation-call efficiency without inventing causal attribution or statistical significance. Report inventory is bounded to 128 trials; no automatic advancement.
