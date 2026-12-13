# Integration and qualification matrix

No capability is production-qualified by a name, a registry entry or a passing synthetic test.
Both upstream gitlinks are pinned; initialize with git submodule update --init --recursive.
Keep upstream LICENSE/NOTICE files, toolchains and build environments intact.
Infinitary's pinned commit is not signature-verified by GitHub; Rakazo's is verified.
Source-integrity CI is distinct from upstream build and live integration qualification.

| Subsystem | Current scope | Next acceptance gate |
|---|---|---|
| NEXUS | Both pinned submodules, source integrity CI | Real MCP clients complete and review a cross-backend mission |
| AEGIS | Shared backend credentials | Independently authenticated per-workload identity and egress policy |
| TRIBUNAL / THESEUS | Trusted-host review registry and generation fencing | Authenticated independent principals, signed receipts, supervised rollback |
| METABOLISM / TITAN | Accounting reservations and attempt caps | Provider admission and usage reconciliation |
| DAEDALUS | Read-only declarative workflow compiler | Matched execution against frozen baseline |
| GENESIS / OMEGA | Competency statistics and gap primitives | Independent agent execution, qualification, retirement |
| HERMES | Authorized context byte budget | Tenant policy enforcement and retrieval quality benchmark |
| DOPPELGANGER | Matched outcome comparison | Isolated shadow runtime, no external effects |
| PROMETHEUS / PANDORA | Deterministic gap detection | Bounded research campaigns with verified outcomes |
| OUROBOROS / DARWIN | Finite policy experiments | Isolated code candidate execution and independent promotion |
| HEIMDALL / LAZARUS | Lease recovery | Health probes, backup restoration and circuit breakers |
| EREBUS / ANTIBODY | Incident-derived regression cases | Negative knowledge provenance and retrieval |
| ARIADNE / CORTEX | Evidence DAG | End-to-end source and result lineage |
| HYPERION | Not implemented | Cost-quality matched distillation experiments |
| SINGULARITY | Not implemented | Cross-workspace authorization and revocation |
| BLACK BOX | Hash-linked journal | External signed checkpoints |
| ORACLE | Operator-attested calibration | Independent ground truth and routing integration |
| MNEMOSYNE / ENTROPY | Evidence-linked skills and deduplication | Independently qualified skill inheritance |

The new adaptive and Tribunal modules are Python library primitives, not exposed as agent tools or deployed runtime authorities. Do not pass agent-supplied identity or allowed-ID lists to them.
No live model, provider, desktop or agent execution is claimed.
