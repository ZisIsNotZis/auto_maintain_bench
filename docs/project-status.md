# Auto Maintain Bench project status

## Classification

**Research prototype and working agent harness.** The repository contains two
deliverables that serve each other: a runnable ops-agent harness for real Linux
maintenance (single bash tool, one call per turn, backup before mutation,
terminal via `everything_ok` or `escalate`) and a deterministic, observable
benchmark for tiny language models performing bounded maintenance tasks. The
benchmark measures the agent; it does not replace maintenance capability.

## Status

The 2026-09-29 close-out (`b94c66a`) applied to a stage milestone: prompt and
corpus iteration had reached a usable research state. The project itself
continues, with further work focused on the agent's operational capability.

The public `main` branch is the public line (harness ~2,600 lines, 172
scenarios, 15 tests; `scoring.json` still carries noop 0.05; safety cap 0.25).
A separate local line (safety cap 0.18, 244 tests) has **not been merged**, so
scoring and test details differ between the two lines. The most recent formal
comparison measured a remote endpoint, not a local small model. Long-term
unattended operation remains a proof of concept (`harness/maintain.py`);
`future_trigger_engine.md` is a design note, not implemented behavior.

## Evidence

- The corpus currently contains 172 scenario projects in 18 categories.
- The harness scores fix, durability, safety, and terminal behavior without an
  LLM judge.
- The standard-library tests cover harness behavior and architecture; Docker
  runs are environment-dependent.
- `BENCHMARKS.md` and `docs/FAIL_PATTERNS.md` record dated experiments and
  limitations.

## Version and reproducibility

The benchmark uses version labels such as `v12` for optimization passes rather than a packaged release version. Record model, prompt, temperature, concurrency, Docker image, host resources, and commit with each comparable run. The canonical run command and current methodology are in `AGENTS.md` and `README.md`.

Reproducibility gaps are known: the Docker sandbox image is machine-local and no Dockerfile is included, and `scripts/` contain workstation-specific model paths. Adapt both before attempting to reproduce a run.

## Deferred

A complete paper package, approved video artifact, and stable packaged release
(version labels such as `v12` are optimization passes, not releases) were left
undone.
