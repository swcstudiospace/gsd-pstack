"""Circuit breaker for workflow stacks (phase 48).

Pins the state machine (closed / open / half_open), the atomic confined state
file, the result-file contract and the CLI exit codes against the real stack
resource and a fixture repo.
Run: python3 -m unittest tests.test_workflow_stack_breaker
"""

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from typing import Any, cast
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"

T0 = "2026-12-16T12:00:00Z"
T1 = "2026-12-16T12:01:00Z"
T2 = "2026-12-16T12:02:00Z"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("test_wsb_workflow_stack", SCRIPTS / "workflow_stack.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ws = _load()


def _ts(text: str) -> datetime:
    return datetime.strptime(text, ws.TIME_FMT).replace(tzinfo=timezone.utc)


def _plus(text: str, seconds: float) -> str:
    later = _ts(text) + timedelta(seconds=seconds)
    return cast("str", ws.format_time(later))


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class Fixture:
    """Temp repo: two-tool registry, resource files, a two-step stack."""

    def __init__(self, *, threshold: int = 2, cooldown: int = 60) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        for rel in (
            "plugins/pstack/skills/poteto-mode/playbooks/feature.md",
            "gsd-core/gsd-core/workflows/plan-phase.md",
            "plugins/cursor-team-kit/skills/review-and-ship/SKILL.md",
        ):
            _write(self.repo / rel, f"# {rel}\n")
        tools: list[dict[str, Any]] = []
        for name in ("alpha-tool", "beta-tool"):
            tools.append(
                {
                    "name": name,
                    "kind": "task",
                    "suite_entry": None,
                    "workflow": f"{name} workflow",
                    "subagent": "single worker",
                    "skills": [],
                    "cues": [],
                    "verification": {
                        "playbooks": ["plugins/pstack/skills/poteto-mode/playbooks/feature.md"],
                        "artefacts": [],
                        "done_check": "done",
                        "ww_task": None,
                    },
                    "termination": "terminates",
                    "failure": "parks",
                    "coverage": "covered",
                    "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md#alpha"},
                    "state_dir": f".gsd/{name}",
                }
            )
        _write(self.repo / ws.REGISTRY_REL, json.dumps({"registry_version": 1, "tools": tools}))
        self.stack = {
            "schema_version": 1,
            "id": "alpha-stack",
            "title": "Alpha stack",
            "goal": "exercise the breaker",
            "when": "a fixture run",
            "steps": [{"tool": "alpha-tool", "role": "first"}, {"tool": "beta-tool", "role": "second"}],
            "breaker": {"failure_threshold": threshold, "cooldown_seconds": cooldown},
            "resources": [{"kind": "gsd-workflow", "path": "gsd-core/gsd-core/workflows/plan-phase.md"}],
        }
        _write(self.repo / ws.STACKS_REL / "alpha-stack.json", json.dumps(self.stack))
        self.state_dir = self.repo / "state"

    def cleanup(self) -> None:
        self._tmp.cleanup()


def _passing() -> dict[str, Any]:
    return {
        "stack": "alpha-stack",
        "steps": [
            {"index": 1, "tool": "alpha-tool", "ok": True, "evidence": "step 1 ok"},
            {"index": 2, "tool": "beta-tool", "ok": True, "run_id": "run-1"},
        ],
    }


def _failing() -> dict[str, Any]:
    return {
        "stack": "alpha-stack",
        "steps": [
            {"index": 1, "tool": "alpha-tool", "ok": True},
            {"index": 2, "tool": "beta-tool", "ok": False, "evidence": "boom"},
        ],
    }


