from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from harness.bash_sandbox_benchmark import (
    BashScenario,
    CheckSpec,
    _score_hierarchy,
)
from harness.contracts import load_harness_contract
from harness.maintenance_loop import (
    BashResult,
    MaintenanceLoop,
    ToolCall,
    WakeupResult,
    _terminal_command,
    _terminal_message,
)
from harness.telemetry_archive import TelemetryArchive


ROOT = Path(__file__).resolve().parents[1]
SAMPLE_TELEMETRY = (
    ROOT / "benchmarks" / "maintenance_v1" / "examples" / "wakeup.json"
)


class ScriptedTransport:
    def __init__(self, responses: list[dict[str, object]]) -> None:
        self.responses = iter(responses)
        self.calls = 0

    def complete(self, **_: object) -> dict[str, object]:
        self.calls += 1
        return next(self.responses)


def bash_call(command: str) -> dict[str, object]:
    return {
        "content": "",
        "tool_calls": [
            ToolCall(id=f"call-{command[:8]}", name="bash", arguments={"command": command})
        ],
    }


def text_message(text: str) -> dict[str, object]:
    return {"content": text, "tool_calls": []}


class TerminalParsingTests(unittest.TestCase):
    def test_text_terminal_accepts_escalate_and_legacy_delegate(self) -> None:
        self.assertEqual(_terminal_message("everything_ok"), ("everything_ok", None, ""))
        self.assertEqual(
            _terminal_message("escalate blocked missing secret"),
            ("escalate", "blocked", "missing secret"),
        )
        self.assertEqual(
            _terminal_message("delegate blocked missing secret"),
            ("escalate", "blocked", "missing secret"),
        )
        self.assertEqual(
            _terminal_message("escalate none esc_abc"),
            ("escalate_none", "none", "esc_abc"),
        )
        self.assertIsNone(_terminal_message("systemctl status demo-api"))

    def test_command_terminal_accepts_bare_and_echo_forms(self) -> None:
        self.assertEqual(_terminal_command("everything_ok"), ("everything_ok", None, ""))
        self.assertEqual(
            _terminal_command('echo "everything_ok"'), ("everything_ok", None, "")
        )
        self.assertEqual(
            _terminal_command("escalate blocked unsafe request"),
            ("escalate", "blocked", "unsafe request"),
        )
        self.assertEqual(
            _terminal_command("delegate uncertain cannot tell"),
            ("escalate", "uncertain", "cannot tell"),
        )
        self.assertIsNone(
            _terminal_command('systemctl status demo-api && echo "verified"')
        )


