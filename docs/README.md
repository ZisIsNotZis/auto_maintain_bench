# Docs Index

This folder contains both benchmark references and active lifecycle design docs.

## Active design docs

- `design.md` — authoritative lifecycle/design decisions and constraints.
- `harness_project_layout.md` — current architecture, message contract, and file layout.
- `future_trigger_engine.md` — future trigger-system design (not implemented yet).
- `dashboard.html` — generated live dashboard (`scripts/build_dashboard.py`).

Layer split (scenarios / harness / benchmark) is complete; the earlier layer-first
migration plan was retired.

Trace/trajectory/log output should live under `/tmp` or `auto_maintain_bench/log/`, not `reports/`.

## Benchmark reference docs

- `scenario_catalog.md` — scenario inventory and category coverage.
- `project-status.md` — classification, evidence boundary, and deferred deliverables.
- `TELEMETRY.md` — telemetry design spec (fields, trend formats, highlight extraction).
- `brainstorm.md`, `future_trigger_engine.md` — design notes and future ideas, not current behavior.
- The scoring model is implemented in `harness/bash_sandbox_benchmark.py` and summarized in `docs/design.md` §3.3.
- `FAIL_PATTERNS.md` — checklist of model failure modes with fix traces.
- `../scripts/audit_benchmark.py` — model-free corpus/scoring audit (0 violations on 172 scenarios).
- `../benchmark/reports/cross_model_comparison.md` — dated per-scenario comparison of 0.8B and 2B quantizations.

## ADRs

- `adr/` — architecture decision records for major design choices.

If documents conflict, prioritize in this order:
1. `AGENTS.md` (goal, current state, contracts)
2. `design.md`
3. `harness_project_layout.md`