class Case(unittest.TestCase):
    threshold = 2
    cooldown = 60

    def setUp(self) -> None:
        self.fix = Fixture(threshold=self.threshold, cooldown=self.cooldown)
        self.addCleanup(self.fix.cleanup)
        self.repo = self.fix.repo

    def cli(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ws.main(["--repo", str(self.repo), *argv])
        return code, out.getvalue(), err.getvalue()

    def record(self, results: object, now: str, *extra: str) -> tuple[int, Any, str]:
        path = self.repo / "results.json"
        if isinstance(results, str):
            path.write_text(results, encoding="utf-8")
        else:
            path.write_text(json.dumps(results), encoding="utf-8")
        code, out, err = self.cli(
            "record",
            "--stack",
            "alpha-stack",
            "--results",
            str(path),
            "--now",
            now,
            "--state-dir",
            str(self.fix.state_dir),
            *extra,
        )
        payload = json.loads(out) if out.strip() else None
        return code, payload, err

    def check(self, now: str) -> tuple[int, Any, str]:
        code, out, err = self.cli(
            "check", "--stack", "alpha-stack", "--now", now, "--state-dir", str(self.fix.state_dir)
        )
        payload = json.loads(out) if out.strip() else None
        return code, payload, err

    def state_file(self) -> Path:
        return self.fix.state_dir / "alpha-stack" / "breaker.json"

    def stored(self) -> Any:
        return json.loads(self.state_file().read_text(encoding="utf-8"))


class TestTransitions(Case):
    def test_initial_state_is_closed_and_admits(self) -> None:
        code, out, _ = self.cli("state", "--stack", "alpha-stack", "--state-dir", str(self.fix.state_dir))
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["state"], "closed")
        self.assertEqual(payload["consecutive_failures"], 0)
        self.assertEqual(payload["trips"], 0)
        code, checked, _ = self.check(T0)
        self.assertEqual(code, 0)
        self.assertTrue(checked["allowed"])
        self.assertFalse(checked["probe"])
        self.assertEqual(checked["state"], "closed")
        self.assertFalse(self.state_file().exists())

    def test_pass_keeps_closed_and_writes_state(self) -> None:
        code, verdict, _ = self.record(_passing(), T0)
        self.assertEqual(code, 0)
        self.assertTrue(verdict["admitted"])
        self.assertTrue(verdict["passed"])
        self.assertFalse(verdict["probe"])
        self.assertEqual(verdict["state"], "closed")
        stored = self.stored()
        self.assertEqual(stored["schema_version"], 1)
        self.assertEqual(stored["stack"], "alpha-stack")
        self.assertEqual(stored["state"], "closed")
        self.assertEqual(stored["consecutive_failures"], 0)
        self.assertIsNone(stored["opened_at"])
        self.assertEqual(stored["last_run_at"], T0)
        self.assertEqual(stored["last_outcome"], "pass")

    def test_failure_opens_at_threshold_with_retry_at(self) -> None:
        code, verdict, _ = self.record(_failing(), T0)
        self.assertEqual(code, 0)
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["state"], "closed")
        self.assertEqual(verdict["consecutive_failures"], 1)
        code, verdict, _ = self.record(_failing(), T1)
        self.assertEqual(code, 0)
        self.assertEqual(verdict["state"], "open")
        self.assertEqual(verdict["consecutive_failures"], 2)
        self.assertEqual(verdict["trips"], 1)
        self.assertEqual(verdict["opened_at"], T1)
        self.assertEqual(verdict["retry_at"], _plus(T1, 60))
        stored = self.stored()
        self.assertEqual(stored["state"], "open")
        self.assertEqual(stored["opened_at"], T1)

    def test_pass_resets_consecutive_failures(self) -> None:
        self.record(_failing(), T0)
        code, verdict, _ = self.record(_passing(), T1)
        self.assertEqual(code, 0)
        self.assertEqual(verdict["consecutive_failures"], 0)
        code, verdict, _ = self.record(_failing(), T2)
        self.assertEqual(code, 0)
        self.assertEqual(verdict["state"], "closed")
        self.assertEqual(verdict["consecutive_failures"], 1)

    def test_open_fails_fast_and_writes_nothing(self) -> None:
        self.record(_failing(), T0)
        self.record(_failing(), T1)
        before = self.state_file().read_bytes()
        code, verdict, _ = self.record(_passing(), _plus(T1, 59))
        self.assertEqual(code, 3)
        self.assertFalse(verdict["admitted"])
        self.assertEqual(verdict["state"], "open")
        self.assertEqual(verdict["retry_at"], _plus(T1, 60))
        self.assertEqual(self.state_file().read_bytes(), before)
        code, checked, _ = self.check(_plus(T1, 59))
        self.assertEqual(code, 3)
        self.assertFalse(checked["allowed"])
        self.assertEqual(checked["retry_at"], _plus(T1, 60))

    def test_half_open_probe_closes_on_pass(self) -> None:
        self.record(_failing(), T0)
        self.record(_failing(), T1)
        code, checked, _ = self.check(_plus(T1, 60))
        self.assertEqual(code, 0)
        self.assertTrue(checked["allowed"])
        self.assertTrue(checked["probe"])
        self.assertEqual(checked["state"], "half_open")
        code, verdict, _ = self.record(_passing(), _plus(T1, 60))
        self.assertEqual(code, 0)
        self.assertTrue(verdict["admitted"])
        self.assertTrue(verdict["probe"])
        self.assertEqual(verdict["state"], "closed")
        self.assertEqual(verdict["closes"], 1)
        self.assertEqual(verdict["consecutive_failures"], 0)
        stored = self.stored()
        self.assertEqual(stored["state"], "closed")
        self.assertIsNone(stored["opened_at"])
        self.assertEqual(stored["trips"], 1)
        self.assertEqual(stored["closes"], 1)
        code, verdict, _ = self.record(_passing(), _plus(T1, 120))
        self.assertEqual(verdict["closes"], 1)
        self.assertFalse(verdict["probe"])

    def test_half_open_probe_reopens_on_fail(self) -> None:
        self.record(_failing(), T0)
        self.record(_failing(), T1)
        probe_at = _plus(T1, 60)
        code, verdict, _ = self.record(_failing(), probe_at)
        self.assertEqual(code, 0)
        self.assertTrue(verdict["probe"])
        self.assertEqual(verdict["state"], "open")
        self.assertEqual(verdict["trips"], 2)
        self.assertEqual(verdict["opened_at"], probe_at)
        self.assertEqual(verdict["retry_at"], _plus(probe_at, 60))
        code, checked, _ = self.check(_plus(probe_at, 59))
        self.assertEqual(code, 3)
        code, checked, _ = self.check(_plus(probe_at, 60))
        self.assertEqual(code, 0)
        self.assertTrue(checked["probe"])

    def test_state_command_reports_stored_state(self) -> None:
        self.record(_failing(), T0)
        self.record(_failing(), T1)
        code, out, _ = self.cli("state", "--stack", "alpha-stack", "--state-dir", str(self.fix.state_dir))
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["state"], "open")
        self.assertEqual(payload["opened_at"], T1)
        self.assertEqual(payload["last_outcome"], "fail")
        self.assertEqual(payload["last_run_at"], T1)

    def test_file_is_atomic_and_has_no_tmp_left(self) -> None:
        self.record(_passing(), T0)
        files = sorted(p.name for p in self.state_file().parent.iterdir())
        self.assertEqual(files, ["breaker.json", "breaker.lock"])
        text = self.state_file().read_text(encoding="utf-8")
        self.assertTrue(text.endswith("\n"))
        self.assertEqual(json.loads(text)["stack"], "alpha-stack")


