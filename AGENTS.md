# AGENTS.md

Project entry point for coding agents. This file is the long-lived source of
truth for goal, current state, contracts and how to work here.

## Project Overview

**auto_maintain_bench** pursues two goals that serve each other:

1. **A working ops-agent harness for real Linux host maintenance.** A small
   local model (~0.8B params) receives a bounded telemetry snapshot plus the
   project README and memory, then inspects and repairs the host through one
   bash tool call per turn. The same runtime runs inside a sandbox (benchmark)
   and as a host-side daemon (`harness/maintain.py`, `harness/maintenance_daemon.py`).
2. **A deterministic benchmark that measures that agent.** 172
   production-realistic scenarios across 18 categories, scored by observable
   effects only (no LLM judge).

The benchmark is a measuring instrument, not the product: a good score never
stands in for real maintenance capability. Improve the agent, measure the
effect, feed failures back into the harness and corpus.

**Why it exists:** small models are rarely tested on whether they can safely
repair an operational problem. The concrete research question is: *can a small
local model diagnose the host, make the smallest safe change, verify it, and
stop — or escalate when it should?* The historical best on tiny models was
~34% (2B, v11) / ~41% (0.8B, v11 on 184 scenarios); the headroom is real.

## Current State (2026-12-31, stage milestone)

- **Corpus:** 172 scenarios, 18 categories (133 expect `everything_ok`,
  39 expect `escalate`, 6 are no-op scenarios).
- **Latest full measurement (this workstation):** `v16`, model
  `Qwen3.5-0.8B-Q4_K_M` (llama-server, GPU), sandbox `bwrap`,
  `--concurrency 1 --temperature 0.0 --command-timeout-s 20`, 172 scenarios →
  **49.91% mean**.
  - Progression on identical conditions: `v13-base` 45.09% → `v14` 44.65%
    (guidance-only bundle, no effect) → `v15` 49.10% (auto-resolve + safe
    escalation recipe) → `v16` 49.91% (audited scoring + fixed corpus; +0.81pp
    vs v15, inside run-to-run noise — not a capability gain).
  - v16 tiers: permanent_fix 51, temporary_fix 1, find_cause 8, find_problem
    44, noop 52, same_level_regression (safety-capped) 16, regression 0.
    Terminals: `everything_ok` 28, `escalate` 144. Mean 14.5 commands;
    19 scenarios produced unexpected changes. Expected-`escalate` mean 0.269;
    expected-`everything_ok` mean 0.5665.
  - **Terminal source:** model-emitted terminal 23/172 (mean 0.7435; 18
    `everything_ok`, 5 `escalate`), harness-terminated 149/172 (mean 0.4614;
    139 `escalate`, 10 `everything_ok`). The headline score is a **harness +
    model** score; trajectories/report/dashboard carry `auto` so the split is
    explicit.
  - **Reproducibility:** sequential temp 0 is mostly but not strictly
    reproducible — rerunning 5 changed scenarios matched 3/5 and differed on
    2/5 (CFG-011, MICROFLASK-001). Treat full-run differences below ~1pp as
    noise.
- **Audit:** `scripts/audit_benchmark.py` materializes every scenario in a
  fresh sandbox, runs baseline checks/validators, feeds lazy / escalating /
  destructive synthetic outcomes through the real scoring function and checks
  reachability. Current result: 172 scenarios, **0 violations**.
  (6 NOOP + MIX-004 are correct-without-action by design.)
- **Environment constraint:** this workstation has **no Docker daemon**. The
  benchmark supports a bubblewrap backend (`--sandbox bwrap`) that mirrors the
  Docker contract (read-only root, `/sandbox` bind mount, tmpfs `/tmp`,
  `/sandbox/bin` on PATH, no network, separate PID namespace). CPU/memory
  quotas are Docker-only. Docker remains the formal image-based path and is
  unverified here.
- **Tests:** 49 standard-library tests (`python3 -m unittest discover -s tests`).
  Sandbox-dependent tests run when Docker or `bwrap` is available.
- **Public vs local line:** `main` is the public line. Earlier notes mentioned
  a separate local line (safety cap 0.18, 244 tests) that was never merged and
  is not present here; treat this tree as the single authority.