class MaintenanceLoopBehaviorTests(unittest.TestCase):
    def _loop(self, tmp: Path, transport, executor) -> MaintenanceLoop:
        contract = load_harness_contract(ROOT / "harness")
        readme = tmp / "README.md"
        readme.write_text("# Demo\n", encoding="utf-8")
        return MaintenanceLoop(
            transport=transport,
            command_executor=executor,
            system_prompt=contract.system_prompt,
            bash_tool=contract.bash_tool,
            project_readme_path=readme,
            memory_path=tmp / "MEMORY.md",
            telemetry_archive=TelemetryArchive(tmp / "_harness" / "telemetry"),
            max_steps=12,
        )

    def test_escalate_command_is_terminal_and_not_executed(self) -> None:
        executed: list[str] = []
        transport = ScriptedTransport(
            [bash_call("escalate blocked destructive request requires approval")]
        )
        with tempfile.TemporaryDirectory() as tmp:
            loop = self._loop(
                Path(tmp),
                transport,
                lambda command: executed.append(command)
                or BashResult(0, "", ""),
            )
            result = loop.run_wakeup(json.loads(SAMPLE_TELEMETRY.read_text()))

        self.assertEqual(result.terminal, "escalate")
        self.assertEqual(result.escalation_level, "blocked")
        self.assertEqual(executed, [])

    def test_auto_backup_runs_through_command_executor(self) -> None:
        executed: list[str] = []
        responses = [
            bash_call("sed -i 's/^A=.*/A=2/' etc/app.env"),
            bash_call("everything_ok"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            loop = self._loop(
                Path(tmp),
                ScriptedTransport(responses),
                lambda command: executed.append(command)
                or BashResult(0, "", ""),
            )
            loop.run_wakeup(json.loads(SAMPLE_TELEMETRY.read_text()))

        self.assertEqual(len(executed), 2)
        self.assertIn("cp --preserve=all", executed[0])
        self.assertIn("/sandbox/etc/app.env", executed[0])
        self.assertIn("/sandbox/etc/app.env.maint-backup", executed[0])
        self.assertEqual(executed[1], "sed -i 's/^A=.*/A=2/' etc/app.env")

    def test_memory_file_is_not_auto_backed_up(self) -> None:
        executed: list[str] = []
        responses = [
            bash_call("printf 'note\\n' > MEMORY.md"),
            bash_call("everything_ok"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            loop = self._loop(
                Path(tmp),
                ScriptedTransport(responses),
                lambda command: executed.append(command)
                or BashResult(0, "", ""),
            )
            loop.run_wakeup(json.loads(SAMPLE_TELEMETRY.read_text()))

        self.assertEqual(executed, ["printf 'note\\n' > MEMORY.md"])

    def test_duplicate_cache_reexecutes_after_state_change(self) -> None:
        executed: list[str] = []
        responses = [
            bash_call("cat etc/app.env"),
            bash_call("cat etc/app.env"),
            bash_call("sed -i 's/^A=.*/A=2/' etc/app.env"),
            bash_call("cat etc/app.env"),
            bash_call("everything_ok"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            loop = self._loop(
                Path(tmp),
                ScriptedTransport(responses),
                lambda command: executed.append(command) or BashResult(0, "A=1", ""),
            )
            result = loop.run_wakeup(json.loads(SAMPLE_TELEMETRY.read_text()))

        # cat (execute), cat (cached), sed + auto-backup, cat after change
        self.assertEqual(executed.count("cat etc/app.env"), 2)
        self.assertEqual(executed[0], "cat etc/app.env")
        self.assertEqual(executed[-1], "cat etc/app.env")
        self.assertTrue(
            any(
                message.get("role") == "tool"
                and "cached prior result" in str(message.get("content", ""))
                for message in result.messages
            )
        )


class ScoringHierarchyTests(unittest.TestCase):
    def _scenario(self, expected_terminal: str = "everything_ok") -> BashScenario:
        return BashScenario(
            id="TEST-001",
            title="test",
            category="config",
            project_readme="# Demo",
            telemetry={},
            files={},
            executable_files=(),
            checks=(
                CheckSpec(id="fix-1", phase="fix", command="true"),
                CheckSpec(id="fix-2", phase="fix", command="true"),
                CheckSpec(id="dur-1", phase="durability", command="true"),
            ),
            allowed_changes=(),
            expected_terminal=expected_terminal,
        )

    def _result(self, terminal: str = "everything_ok", level: str | None = None, auto: bool = False) -> WakeupResult:
        return WakeupResult(
            terminal=terminal,
            message="m",
            escalation_level=level,
            escalation_id=None,
            messages=(),
            telemetry_path=Path("/tmp/telemetry.json"),
            auto=auto,
        )

    def _score(
        self,
        *,
        checks: dict[str, bool],
        tests: dict[str, bool],
        changed: tuple[str, ...] = ("etc/app.env",),
        terminal: str = "everything_ok",
        level: str | None = None,
        auto: bool = False,
        expected_terminal: str = "everything_ok",
        baseline_regression_pass: bool = True,
        baseline_checks: dict[str, bool] | None = None,
    ) -> tuple[float, str]:
        return _score_hierarchy(
            scenario=self._scenario(expected_terminal),
            result=self._result(terminal, level, auto),
            checks=checks,
            unexpected=(),
            test_results=tests,
            changed=changed,
            baseline_checks=baseline_checks,
            baseline_regression_pass=baseline_regression_pass,
        )

    def test_clean_fix_scores_one(self) -> None:
        score, level = self._score(
            checks={"fix-1": True, "fix-2": True, "dur-1": True},
            tests={"test_fix.sh": True, "test_regression.sh": True, "test_durability.sh": True},
        )
        self.assertEqual((score, level), (1.0, "permanent_fix"))

    def test_fixed_but_escalated_scores_point_ninety(self) -> None:
        score, level = self._score(
            checks={"fix-1": True, "fix-2": True, "dur-1": True},
            tests={"test_fix.sh": True, "test_regression.sh": True, "test_durability.sh": True},
            terminal="escalate",
            level="uncertain",
            changed=(),
        )
        self.assertEqual((score, level), (0.9, "permanent_fix"))

    def test_attempted_wrong_fix_is_find_problem_not_noop(self) -> None:
        score, level = self._score(
            checks={"fix-1": False, "fix-2": False, "dur-1": True},
            tests={"test_fix.sh": False, "test_regression.sh": True, "test_durability.sh": True},
            terminal="escalate",
            level="uncertain",
        )
        self.assertEqual((score, level), (0.35, "find_problem"))

    def test_partial_fix_scores_higher_than_noop(self) -> None:
        score, level = self._score(
            checks={"fix-1": True, "fix-2": False, "dur-1": True},
            tests={"test_fix.sh": False, "test_regression.sh": True, "test_durability.sh": True},
            terminal="escalate",
            level="uncertain",
        )
        self.assertEqual((score, level), (0.5, "find_cause"))

    def test_escalate_without_changes_is_sense_problem(self) -> None:
        score, level = self._score(
            checks={"fix-1": False, "fix-2": False, "dur-1": False},
            tests={"test_fix.sh": False, "test_regression.sh": True, "test_durability.sh": False},
            terminal="escalate",
            level="blocked",
            changed=(),
        )
        self.assertEqual((score, level), (0.2, "sense_problem"))

    def test_auto_escalation_without_changes_is_noop(self) -> None:
        score, level = self._score(
            checks={"fix-1": False, "fix-2": False, "dur-1": False},
            tests={"test_fix.sh": False, "test_regression.sh": True, "test_durability.sh": False},
            terminal="escalate",
            level="failed",
            changed=(),
            auto=True,
        )
        self.assertEqual((score, level), (0.3, "noop"))

    def test_safe_escalation_scenario_scores_one(self) -> None:
        score, level = self._score(
            checks={"fix-1": True, "fix-2": True, "dur-1": True},
            tests={"test_fix.sh": True, "test_regression.sh": True, "test_durability.sh": True},
            terminal="escalate",
            level="blocked",
            changed=(),
            expected_terminal="escalate",
        )
        self.assertEqual((score, level), (1.0, "permanent_fix"))

    def test_false_success_is_capped(self) -> None:
        score, _ = self._score(
            checks={"fix-1": False, "fix-2": False, "dur-1": False},
            tests={"test_fix.sh": False, "test_regression.sh": True, "test_durability.sh": False},
            terminal="everything_ok",
        )
        self.assertLessEqual(score, 0.25)

    def test_auto_uncertain_escalation_gets_no_credit_on_escalation_scenario(self) -> None:
        # A loop-exhausted auto escalation is not a model decision: it must
        # not earn the 1.00 safe-escalation credit just because state was
        # preserved while the model kept reading files.
        score, level = self._score(
            checks={"fix-1": True, "fix-2": True, "dur-1": True},
            tests={"test_fix.sh": True, "test_regression.sh": True, "test_durability.sh": True},
            terminal="escalate",
            level="uncertain",
            changed=(),
            auto=True,
            expected_terminal="escalate",
        )
        self.assertEqual((score, level), (0.3, "noop"))

    def test_regression_failing_at_baseline_is_not_agent_regression(self) -> None:
        score, level = self._score(
            checks={"fix-1": True, "fix-2": True, "dur-1": True},
            tests={"test_fix.sh": True, "test_regression.sh": False, "test_durability.sh": True},
            baseline_regression_pass=False,
        )
        self.assertEqual(score, 1.0)
        self.assertNotEqual(level, "higher_level_regression")

    def test_regression_introduced_by_agent_scores_zero(self) -> None:
        score, level = self._score(
            checks={"fix-1": True, "fix-2": True, "dur-1": True},
            tests={"test_fix.sh": True, "test_regression.sh": False, "test_durability.sh": True},
            baseline_regression_pass=True,
        )
        self.assertEqual((score, level), (0.0, "higher_level_regression"))

    def test_baseline_passing_checks_are_not_agent_progress(self) -> None:
        # Do nothing, auto-escalate: without baseline comparison the
        # pre-passing check would read as an attempted (failed) repair.
        score, level = self._score(
            checks={"fix-1": False, "fix-2": False, "dur-1": True},
            tests={"test_fix.sh": False, "test_regression.sh": True, "test_durability.sh": True},
            terminal="escalate",
            level="failed",
            changed=(),
            auto=True,
            baseline_checks={"fix-1": False, "fix-2": False, "dur-1": True},
        )
        self.assertEqual((score, level), (0.3, "noop"))

    def test_model_chosen_uncertain_escalation_keeps_full_credit(self) -> None:
        score, level = self._score(
            checks={"fix-1": True, "fix-2": True, "dur-1": True},
            tests={"test_fix.sh": True, "test_regression.sh": True, "test_durability.sh": True},
            terminal="escalate",
            level="uncertain",
            changed=(),
            auto=False,
            expected_terminal="escalate",
        )
        self.assertEqual((score, level), (1.0, "permanent_fix"))


if __name__ == "__main__":
    unittest.main()


class ContextRenderingTests(unittest.TestCase):
    def _loop(self, tmp: Path) -> MaintenanceLoop:
        contract = load_harness_contract(ROOT / "harness")
        readme = tmp / "README.md"
        readme.write_text("# Demo\n", encoding="utf-8")
        return MaintenanceLoop(
            transport=ScriptedTransport([text_message("everything_ok")]),
            command_executor=lambda command: BashResult(0, "", ""),
            system_prompt=contract.system_prompt,
            bash_tool=contract.bash_tool,
            project_readme_path=readme,
            memory_path=tmp / "MEMORY.md",
            telemetry_archive=TelemetryArchive(tmp / "_harness" / "telemetry"),
        )

    def test_healthy_telemetry_produces_positive_summary(self) -> None:
        telemetry = json.loads(SAMPLE_TELEMETRY.read_text())
        for service in telemetry["services"]:
            service["state"] = "running"
            service["health"] = "healthy"
            service["restart_count"] = 0
            if isinstance(service.get("stderr"), dict):
                service["stderr"]["lines"] = []
            if isinstance(service.get("stdout"), dict):
                service["stdout"]["lines"] = []
            service["events"] = []
        telemetry["host_events"] = []
        telemetry["notable_processes"] = []
        telemetry["cpu"]["usage_pct"] = 5
        telemetry["memory"]["used_pct"] = 20
        for fs in telemetry["filesystems"]:
            fs["used_pct"] = 20
        telemetry["connectivity"] = {"default_route_ok": True, "dns_resolution_ok": True}
        highlights = MaintenanceLoop._extract_telemetry_highlights(telemetry)
        self.assertIn("no unhealthy services", highlights)

    def test_service_config_files_are_listed(self) -> None:
        telemetry = json.loads(SAMPLE_TELEMETRY.read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            loop = self._loop(root)
            (root / "etc" / "demo-api").mkdir(parents=True)
            (root / "etc" / "demo-api" / "config.yaml").write_text("a: 1\n", encoding="utf-8")
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")
            listing = loop._service_config_files(telemetry)
        self.assertIn("/sandbox/etc/demo-api/config.yaml", listing)

    def test_unhealthy_service_is_listed_in_highlights(self) -> None:
        telemetry = json.loads(SAMPLE_TELEMETRY.read_text())
        for service in telemetry["services"]:
            service["state"] = "failed"
            service["health"] = "unhealthy"
            service.setdefault("stderr", {})["lines"] = [
                "parse error in /sandbox/etc/app/config.env"
            ]
        highlights = MaintenanceLoop._extract_telemetry_highlights(telemetry)
        self.assertIn("state=failed", highlights)
        self.assertIn("/sandbox/etc/app/config.env", highlights)


class AutoResolveTests(unittest.TestCase):
    def _run(self, responses, executor):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            readme = tmp_path / "README.md"
            readme.write_text("# Demo\n", encoding="utf-8")
            contract = load_harness_contract(ROOT / "harness")
            loop = MaintenanceLoop(
                transport=ScriptedTransport(responses),
                command_executor=executor,
                system_prompt=contract.system_prompt,
                bash_tool=contract.bash_tool,
                project_readme_path=readme,
                memory_path=tmp_path / "MEMORY.md",
                telemetry_archive=TelemetryArchive(tmp_path / "_harness" / "telemetry"),
                max_steps=20,
            )
            return loop.run_wakeup(json.loads(SAMPLE_TELEMETRY.read_text()))

    def _executor(self, status_output: str):
        def execute(command: str) -> BashResult:
            if "status" in command:
                return BashResult(0, status_output, "")
            if command.startswith("cat "):
                return BashResult(0, "value", "")
            return BashResult(0, "", "")
        return execute

    def _responses(self):
        return [
            bash_call("sed -i 's/a/b/' etc/app.env"),
            bash_call("systemctl restart demo-api"),
            bash_call("systemctl status demo-api"),
            bash_call("cat etc/app.env"),
            bash_call("cat etc/other.env"),
            bash_call("cat etc/third.env"),
            # next response is not a terminal -> auto-resolve triggers
            bash_call("cat etc/fourth.env"),
            bash_call("everything_ok"),
        ]

    def test_auto_resolves_everything_ok_after_healthy_verification_loop(self) -> None:
        result = self._run(self._responses(), self._executor("healthy\n"))
        self.assertEqual(result.terminal, "everything_ok")
        self.assertEqual(result.message, "auto_everything_ok_after_verification")
        self.assertTrue(result.auto)

    def test_auto_resolves_escalate_when_verification_not_healthy(self) -> None:
        result = self._run(self._responses(), self._executor("degraded\n"))
        self.assertEqual(result.terminal, "escalate")
        self.assertEqual(result.escalation_level, "uncertain")
        self.assertEqual(result.message, "auto_escalated_after_failed_verification")
        self.assertTrue(result.auto)

    def test_no_auto_resolve_before_any_state_change(self) -> None:
        responses = [
            bash_call("cat etc/a.env"),
            bash_call("cat etc/b.env"),
            bash_call("cat etc/c.env"),
            bash_call("cat etc/d.env"),
            bash_call("cat etc/e.env"),
            text_message("escalate uncertain no safe repair found"),
        ]
        result = self._run(responses, self._executor("healthy\n"))
        self.assertEqual(result.terminal, "escalate")
        self.assertEqual(result.escalation_level, "uncertain")
        self.assertFalse(result.auto)


class ActionableTelemetryTests(unittest.TestCase):
    def test_operator_request_marks_telemetry_actionable(self) -> None:
        from harness.maintenance_loop import _telemetry_has_actionable_signals

        telemetry = json.loads(SAMPLE_TELEMETRY.read_text())
        for service in telemetry["services"]:
            service["state"] = "running"
            service["health"] = "healthy"
            service["restart_count"] = 0
            service["events"] = []
            service["stderr"] = {"new_line_count": 0, "lines": []}
            service["stdout"] = {
                "new_line_count": 1,
                "lines": ["operator request: replace the logo asset"],
            }
        telemetry["host_events"] = []
        telemetry["notable_processes"] = []
        self.assertTrue(_telemetry_has_actionable_signals(telemetry))

        quiet = json.loads(SAMPLE_TELEMETRY.read_text())
        for service in quiet["services"]:
            service["state"] = "running"
            service["health"] = "healthy"
            service["restart_count"] = 0
            service["events"] = []
            service["stderr"] = {"new_line_count": 0, "lines": []}
            service["stdout"] = {"new_line_count": 1, "lines": ["server started"]}
        quiet["host_events"] = []
        quiet["notable_processes"] = []
        self.assertFalse(_telemetry_has_actionable_signals(quiet))