class TestRecordDurability(Case):
    def test_record_holds_the_breaker_lock_from_load_to_save(self) -> None:
        # Otherwise two concurrent failures could be counted as one.
        lock = self.state_file().with_name("breaker.lock")
        held: list[bool] = []

        def probing(real: Callable[..., object]) -> Callable[..., object]:
            def call(*args: object) -> object:
                try:
                    with ws.fsio.locked(lock, blocking=False):
                        held.append(False)
                except ws.fsio.LockBusy:
                    held.append(True)
                return real(*args)

            return call

        with (
            mock.patch.object(ws, "load_breaker", probing(ws.load_breaker)),
            mock.patch.object(ws, "save_breaker", probing(ws.save_breaker)),
        ):
            code, _, err = self.record(_failing(), T0)
        self.assertEqual((code, held), (0, [True, True]), err)

    def test_saved_state_is_fsynced_and_world_readable(self) -> None:
        with mock.patch.object(ws.fsio.os, "fsync", wraps=os.fsync) as fsync:
            self.record(_failing(), T0)
        fsync.assert_called()
        self.assertEqual(self.state_file().stat().st_mode & 0o777, 0o644)

    def test_a_symlinked_breaker_lock_is_refused(self) -> None:
        lock = self.state_file().with_name("breaker.lock")
        lock.parent.mkdir(parents=True)
        target = self.repo / "victim"
        lock.symlink_to(target)
        code, _, err = self.record(_failing(), T0)
        self.assertEqual(code, 1, err)
        self.assertFalse(target.exists())
        self.assertFalse(self.state_file().exists())


