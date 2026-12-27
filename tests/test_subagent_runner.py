"""Stdlib unittest suite for omp-plugin/scripts/subagent_runner.py.

Covers the P5 frozen contract: all three kinds return the identical
Common Result key set via fake executors, executor failures map to
error/timeout/cancelled, the deadline and cancel_event are enforced by
the runner, invalid inputs raise SubagentRunnerError, and host-routed
kinds without an injected executor are refused (never faked). The omp
subprocess adapter is tested through injected run functions only --
no external model calls.
"""

import contextlib
import importlib.util
import io
import json
import math
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "subagent_runner.py"

COMMON_KEYS = {
    "kind",
    "status",
    "output",
    "evidence",
    "error",
    "duration_s",
    "skills",
    "run_id",
}


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("subagent_runner_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load()
SubagentRunnerError = runner.SubagentRunnerError
CancelledError = runner.CancelledError


def ok_executor(
    prompt: str, skills: list[str], timeout_s: float
) -> dict[str, Any]:
    return {"output": f"did: {prompt}", "evidence": ["ev-1.txt", "ev-2.txt"]}


class RunnerCase(unittest.TestCase):
    def assert_common_shape(self, result: dict[str, Any]) -> None:
        self.assertEqual(set(result), COMMON_KEYS)
        self.assertIsInstance(result["output"], str)
        self.assertIsInstance(result["evidence"], list)
        self.assertTrue(all(isinstance(p, str) for p in result["evidence"]))
        self.assertIsInstance(result["duration_s"], float)
        self.assertGreaterEqual(result["duration_s"], 0.0)
        self.assertIsInstance(result["skills"], list)
        if result["status"] == "ok":
            self.assertIsNone(result["error"])
        else:
            self.assertIsInstance(result["error"], str)
            self.assertTrue(result["error"])

    def run_main(self, args: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = runner.main(args)
        return code, out.getvalue(), err.getvalue()


class TestCommonShapePerKind(RunnerCase):
    def test_each_kind_via_fake_executor_returns_identical_shape(self) -> None:
        results = {}
        for kind in ("swarm", "gsd-core", "task"):
            with self.subTest(kind=kind):
                result = runner.run_subagent(
                    kind,
                    f"work for {kind}",
                    skills=("alpha", "beta"),
                    timeout_s=5.0,
                    executor=ok_executor,
                    run_id=f"run-{kind}",
                )
                self.assert_common_shape(result)
                self.assertEqual(result["kind"], kind)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(result["output"], f"did: work for {kind}")
                self.assertEqual(result["evidence"], ["ev-1.txt", "ev-2.txt"])
                self.assertEqual(result["skills"], ["alpha", "beta"])
                self.assertEqual(result["run_id"], f"run-{kind}")
                results[kind] = result
        self.assertEqual(
            {kind: set(r) for kind, r in results.items()},
            dict.fromkeys(results, COMMON_KEYS),
        )

    def test_default_skills_and_run_id(self) -> None:
        result = runner.run_subagent(
            "task", "p", timeout_s=5.0, executor=ok_executor
        )
        self.assert_common_shape(result)
        self.assertEqual(result["skills"], [])
        self.assertIsNone(result["run_id"])


class TestSkillsEchoedAndPassed(RunnerCase):
    def test_skills_echoed_in_result_and_seen_by_executor(self) -> None:
        seen: dict[str, Any] = {}

        def capturing(
            prompt: str, skills: list[str], timeout_s: float
        ) -> dict[str, Any]:
            seen["skills"] = list(skills)
            seen["timeout_s"] = timeout_s
            skills.append("mutated-by-executor")
            return {"output": "ok", "evidence": []}

        result = runner.run_subagent(
            "swarm",
            "p",
            skills=["one", "two"],
            timeout_s=2.5,
            executor=capturing,
        )
        self.assertEqual(seen["skills"], ["one", "two"])
        self.assertEqual(seen["timeout_s"], 2.5)
        # Executor mutation must not leak into the echoed result.
        self.assertEqual(result["skills"], ["one", "two"])


class TestValidation(RunnerCase):
    def assert_refused(self, **overrides: object) -> None:
        kwargs = {
            "kind": "task", "prompt": "p", "timeout_s": 5.0, "executor": ok_executor
        }
        kwargs.update(overrides)
        with self.assertRaises(SubagentRunnerError):
            runner.run_subagent(**kwargs)

    def test_invalid_kind(self) -> None:
        for bad in ("bogus", "SWARM", "", None, 3):
            with self.subTest(kind=bad):
                self.assert_refused(kind=bad)

    def test_invalid_timeout(self) -> None:
        for bad in (0, -1, -0.5, math.inf, -math.inf, math.nan, None, "5", True):
            with self.subTest(timeout_s=bad):
                self.assert_refused(timeout_s=bad)

    def test_timeout_missing_is_required(self) -> None:
        with self.assertRaises(SubagentRunnerError):
            runner.run_subagent("task", "p", executor=ok_executor)

    def test_invalid_prompt(self) -> None:
        for bad in ("", "   ", None, 7):
            with self.subTest(prompt=bad):
                self.assert_refused(prompt=bad)

    def test_invalid_skills(self) -> None:
        for bad in ("solo-string", b"bytes", ["ok", 2], [""], ["ok", "  "], None, 5):
            with self.subTest(skills=bad):
                self.assert_refused(skills=bad)

    def test_invalid_run_id_model_executor_cancel_event(self) -> None:
        self.assert_refused(run_id=42)
        self.assert_refused(run_id="")
        self.assert_refused(model=42)
        self.assert_refused(executor="not-callable")
        self.assert_refused(cancel_event=object())


class TestMissingExecutorBoundary(RunnerCase):
    def test_swarm_without_executor_raises_naming_kind(self) -> None:
        with self.assertRaises(SubagentRunnerError) as ctx:
            runner.run_subagent("swarm", "p", timeout_s=1.0)
        self.assertIn("swarm", str(ctx.exception))

    def test_gsd_core_without_executor_raises_naming_kind(self) -> None:
        with self.assertRaises(SubagentRunnerError) as ctx:
            runner.run_subagent("gsd-core", "p", timeout_s=1.0)
        self.assertIn("gsd-core", str(ctx.exception))

    def test_task_without_executor_uses_omp_adapter(self) -> None:
        def fake_run(
            argv: list[str], **kwargs: object
        ) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                argv, 0, stdout="via omp\n", stderr=""
            )

        with patch.object(runner.subprocess, "run", fake_run):
            result = runner.run_subagent(
                "task", "hello there", timeout_s=5.0, run_id="r-1"
            )
        self.assert_common_shape(result)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["output"], "via omp\n")
        self.assertEqual(result["run_id"], "r-1")