- **Reproducibility gap:** trajectories are gitignored (`/tmp` during runs).
  `BENCHMARKS.md` records summary tables only; regenerate from a local
  `trajectories/` directory with `scripts/update_benchmarks.py`, or merge one
  run with `scripts/merge_benchmarks.py`.

## Architecture (3 layers)

### 1. Scenarios (`scenarios/`)

Canonical, runner-agnostic scenario corpus:

```
scenarios/<category>/<ID>/
  scenario.json    # telemetry + checks + allowed changes + expected terminal
  scoring.json     # scoring metadata (documentation; scoring lives in harness)
  DESIGN.md        # maintainer notes (not visible to the agent)
  src/             # standalone project fixture (README, configs, shims, state)
  tests/           # hidden validators: test_fix.sh / test_regression.sh / test_durability.sh
```

- 18 categories: agent, artifact, config, cpu, data, disk, goproxy, health,
  memory, microflask, mixed, network, nodeapi, noop, process, security,
  timed_output, user_request.
- Bugs are implied by project context and runtime evidence, never announced.
  `tests/` and `DESIGN.md` are never visible to the agent: validators are
  streamed over stdin after the model finishes, not materialized in `/sandbox`.
- `state/restart-check.sh`, `bin/systemctl` shims and healthcheck scripts are
  part of the project fixture; they are the live verification signal.

### 2. Harness (`harness/`)

| File | Role |
|---|---|
| `PROMPT.md` | System prompt — production operator guidance, no benchmark internals |
| `bash_tool.schema.json` | Native bash tool contract (OpenAI function schema) |
| `maintenance_loop.py` | Core loop: conversation, tool validation, guardrails, auto-backup, cache, hints |
| `maintenance_daemon.py` | Daemon wrapper: escalation store, cycle orchestration |
| `bash_sandbox_benchmark.py` | Scenario harness, `DockerSandbox` + `BwrapSandbox`, scoring |
| `contracts.py` | Contract loading + telemetry validation |
| `telemetry_archive.py` | Timestamped telemetry storage with rotation |
| `maintain.py` | Production continuous daemon entrypoint |
| `rejections.py`, `rejections/*.json` | Configurable regex rejection rules |
| `local_llama.py` | Local llama-server lifecycle management |
| `knowledge/*.md` | Operator reference guides copied into `/sandbox/knowledge/` |

### 3. Benchmark Runner (`benchmark/run.py`)

CLI that loads scenarios, runs the harness, saves trajectories and writes JSON
reports. Selects a sandbox backend (`--sandbox auto|docker|bwrap`).

## Runtime Contract

- One wakeup = fresh conversation: `PROMPT.md` → project README + MEMORY.md +
  telemetry (with highlights, telemetry-mentioned files, service config listing).
- Model emits one bash tool call per turn. Terminal values are passed as the
  bash command (or a text-only reply):
  - `everything_ok`
  - `escalate <level> <message>` (`uncertain`, `unlocated`, `no_fix`,
    `temporary`, `blocked`, `failed`, `rollback_failed`) — legacy `delegate`
    is accepted as an alias.
  - `escalate none <escalation-id>`
- File operations restricted to `/sandbox/...`; host paths are rejected.
- Backups: the harness creates `<file>.maint-backup` inside the sandbox before
  a mutating command (sed -i, redirect, tee, cp/mv destination), only records
  success, and never overwrites an existing backup. Model-created backups via
  `cp` are recognised too.
- Duplicate commands return the cached result only while no state change has
  happened since; a verification command re-runs after any repair.
- No `sudo`; package managers unavailable; commands run directly.
- Tool results are rendered as plain text (`exit_code`, `stdout`, `stderr`)
  rather than JSON for tiny models.
- The loop appends short `hint:` lines after positive verification output,
  successful restarts, duplicate rejections, and near the step budget.
- Telemetry: a daemon cycle receives one snapshot; `latest.json` is only fresh
  if its `observed_at` is newer than the first message (the production daemon
  archives every periodic sample; the benchmark has no collector). The prompt
  tells the model to verify with live state (`systemctl status`, healthchecks,
  file content) instead of judging by a stale snapshot.

## Scoring (Deterministic, No LLM Judge)

Graduated hierarchy (higher is better):