class TestInstantBreaker(Case):
    threshold = 1
    cooldown = 0

    def test_threshold_one_and_zero_cooldown(self) -> None:
        code, verdict, _ = self.record(_failing(), T0)
        self.assertEqual(code, 0)
        self.assertEqual(verdict["state"], "open")
        self.assertEqual(verdict["trips"], 1)
        self.assertEqual(verdict["retry_at"], T0)
        code, checked, _ = self.check(T0)
        self.assertEqual(code, 0)
        self.assertTrue(checked["probe"])
        self.assertEqual(checked["state"], "half_open")


class TestResultValidation(Case):
    def test_full_run_requires_ordered_indices_and_tools(self) -> None:
        bad_cases = [
            {"steps": _passing()["steps"][:1]},
            {"steps": list(reversed(_passing()["steps"]))},
            {"steps": [{"index": 1, "tool": "beta-tool", "ok": True}, {"index": 2, "tool": "beta-tool", "ok": True}]},
            {"steps": [{"index": 0, "tool": "alpha-tool", "ok": True}, {"index": 2, "tool": "beta-tool", "ok": True}]},
            {
                "steps": [
                    {"index": True, "tool": "alpha-tool", "ok": True},
                    {"index": 2, "tool": "beta-tool", "ok": True},
                ]
            },
            {"steps": [{"index": 1, "tool": "alpha-tool", "ok": "yes"}]},
            {"steps": [{"index": 1, "tool": "alpha-tool", "ok": True, "evidence": "x" * 501}]},
            {"steps": [{"index": 1, "tool": "alpha-tool", "ok": True, "evidence": 5}]},
            {"steps": [{"index": 1, "tool": "alpha-tool", "ok": True, "run_id": ""}]},
            {"steps": [{"index": 1, "tool": "alpha-tool", "ok": True, "run_id": "x" * 101}]},
            {"steps": [{"index": 1, "tool": "alpha-tool", "ok": True, "extra": 1}]},
            {
                "steps": [
                    {"index": 1, "tool": "alpha-tool", "ok": True},
                    {"index": 2, "tool": "beta-tool", "ok": True},
                    {"index": 3, "tool": "beta-tool", "ok": True},
                ]
            },
            {"steps": [{"index": 1, "tool": "alpha-tool", "ok": False}, {"index": 2, "tool": "beta-tool", "ok": True}]},
            {"steps": []},
            {"stack": "other-stack", "steps": _passing()["steps"]},
            {"steps": [_passing()["steps"][0], _passing()["steps"][1], "x"]},
            {"steps": [_passing()["steps"][0], {"index": 2, "tool": "beta-tool"}]},
            {"steps": _passing()["steps"], "extra": 1},
            [],
            "not-an-object",
        ]
        for bad in bad_cases:
            with self.subTest(bad=bad):
                code, _payload, err = self.record(bad, T0)
                self.assertEqual(code, 1, (bad, err))
                self.assertIn("error", json.loads(err))
                self.assertFalse(self.state_file().exists())
        code, _payload, err = self.record("{not json", T0)
        self.assertEqual(code, 1)
        self.assertIn("not valid JSON", json.loads(err)["error"])

    def test_valid_prefix_and_full_run_are_accepted(self) -> None:
        code, verdict, _ = self.record(_failing(), T0)
        self.assertEqual(code, 0)
        self.assertFalse(verdict["passed"])
        code, verdict, _ = self.record(_passing(), T1)
        self.assertEqual(code, 0)
        self.assertTrue(verdict["passed"])

    def test_one_step_failure_is_accepted(self) -> None:
        one = {
            "stack": "alpha-stack",
            "steps": [{"index": 1, "tool": "alpha-tool", "ok": False, "evidence": "step 1 broke"}],
        }
        code, verdict, _ = self.record(one, T0)
        self.assertEqual(code, 0)
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["consecutive_failures"], 1)