class TestExecutorFailures(RunnerCase):
    def test_executor_raising_maps_to_error_with_message(self) -> None:
        def boom(prompt: str, skills: list[str], timeout_s: float) -> NoReturn:
            raise RuntimeError("kaboom")

        result = runner.run_subagent("task", "p", timeout_s=5.0, executor=boom)
        self.assert_common_shape(result)
        self.assertEqual(result["status"], "error")
        self.assertIn("kaboom", result["error"])
        self.assertEqual(result["output"], "")
        self.assertEqual(result["evidence"], [])

    def test_executor_timeout_error_maps_to_timeout(self) -> None:
        def slow_fail(
            prompt: str, skills: list[str], timeout_s: float
        ) -> NoReturn:
            raise TimeoutError("executor deadline")

        result = runner.run_subagent(
            "gsd-core", "p", timeout_s=5.0, executor=slow_fail
        )
        self.assert_common_shape(result)
        self.assertEqual(result["status"], "timeout")

    def test_executor_returning_bad_shapes_maps_to_error(self) -> None:
        bad_values = [
            42,
            {"output": 5, "evidence": []},
            {"output": "x", "evidence": [1]},
            {"output": "x", "evidence": [], "status": "weird"},
            {"output": "x", "evidence": [], "status": "error", "error": 9},
        ]
        for value in bad_values:
            with self.subTest(value=value):
                result = runner.run_subagent(
                    "task",
                    "p",
                    timeout_s=5.0,
                    executor=lambda p, s, t, v=value: v,
                )
                self.assert_common_shape(result)
                self.assertEqual(result["status"], "error")

    def test_executor_status_keys_are_honoured(self) -> None:
        result = runner.run_subagent(
            "task",
            "p",
            timeout_s=5.0,
            executor=lambda p, s, t: {
                "output": "",
                "evidence": [],
                "status": "timeout",
                "error": "omp deadline",
            },
        )
        self.assert_common_shape(result)
        self.assertEqual(result["status"], "timeout")
        self.assertEqual(result["error"], "omp deadline")

    def test_plain_string_return_is_output(self) -> None:
        result = runner.run_subagent(
            "task", "p", timeout_s=5.0, executor=lambda p, s, t: "plain"
        )
        self.assert_common_shape(result)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["output"], "plain")
        self.assertEqual(result["evidence"], [])