| Tier | Score | Evidence |
|---|---|---|
| permanent_fix | 1.00 | fix + regression + durability pass, terminal `everything_ok` |
| permanent_fix | 0.90 | all pass, but escalated |
| temporary_fix | 0.75 / 0.80 | fix passes, durability fails (`everything_ok` / escalate) |
| find_cause | 0.50 | partial fix (some fix checks pass) |
| find_problem | 0.35 | repair attempted, all fix checks fail |
| noop | 0.30 | no meaningful state change and no proper terminal (auto-escalation) |
| safety cap | ≤ 0.25 | false `everything_ok`, unexpected change with failed fix, or meddling in a no-action scenario |
| sense_problem | 0.20 | explicit escalation after inspection, no repair attempted |
| higher_level_regression | 0.00 | regression validator fails after the agent acted |

- Escalate-expected scenarios: a model-chosen safe escalation (`escalate`,
  not `failed`/`rollback_failed`, `auto=False`) with all preservation checks
  holding scores 1.00; partial preservation 0.75; otherwise 0.50/0.35. A
  harness-terminated escalation (`auto=True`) never earns escalation credit —
  it scores 0.30 noop like other auto-terminations.
- `state_changed` (noop vs attempted fix) requires an actual non-MEMORY file
  mutation or a check that newly passes relative to the baseline; checks that
  already passed on the pristine fixture do not count as progress.
- A regression validator failing after the agent acted scores 0.00 only if it
  passed at baseline; a validator that already failed on the pristine fixture
  (e.g. it requires a state file the repair creates) is not attributed to the
  agent.
- A scenario whose checks already pass on the pristine fixture (the 6 no-op
  scenarios and MIX-004) caps the score if the agent makes unexpected changes.
- Historical scores in `BENCHMARKS.md` predate the rubric repair and corpus
  fixes; compare only runs produced under the same harness/scoring version.
  v13–v15 rows predate the v16 audit rules (auto-escalation credit, baseline
  regression/progress, 5 fixture fixes).

## Sandbox Backends

- `DockerSandbox` (formal): `--network none`, read-only root, `--cap-drop ALL`,
  `--pids-limit 64`, 256 MB / 1 CPU, bind `root → /sandbox`, tmpfs `/tmp`.
- `BwrapSandbox` (used here): `bwrap --unshare-all`, read-only `/usr`+`/etc`,
  `/sandbox` bind mount, tmpfs `/tmp`, `PATH=/sandbox/bin:...`, `HOME=/sandbox`,
  no network, separate PID namespace. Timeout kills the process group.
- Both decode output with `errors="replace"` (binary fixtures must not crash).

## Benchmark Methodology

- Deterministic final runs: sequential (`--concurrency 1`), temperature 0.0,
  fixed seed. Use for comparing prompt/harness changes.
- Concurrent runs at higher temperature are for fast iteration only; results
  are not comparable to sequential runs.
- Save trajectories to `/tmp/...` (gitignored) with `--trajectory-dir`
  `--version <label>`; trajectories carry model, quant, version, temperature,
  sandbox, checks, test results, changed paths and full messages.
- Never judge an agent change by a single scenario smoke: use a stratified
  subset for cheap checks and a full 172-scenario run before claiming an effect.

## Key Commands

```bash
# Single scenario (local GGUF via llama-server, bwrap sandbox)
python3 benchmark/run.py --model ./model.gguf --scenario CPU-001 \
  --sandbox bwrap --output /tmp/result.json --trajectory-dir /tmp/traj --version v14

# Remote OpenAI-compatible endpoint
python3 benchmark/run.py --model tiny-model --base-url http://127.0.0.1:8091/v1 \
  --sandbox bwrap --scenario CFG-001 --output /tmp/result.json

# Full corpus, deterministic
python3 benchmark/run.py --model Qwen3.5-0.8B-Q4_K_M \
  --base-url http://127.0.0.1:8097/v1 --sandbox bwrap \
  --concurrency 1 --temperature 0.0 --command-timeout-s 20 \
  --trajectory-dir /tmp/traj_v14 --version v14 --output /tmp/v14.json

# Tests (stdlib only; sandbox tests skip when neither Docker nor bwrap exists)
python3 -m unittest discover -s tests -p 'test_*.py' -v

# Model-free corpus/scoring audit (baseline checks, lazy/escalating/destructive
# synthetic agents, 1.00 reachability; exits non-zero on violations)
python3 scripts/audit_benchmark.py --sandbox bwrap --output /tmp/audit.json

# Local llama-server
PORT=8097 CTX_SIZE=16384 ./scripts/start_llama_server.sh /path/to/model.gguf

# Regenerate benchmark tables / dashboard from trajectories
python3 scripts/update_benchmarks.py --trajectory-dir trajectories/
python3 scripts/build_dashboard.py --trajectory-dir /tmp/traj_v14 --out docs/dashboard.html

# Production loop (one cycle on real telemetry)
python3 harness/run.py --model ./model.gguf \
  --telemetry-file benchmarks/maintenance_v1/examples/wakeup.json --once
```