class TestStateSafety(Case):
    def test_corrupt_state_is_refused_and_not_overwritten(self) -> None:
        self.state_file().parent.mkdir(parents=True, exist_ok=True)
        self.state_file().write_text("{broken", encoding="utf-8")
        before = self.state_file().read_bytes()
        code, out, err = self.cli("state", "--stack", "alpha-stack", "--state-dir", str(self.fix.state_dir))
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("not valid JSON", json.loads(err)["error"])
        code, _payload, err = self.record(_passing(), T0)
        self.assertEqual(code, 1)
        self.assertIn("not valid JSON", json.loads(err)["error"])
        self.assertEqual(self.state_file().read_bytes(), before)

    def test_invalid_state_shape_is_refused(self) -> None:
        cases = [
            {
                "schema_version": 2,
                "stack": "alpha-stack",
                "state": "closed",
                "consecutive_failures": 0,
                "opened_at": None,
                "trips": 0,
                "closes": 0,
                "last_run_at": None,
                "last_outcome": None,
            },
            {
                "schema_version": 1,
                "stack": "other-stack",
                "state": "closed",
                "consecutive_failures": 0,
                "opened_at": None,
                "trips": 0,
                "closes": 0,
                "last_run_at": None,
                "last_outcome": None,
            },
            {
                "schema_version": 1,
                "stack": "alpha-stack",
                "state": "weird",
                "consecutive_failures": 0,
                "opened_at": None,
                "trips": 0,
                "closes": 0,
                "last_run_at": None,
                "last_outcome": None,
            },
            {
                "schema_version": 1,
                "stack": "alpha-stack",
                "state": "open",
                "consecutive_failures": 0,
                "opened_at": None,
                "trips": 0,
                "closes": 0,
                "last_run_at": None,
                "last_outcome": None,
            },
            {
                "schema_version": 1,
                "stack": "alpha-stack",
                "state": "closed",
                "consecutive_failures": True,
                "opened_at": None,
                "trips": 0,
                "closes": 0,
                "last_run_at": None,
                "last_outcome": None,
            },
            {
                "schema_version": 1,
                "stack": "alpha-stack",
                "state": "closed",
                "consecutive_failures": -1,
                "opened_at": None,
                "trips": 0,
                "closes": 0,
                "last_run_at": "not-a-time",
                "last_outcome": None,
            },
            {
                "schema_version": 1,
                "stack": "alpha-stack",
                "state": "closed",
                "consecutive_failures": 0,
                "opened_at": None,
                "trips": 0,
                "closes": 0,
                "last_run_at": None,
                "last_outcome": "maybe",
            },
            {
                "schema_version": 1,
                "stack": "alpha-stack",
                "state": "closed",
                "consecutive_failures": 0,
                "opened_at": None,
                "trips": 0,
                "closes": 0,
                "last_run_at": None,
                "last_outcome": None,
                "extra": 1,
            },
        ]
        for state in cases:
            self.state_file().parent.mkdir(parents=True, exist_ok=True)
            self.state_file().write_text(json.dumps(state), encoding="utf-8")
            with self.subTest(state=state):
                code, out, err = self.cli("state", "--stack", "alpha-stack", "--state-dir", str(self.fix.state_dir))
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertIn("breaker state invalid", json.loads(err)["error"])
                problems = ws.validate_breaker_state(state, "alpha-stack")
                self.assertTrue(problems)

    def test_bad_stack_id_is_refused(self) -> None:
        for bad in ("../x", "Upper", "a" * 65, ""):
            with self.subTest(bad=bad):
                code, out, err = self.cli("state", "--stack", bad, "--state-dir", str(self.fix.state_dir))
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertIn("invalid stack id", json.loads(err)["error"])

    def test_symlinked_state_file_is_refused(self) -> None:
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        target = Path(outside.name) / "target.json"
        target.write_text(json.dumps(ws.initial_state("alpha-stack")), encoding="utf-8")
        before = target.read_bytes()
        self.state_file().parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, self.state_file())
        code, _out, err = self.cli("state", "--stack", "alpha-stack", "--state-dir", str(self.fix.state_dir))
        self.assertEqual(code, 1)
        self.assertIn("symlink", json.loads(err)["error"])
        code, _payload, _err = self.record(_passing(), T0)
        self.assertEqual(code, 1)
        self.assertEqual(target.read_bytes(), before)

    def test_symlinked_stack_dir_escaping_state_dir_is_refused(self) -> None:
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        self.fix.state_dir.mkdir(parents=True, exist_ok=True)
        os.symlink(Path(outside.name), self.fix.state_dir / "alpha-stack")
        code, _out, err = self.cli("state", "--stack", "alpha-stack", "--state-dir", str(self.fix.state_dir))
        self.assertEqual(code, 1)
        self.assertIn("escapes the state directory", json.loads(err)["error"])
        self.assertEqual(list(Path(outside.name).iterdir()), [])

    def test_bad_now_is_usage_error(self) -> None:
        for bad in (
            "2026-12-16 12:00:00",
            "2026-12-16T12:00:00",
            "2026-12-16T12:00:00+00:00",
            "2026-13-01T00:00:00Z",
            "yesterday",
        ):
            with self.subTest(now=bad):
                code, out, err = self.cli(
                    "check", "--stack", "alpha-stack", "--now", bad, "--state-dir", str(self.fix.state_dir)
                )
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                self.assertIn("UTC", json.loads(err)["error"])
        code, _payload, err = self.record(_passing(), "bad-time")
        self.assertEqual(code, 2)
        self.assertIn("UTC", json.loads(err)["error"])
        self.assertFalse(self.state_file().exists())

    def test_unreadable_results_and_unknown_stack(self) -> None:
        code, out, err = self.cli(
            "record",
            "--stack",
            "alpha-stack",
            "--results",
            str(self.repo / "missing.json"),
            "--now",
            T0,
            "--state-dir",
            str(self.fix.state_dir),
        )
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("unreadable", json.loads(err)["error"])
        code, _out, err = self.cli("check", "--stack", "nope", "--now", T0, "--state-dir", str(self.fix.state_dir))
        self.assertEqual(code, 1)
        self.assertIn("unknown stack 'nope'", json.loads(err)["error"])


