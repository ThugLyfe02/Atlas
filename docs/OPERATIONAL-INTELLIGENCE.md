# Operational intelligence and capacity twin

Capture journal-verified event counts, failure classes, task state and backend workload in content-addressed snapshots. Compare only snapshots whose journal heads remain present at their recorded positions. The task projection is an observation, not independently authenticated by the snapshot. Snapshot capture does not mutate the event journal.

The FIFO counterfactual simulator evaluates bounded integer-duration jobs and alternative worker counts. It reports waits, makespan and modeled busy cost, not a forecast of real production throughput. It assumes known durations and no failures, and omits fixed capacity costs. The capital bridge reports a range of currently usable eligible trial savings without pooling overlapping observations or extrapolating to business ROI.

Next qualification: persistent live telemetry, externally anchored journal, calibrated duration and failure distributions, real provider meters, tenant-specific resource constraints and controlled comparisons. No deployment or autonomous spend authority.
