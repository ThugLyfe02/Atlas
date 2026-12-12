# Frontier integration candidates (not installed)

Use separate dependency environments and pinned releases. No candidate receives production credentials, deployment authority or unrestricted private memory.

| Repository | Proposed purpose | First acceptance gate |
|---|---|---|
| https://github.com/gepa-ai/gepa | Reflective evolutionary optimization | Frozen train/validation/holdout split, capped calls, independent security gate |
| https://github.com/OpenHands/software-agent-sdk | Disposable engineering workers | Reproduce a fixture defect inside a restricted workspace, export patch and receipts only |
| https://github.com/promptfoo/promptfoo | Independent evaluation | Local synthetic injection and tool-policy fixtures; no sensitive data sent to external evaluators |
| https://github.com/temporalio/temporal | Durable distributed workflows | Kill/restart worker, prove replay and idempotency; retain ambiguous-effect quarantine |
| https://github.com/stanfordnlp/dspy | Structured LM programs | Compare frozen baseline and compiled candidate on unseen cases and cost |

All five are MIT-licensed at the time of review; recheck exact revision and transitive dependencies before adoption. DSPy may use GEPA internally; do not duplicate optimization loops.

## Runtime status
The local inference adapter now consumes one-shot output-token reservations on metered missions. Scoped inference cannot claim unmetered missions. Legacy unmetered missions remain supported. This bounds requested output tokens for the trusted adapter only, not actual provider billing, input tokens, arbitrary callers, or GPU consumption.
The cross-backend HTTP test uses synthetic MCP clients named after the upstream backends, not the installed upstream applications.