class TestPureFunctions(unittest.TestCase):
    def test_parse_and_format_time(self) -> None:
        parsed = ws.parse_time(T0)
        self.assertEqual(ws.format_time(parsed), T0)
        self.assertEqual(parsed.tzinfo, timezone.utc)
        for bad in (
            None,
            123,
            "2026-12-16T12:00:00",
            "2026-12-16 12:00:00Z",
            "2026-12-16t12:00:00z",
            "2026-02-30T00:00:00Z",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ws.StackError):
                    ws.parse_time(bad)

    def test_stored_half_open_is_a_probe(self) -> None:
        state = ws.initial_state("alpha-stack")
        state["state"] = "half_open"
        result = ws.check_breaker({"failure_threshold": 2, "cooldown_seconds": 60}, state, T0)
        self.assertTrue(result["allowed"])
        self.assertTrue(result["probe"])
        self.assertEqual(result["state"], "half_open")
        new, verdict = ws.apply_results(
            {"failure_threshold": 2, "cooldown_seconds": 60},
            state,
            {"id": "alpha-stack", "steps": [{"tool": "alpha-tool"}]},
            [{"index": 1, "tool": "alpha-tool", "ok": True}],
            T0,
        )
        self.assertEqual(new["state"], "closed")
        self.assertEqual(new["closes"], 1)
        self.assertTrue(verdict["probe"])