class TestTimeoutEnforced(RunnerCase):
    def test_sleeping_executor_reports_timeout_at_deadline(self) -> None:
        def sleepy(
            prompt: str, skills: list[str], timeout_s: float
        ) -> dict[str, Any]:
            time.sleep(2.0)
            return {"output": "late", "evidence": []}

        started = time.monotonic()
        result = runner.run_subagent("task", "p", timeout_s=0.2, executor=sleepy)
        wall = time.monotonic() - started
        self.assert_common_shape(result)
        self.assertEqual(result["status"], "timeout")
        self.assertGreaterEqual(result["duration_s"], 0.15)
        self.assertLess(wall, 1.5)


class TestCancellation(RunnerCase):
    def test_preset_cancel_event_cancels_before_dispatch(self) -> None:
        calls: list[str] = []

        def counting(
            prompt: str, skills: list[str], timeout_s: float
        ) -> dict[str, Any]:
            calls.append(prompt)
            return {"output": "ran", "evidence": []}

        event = threading.Event()
        event.set()
        result = runner.run_subagent(
            "task", "p", timeout_s=5.0, executor=counting, cancel_event=event
        )
        self.assert_common_shape(result)
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(calls, [])

    def test_event_set_mid_run_cancels(self) -> None:
        def sleepy(
            prompt: str, skills: list[str], timeout_s: float
        ) -> dict[str, Any]:
            time.sleep(2.0)
            return {"output": "late", "evidence": []}

        event = threading.Event()
        timer = threading.Timer(0.05, event.set)
        timer.start()
        try:
            result = runner.run_subagent(
                "task", "p", timeout_s=5.0, executor=sleepy, cancel_event=event
            )
        finally:
            timer.join()
        self.assert_common_shape(result)
        self.assertEqual(result["status"], "cancelled")
        self.assertLess(result["duration_s"], 1.5)

    def test_executor_raising_cancelled_error_maps_to_cancelled(self) -> None:
        def cancelling(
            prompt: str, skills: list[str], timeout_s: float
        ) -> NoReturn:
            raise CancelledError("operator stop")

        result = runner.run_subagent(
            "swarm", "p", timeout_s=5.0, executor=cancelling
        )
        self.assert_common_shape(result)
        self.assertEqual(result["status"], "cancelled")
        self.assertIn("operator stop", result["error"])


