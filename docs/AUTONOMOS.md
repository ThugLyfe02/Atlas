# AUTONOMOS — autonomous internal business operations

Twenty is pinned as a separate upstream. Use its published HTTP APIs or SDK application interfaces, not imported enterprise server code. Review the exact mixed license and application exception before deployment.

## Implemented local lifecycle
Operators configure a standing autonomy policy, create revision-fenced opportunities, and run the bounded internal scheduler. Each opportunity revision receives at most one deterministic internal review. A transactional budget limits completed reviews across concurrent workers. Closed opportunities are excluded, stale reviews superseded, and the kill switch stops future ticks. No external communication, spending, account changes, or CRM sync occurs.

Run the local scheduler after policy configuration:
    python -m atlas.crm_scheduler --db state/atlas.db --ticks 100 --interval 60

The scheduler must be launched and supervised by an authorized host. It is not installed as a service and stops after a bounded number of ticks. The work cap counts internal reviews, not provider tokens or dollars.

## Required runtime acceptance gates
1. Deploy an isolated Twenty test workspace and pin its API schema. Map opportunity IDs/revisions to the authoritative CRM and test idempotent reconciliation.
2. Connect mission creation and scoped agent credentials to opportunities; classify model outputs as unverified until independent evaluation.
3. Introduce standing allowlists for routine internal changes. External sends, commitments, spending, permission changes and destructive operations require separately scoped authorization; uncertain outcomes never retry blindly.
4. Derive research opportunity proposals from verified business evidence and failure intelligence. Apply finite budgets, duplicate suppression and independently evaluated benefit before reinvestment.
5. Persist real provider usage and measured task outcomes; no fabricated financial gain or autonomous budget expansion.
6. Qualify recovery, revocation, backup restore, and operator-visible exceptions. Deploy under a supervised service with alerts and fail-closed configuration.

The goal is exception-driven operation, not unlimited unattended authority. Existing 21 engine source pins and all previous acceptance gates remain in scope.