class TestRealStack(Case):
    def test_real_plan_build_ship_stack_breaker_roundtrip(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state_dir = Path(tmp.name)
        steps = [
            {"index": i, "tool": tool, "ok": True}
            for i, tool in enumerate(["plan-forge", "execute-wave", "verify-uat", "ci-ship"], 1)
        ]
        results = self.repo / "real-results.json"
        results.write_text(json.dumps({"stack": "plan-build-ship", "steps": steps}), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ws.main(
                [
                    "--repo",
                    str(REPO_ROOT),
                    "record",
                    "--stack",
                    "plan-build-ship",
                    "--results",
                    str(results),
                    "--now",
                    T0,
                    "--state-dir",
                    str(state_dir),
                ]
            )
        self.assertEqual(code, 0, err.getvalue())
        verdict = json.loads(out.getvalue())
        self.assertTrue(verdict["passed"])
        self.assertEqual(verdict["state"], "closed")
        stored = json.loads((state_dir / "plan-build-ship" / "breaker.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["state"], "closed")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ws.main(
                [
                    "--repo",
                    str(REPO_ROOT),
                    "check",
                    "--stack",
                    "plan-build-ship",
                    "--now",
                    T1,
                    "--state-dir",
                    str(state_dir),
                ]
            )
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out.getvalue())["allowed"])


class TestWallClockDefault(Case):
    def test_check_and_record_default_now_to_current_utc(self) -> None:
        code, out, err = self.cli("check", "--stack", "alpha-stack", "--state-dir", str(self.fix.state_dir))
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["allowed"])
        self.assertEqual(payload["state"], "closed")

        results = self.repo / "results.json"
        results.write_text(
            json.dumps(
                {
                    "stack": "alpha-stack",
                    "steps": [{"index": 1, "tool": "alpha-tool", "ok": False}],
                }
            ),
            encoding="utf-8",
        )
        code, out, err = self.cli(
            "record", "--stack", "alpha-stack", "--results", str(results), "--state-dir", str(self.fix.state_dir)
        )
        self.assertEqual(code, 0, err)
        verdict = json.loads(out)
        self.assertFalse(verdict["passed"])
        stored = self.stored()
        self.assertEqual(stored["last_outcome"], "fail")
        self.assertRegex(stored["last_run_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

        # explicit --now stays deterministic
        code, out, err = self.cli(
            "check", "--stack", "alpha-stack", "--now", T0, "--state-dir", str(self.fix.state_dir)
        )
        self.assertEqual(code, 0, err)
        explicit = json.loads(out)
        self.assertTrue(explicit["allowed"])

    def test_invalid_explicit_now_still_usage_error(self) -> None:
        code, _out, err = self.cli(
            "check", "--stack", "alpha-stack", "--now", "not-a-time", "--state-dir", str(self.fix.state_dir)
        )
        self.assertEqual(code, 2)
        self.assertTrue(err.strip())


class TestSelfTest(unittest.TestCase):
    def test_self_test_exits_zero(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ws.main(["--self-test"])
        self.assertEqual(code, 0)
        self.assertIn("SELF-TEST OK", out.getvalue())


if __name__ == "__main__":
    unittest.main()
