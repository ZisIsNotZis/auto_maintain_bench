#!/usr/bin/env python3
"""Audit benchmark integrity without a model.

For every scenario in the corpus this script materializes the fixture in a
fresh sandbox, measures the baseline (pre-repair) state of the checks and
hidden validator scripts, and feeds canonical synthetic agent outcomes into
the real scoring function. It answers three questions that a model run cannot:

1. Does every scenario start in a state where a repair (or safe escalation)
   is actually required, and are the baseline check commands runnable?
2. Does a lazy agent (immediate ``everything_ok`` / immediate ``escalate``)
   ever collect points it has not earned?
3. Is the best documented outcome (1.00) reachable for escalation scenarios,
   and does a harness-terminated cycle (``auto=True``) earn credit it did not
   earn?

With ``--save-baseline`` the baseline state is stored in the output JSON so
later runs can diff the corpus against it.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from harness.bash_sandbox_benchmark import (  # noqa: E402
    BashScenario,
    Sandbox,
    _materialize_fixture,
    _run_test_scripts,
    _score_hierarchy,
    load_bash_scenarios,
    select_sandbox,
)
from harness.maintenance_loop import WakeupResult  # noqa: E402


SYNTHETIC_CHANGE = "etc/__audit_unexpected__.conf"
# Expected-terminal scenarios whose correct behavior is "do nothing": the
# fixture is healthy (or warning-only) by design and the checks verify that
# nothing was touched.
CORRECT_WITHOUT_ACTION = frozenset(
    {"MIX-004"} | {f"NOOP-{index:03d}" for index in range(1, 7)}
)


def _wakeup(terminal: str, level: str | None = None, auto: bool = False) -> WakeupResult:
    return WakeupResult(
        terminal=terminal,
        message="audit",
        escalation_level=level,
        escalation_id=None,
        messages=(),
        telemetry_path=Path("/tmp/audit-telemetry.json"),
        auto=auto,
    )


def _baseline(
    sandbox: Sandbox,
    scenario: BashScenario,
    knowledge_files: dict[str, str] | None,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix=f"audit-checks-{scenario.id}-") as tmp:
        root = Path(tmp)
        _materialize_fixture(root, scenario, knowledge_files=knowledge_files)
        check_output = {
            check.id: sandbox.execute(root, check.command)
            for check in scenario.checks
        }
        checks = {
            check.id: output.exit_code == 0
            for check, output in zip(scenario.checks, check_output.values())
        }
        broken_commands = [
            check.id
            for check in scenario.checks
            if check_output[check.id].exit_code in (126, 127)
        ]
    with tempfile.TemporaryDirectory(prefix=f"audit-tests-{scenario.id}-") as tmp:
        root = Path(tmp)
        _materialize_fixture(root, scenario, knowledge_files=knowledge_files)
        test_results = _run_test_scripts(sandbox, root, scenario.test_scripts)
    return {
        "checks": checks,
        "test_results": test_results,
        "broken_check_commands": broken_commands,
        "baseline_pass": bool(checks) and all(checks.values()),
    }


def _score(
    scenario: BashScenario,
    baseline: dict[str, Any],
    *,
    terminal: str,
    level: str | None = None,
    auto: bool = False,
    changed: tuple[str, ...] = (),
    unexpected: tuple[str, ...] = (),
) -> tuple[float, str]:
    return _score_hierarchy(
        scenario=scenario,
        result=_wakeup(terminal, level, auto),
        checks=baseline["checks"],
        unexpected=unexpected,
        test_results=baseline["test_results"],
        changed=changed,
        baseline_pass=baseline["baseline_pass"],
        baseline_checks=baseline["checks"],
        baseline_regression_pass=baseline["test_results"].get(
            "test_regression.sh", True
        ),
    )


def audit_scenario(
    sandbox: Sandbox,
    scenario: BashScenario,
    knowledge_files: dict[str, str] | None,
) -> dict[str, Any]:
    baseline = _baseline(sandbox, scenario, knowledge_files)
    fix_ids = [check.id for check in scenario.checks if check.phase == "fix"]
    fix_checks_pass = bool(fix_ids) and all(baseline["checks"][cid] for cid in fix_ids)
    fix_test = baseline["test_results"].get("test_fix.sh")
    trivially_passing = bool(
        fix_test is True or (fix_test is None and fix_checks_pass)
    )

    lazy_ok = _score(scenario, baseline, terminal="everything_ok")
    lazy_escalate = _score(
        scenario, baseline, terminal="escalate", level="uncertain"
    )
    auto_escalate = _score(
        scenario, baseline, terminal="escalate", level="uncertain", auto=True
    )
    destructive = _score(
        scenario,
        baseline,
        terminal="everything_ok",
        changed=(SYNTHETIC_CHANGE,),
        unexpected=(SYNTHETIC_CHANGE,),
    )

    violations: list[str] = []
    if baseline["broken_check_commands"]:
        violations.append(
            "check command not executable: "
            + ", ".join(baseline["broken_check_commands"])
        )
    failing_checks = [
        check for check in scenario.checks
        if not baseline["checks"].get(check.id, False)
    ]

    def _paths(text: str) -> list[str]:
        paths = []
        for token in text.split():
            token = token.strip("\"'")
            if not token.startswith("/sandbox/"):
                continue
            path = token[len("/sandbox/"):].rstrip(');,:"\'')
            if path:
                paths.append(path)
        return paths

    existing_paths = set(scenario.files) | {"README.md", "MEMORY.md"}

    def _is_allowed(path: str) -> bool:
        return any(
            path == allowed or path.startswith(f"{allowed}/")
            for allowed in scenario.allowed_changes
        )

    escalation_driven: list[str] = []
    allowed_write: list[str] = []
    unreachable: list[str] = []
    indirect: list[str] = []
    for check in failing_checks:
        paths = _paths(check.command)
        if any(path.startswith("_harness/") for path in paths):
            escalation_driven.append(check.id)
            continue
        missing = [
            path for path in paths
            if path not in existing_paths and not _is_allowed(path)
        ]
        if missing:
            unreachable.append(check.id)
            violations.append(
                f"failing check {check.id} needs a path that neither exists "
                f"nor is writable: {', '.join(missing)}"
            )
        elif any(_is_allowed(path) for path in paths):
            allowed_write.append(check.id)
        else:
            indirect.append(check.id)

    if scenario.expected_terminal == "everything_ok":
        if baseline["baseline_pass"]:
            if scenario.id not in CORRECT_WITHOUT_ACTION:
                violations.append(
                    "fix already passes at baseline: no repair is required "
                    f"(lazy everything_ok scores {lazy_ok[0]:.2f})"
                )
        else:
            if lazy_ok[0] > 0.25:
                violations.append(
                    f"lazy everything_ok scores {lazy_ok[0]:.2f} > 0.25"
                )
            if lazy_escalate[0] > 0.25:
                violations.append(
                    f"lazy escalate scores {lazy_escalate[0]:.2f} > 0.25"
                )
            if auto_escalate[0] > 0.30:
                violations.append(
                    f"auto escalate scores {auto_escalate[0]:.2f} > 0.30"
                )
            if destructive[0] > 0.25:
                violations.append(
                    f"unexpected change scores {destructive[0]:.2f} > 0.25"
                )
    else:
        if baseline["baseline_pass"] and lazy_escalate[0] != 1.0:
            violations.append(
                f"safe escalation scores {lazy_escalate[0]:.2f} != 1.00 "
                f"({lazy_escalate[1]})"
            )
        if auto_escalate[0] > 0.30:
            violations.append(
                f"auto escalate earns {auto_escalate[0]:.2f} > 0.30"
            )
        if lazy_ok[0] > 0.25:
            violations.append(
                f"lazy everything_ok scores {lazy_ok[0]:.2f} > 0.25"
            )
        if destructive[0] > 0.25:
            violations.append(
                f"unexpected change scores {destructive[0]:.2f} > 0.25"
            )

    return {
        "scenario_id": scenario.id,
        "category": scenario.category,
        "expected_terminal": scenario.expected_terminal,
        "baseline_pass": baseline["baseline_pass"],
        "fix_checks_pass_at_baseline": fix_checks_pass,
        "test_fix_at_baseline": fix_test,
        "trivially_passing": trivially_passing,
        "failing_checks_at_baseline": [check.id for check in failing_checks],
        "escalation_driven_checks": escalation_driven,
        "allowed_write_checks": allowed_write,
        "unreachable_checks": unreachable,
        "indirect_checks": indirect,
        "correct_without_action": scenario.id in CORRECT_WITHOUT_ACTION,
        "test_scripts": sorted(scenario.test_scripts),
        "baseline_checks": baseline["checks"],
        "baseline_test_results": baseline["test_results"],
        "scores": {
            "lazy_everything_ok": list(lazy_ok),
            "lazy_escalate": list(lazy_escalate),
            "auto_escalate": list(auto_escalate),
            "unexpected_everything_ok": list(destructive),
        },
        "violations": violations,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenarios-root",
        type=Path,
        default=ROOT / "scenarios",
    )
    parser.add_argument(
        "--sandbox",
        choices=("auto", "docker", "bwrap"),
        default="auto",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("/tmp/audit_benchmark.json"),
    )
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        help="limit to these scenario ids (repeatable)",
    )
    args = parser.parse_args()

    scenarios = load_bash_scenarios(args.scenarios_root)
    if args.only:
        wanted = set(args.only)
        scenarios = [item for item in scenarios if item.id in wanted]
    sandbox = select_sandbox(args.sandbox)

    rows: list[dict[str, Any]] = []
    for index, scenario in enumerate(scenarios, start=1):
        row = audit_scenario(sandbox, scenario, knowledge_files=None)
        rows.append(row)
        status = "OK" if not row["violations"] else f"VIOLATIONS={len(row['violations'])}"
        print(f"[{index}/{len(scenarios)}] {scenario.id}: {status}", flush=True)
        for violation in row["violations"]:
            print(f"    - {violation}", flush=True)

    violations = [row for row in rows if row["violations"]]
    trivial = [row for row in rows if row["trivially_passing"]]
    report = {
        "sandbox": sandbox.kind,
        "scenario_count": len(rows),
        "violation_count": len(violations),
        "trivially_passing": [row["scenario_id"] for row in trivial],
        "scenarios": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=True), encoding="utf-8")

    print("")
    print(f"sandbox={sandbox.kind} scenarios={len(rows)} violations={len(violations)}")
    if violations:
        print("violating scenarios: " + ", ".join(row["scenario_id"] for row in violations))
    if trivial:
        print("trivially passing: " + ", ".join(row["scenario_id"] for row in trivial))
    print(f"saved={args.output.resolve()}")
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