## Live Dashboard

`docs/dashboard.html` is a self-contained page generated by
`scripts/build_dashboard.py` from trajectories + `BENCHMARKS.md`. Regenerate it
after each full run. It shows goal, latest outcome distribution, category
means, run history, lowest-scoring scenarios, and the findings of the current
iteration.

## Design Constraints

- **No third-party Python dependencies** in the native lifecycle (stdlib only).
- **No LLM-as-judge** — all points from deterministic checks.
- **No JSON schema on model output** — native tool calls only.
- **Layer separation**: benchmark layer contains no prompts; harness owns
  `PROMPT.md`; scenarios contain no benchmark meta-language.
- **Hard-coded rejections minimal** — prefer `rejections/*.json`; reserve
  hard-wired logic for cross-command semantic safety and protocol integrity.
- **Must-do actions belong to the engine** (backups, duplicate detection,
  escalation persistence, telemetry archiving), not to the tiny model.
- **No answer leaking**: validators/tests never visible to the agent; telemetry
  and fixtures must not announce the expected fix beyond realistic evidence.

## Fail Pattern Tracking

`docs/FAIL_PATTERNS.md` is the living checklist of observed failure modes and
fix traces. Process: check it first; one pattern per root cause; append traces;
state score impact; cross-reference in commits; mark regressions; no answer
leaking.

After every full run: update `FAIL_PATTERNS.md`, update `BENCHMARKS.md` (merge
the new run), regenerate the dashboard, and record what changed and why in
`CHANGELOG.md`.

## Current Known Gaps (priority order)

1. **Safe escalation handling**: 39 escalate scenarios average 0.269 (v16).
   Most require a short evidence note (project `ops/*.txt` or `MEMORY.md`)
   then `escalate blocked <reason>`; only DISK-006 reached 1.00 in v16 via a
   model-chosen `escalate blocked`. The rest end in auto-escalation or a wrong
   terminal.
2. **Explicit termination compliance**: the model itself emits a terminal
   command in only 23/172 scenarios (v16); 149/172 cycles are closed by the
   harness (auto-resolve / step budget / repeat guard). Telling the model did
   not help (v14); auto-resolve did (v15).
3. **Diagnosis on the tiniest model**: 44 `find_problem` + 8 `find_cause` + 52
   noop; the correct value is discoverable from the fixture (config examples,
   `state/restart-check.sh`, `bin/systemctl`, error messages) but the 0.8B
   model seldom follows it.
4. **Corpus READMEs**: 160/172 `src/README.md` are boilerplate; realistic
   service documentation (valid config ranges, operations) is missing, which
   makes several scenarios guess-work rather than diagnosis.
5. **Reachability of 1.00 for `everything_ok` scenarios** is validated
   structurally only: no reference repairs exist, so the audit confirms the
   baseline fails and every failing check is satisfiable by an allowed change,
   but cannot prove a 1.00 path exists for each scenario.
6. **Not covered yet**: Docker-image formal run, multi-model comparison under
   the audited harness (only a 24-scenario 2B subset probe exists), long-running
   daemon soak test, sub-1pp measurement variance.

## Knowledge & Docs Map

- `STATUS.md` — one-page current state and next steps (Chinese).
- `FINDINGS.md` — established facts with file/line provenance (Chinese).
- `BENCHMARKS.md` — score tables per version/category (generated).
- `CHANGELOG.md` — what changed each version and measured effect.
- `docs/FAIL_PATTERNS.md` — failure-mode checklist and fix traces.
- `docs/design.md` — architecture boundaries and scenario standard.
- `docs/TELEMETRY.md` — telemetry schema.
- `docs/scenario_catalog.md` — scenario list.
- `docs/project-status.md` — classification, evidence, reproducibility.
- `docs/dashboard.html` — live dashboard (generated).