class TestOmpPrintExecutor(RunnerCase):
    def test_success_argv_and_kwargs(self) -> None:
        seen: dict[str, Any] = {}

        def fake_run(
            argv: list[str], **kwargs: object
        ) -> subprocess.CompletedProcess[str]:
            seen["argv"] = list(argv)
            seen["kwargs"] = dict(kwargs)
            return subprocess.CompletedProcess(argv, 0, stdout="hi\n", stderr="")

        result = runner.omp_print_executor(
            "say hi", ["skill-a"], 3.0, model="m-x", run_fn=fake_run
        )
        self.assertEqual(
            seen["argv"],
            ["omp", "-p", "--no-session", "--model", "m-x", "--", "say hi"]
        )
        self.assertEqual(seen["kwargs"]["timeout"], 3.0)
        self.assertTrue(seen["kwargs"]["text"])
        self.assertTrue(seen["kwargs"]["capture_output"])
        self.assertFalse(seen["kwargs"]["check"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["output"], "hi\n")
        self.assertEqual(result["evidence"], [])
        self.assertIsNone(result["error"])

    def test_no_model_omits_model_flag(self) -> None:
        seen: dict[str, Any] = {}

        def fake_run(
            argv: list[str], **kwargs: object
        ) -> subprocess.CompletedProcess[str]:
            seen["argv"] = list(argv)
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        runner.omp_print_executor("p", (), 1.0, run_fn=fake_run)
        self.assertEqual(seen["argv"], ["omp", "-p", "--no-session", "--", "p"])

    def test_nonzero_exit_maps_to_error(self) -> None:
        def fake_run(
            argv: list[str], **kwargs: object
        ) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                argv, 3, stdout="partial", stderr="bad thing"
            )

        result = runner.omp_print_executor("p", (), 1.0, run_fn=fake_run)
        self.assertEqual(result["status"], "error")
        self.assertIn("3", result["error"])
        self.assertIn("bad thing", result["error"])
        self.assertEqual(result["output"], "partial")

    def test_subprocess_timeout_maps_to_timeout(self) -> None:
        def fake_run(argv: list[str], **kwargs: Any) -> NoReturn:
            raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

        result = runner.omp_print_executor("p", (), 0.5, run_fn=fake_run)
        self.assertEqual(result["status"], "timeout")
        self.assertIn("timeout", result["error"])

    def test_flag_or_file_shaped_prompt_follows_the_option_terminator(self) -> None:
        seen: list[list[str]] = []

        def fake_run(
            argv: list[str], **kwargs: object
        ) -> subprocess.CompletedProcess[str]:
            seen.append(argv)
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        for prompt in ("--auto-approve", "@/etc/hostname", "- a bullet"):
            with self.subTest(prompt=prompt):
                runner.omp_print_executor(prompt, (), 1.0, run_fn=fake_run)
                self.assertEqual(seen[-1][-2:], ["--", prompt])

    def test_missing_omp_binary_raises_typed_error(self) -> None:
        def fake_run(argv: list[str], **kwargs: object) -> NoReturn:
            raise FileNotFoundError("omp")

        with self.assertRaises(SubagentRunnerError):
            runner.omp_print_executor("p", (), 1.0, run_fn=fake_run)

    def test_invalid_executor_inputs_raise(self) -> None:
        with self.assertRaises(SubagentRunnerError):
            runner.omp_print_executor("", (), 1.0)
        with self.assertRaises(SubagentRunnerError):
            runner.omp_print_executor("p", (), 0)
        with self.assertRaises(SubagentRunnerError):
            runner.omp_print_executor("p", "bare-string", 1.0)


class TestCli(RunnerCase):
    def test_run_task_prints_result_json_exit_0(self) -> None:
        def fake_run(
            argv: list[str], **kwargs: object
        ) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(argv, 0, stdout="cli ok", stderr="")

        with patch.object(runner.subprocess, "run", fake_run):
            code, out, _err = self.run_main(
                [
                    "run",
                    "--kind",
                    "task",
                    "--prompt",
                    "do it",
                    "--timeout",
                    "5",
                    "--skill",
                    "alpha",
                    "--skill",
                    "beta",
                    "--run-id",
                    "cli-1",
                ]
            )
        self.assertEqual(code, 0)
        result = json.loads(out)
        self.assert_common_shape(result)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["output"], "cli ok")
        self.assertEqual(result["skills"], ["alpha", "beta"])
        self.assertEqual(result["run_id"], "cli-1")

    def test_run_nonzero_omp_exit_1(self) -> None:
        def fake_run(
            argv: list[str], **kwargs: object
        ) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(argv, 2, stdout="", stderr="nope")

        with patch.object(runner.subprocess, "run", fake_run):
            code, out, _err = self.run_main(
                ["run", "--kind", "task", "--prompt", "p", "--timeout", "5"]
            )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["status"], "error")

    def test_run_swarm_without_executor_exit_2(self) -> None:
        code, out, err = self.run_main(
            ["run", "--kind", "swarm", "--prompt", "p", "--timeout", "1"]
        )
        self.assertEqual(code, 2)
        self.assertIn("swarm", err)
        self.assertEqual(out, "")

    def test_run_zero_timeout_exit_2(self) -> None:
        code, _out, err = self.run_main(
            ["run", "--kind", "task", "--prompt", "p", "--timeout", "0"]
        )
        self.assertEqual(code, 2)
        self.assertIn("timeout_s", err)

    def test_self_test_exit_0(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = runner.main(["--self-test"])
        self.assertEqual(code, 0)
        self.assertIn("PASS", out.getvalue())
        self.assertNotIn("FAIL:", out.getvalue())


if __name__ == "__main__":
    unittest.main()
