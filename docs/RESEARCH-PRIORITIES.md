# Research-driven integration priorities

1. GEPA reflective optimization (https://arxiv.org/abs/2507.19457): real optimization engine, bounded metric calls, independent holdout. Local deterministic proposal callback is a runtime fixture, not LLM reflection.
2. Benchmark integrity (https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/): private fresh tasks, independent scoring, contamination probes. Exact deduplication is insufficient.
3. METR task horizons (https://evals.alignment.org/time-horizons/): measure successful completion across durations and domains; do not extrapolate software tasks to general business autonomy.
4. AgentDojo (https://proceedings.neurips.cc/paper_files/paper/2024/hash/97091a5177d8dc64b1da8bf3e1f6fb54-Abstract-Datasets_and_Benchmarks_Track.html): assess utility and security separately in controlled tool environments.
5. Repeated-run reliability: report task-level uncertainty, costs, failures, and matched repeated trials. Never equate one deterministic fixture with frontier model competence.

Next gates: real model-backed GEPA/DSPy, externally isolated evaluation, authenticated provider usage, Temporal recovery, Twenty sync, actual agent clients, provenance, and live Observatory. Do not claim these complete until independently executed.
