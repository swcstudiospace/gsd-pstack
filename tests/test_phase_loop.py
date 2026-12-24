"""v20 phase 84: phase-loop attachments and worker failure routing."""
from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import ModuleType
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "omp-plugin" / "scripts"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"pl_{name}", SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


pl = load("phase_loop")

WB = "plugins/pstack/skills/poteto-mode/playbooks/x.md"


def build_repo(root: Path, *, entries: list[dict[str, Any]] | None = None,
               description: str="Use when testing",
               workbook_text: str="# Workbook\n\n1. step\n") -> Path:
    reg = root / "omp-plugin" / "registry"
    reg.mkdir(parents=True, exist_ok=True)
    (reg / "tools.json").write_text(
        json.dumps({"tools": [{"name": "alpha"}, {"name": "beta"}]}),
        encoding="utf-8")
    (reg / "superpowers.json").write_text(
        json.dumps({"schema_version": 1, "enabled": True, "pack": "superpowers",
                    "precedence": ["p"], "excluded": {},
                    "skills": {"tdd": {"audience": "worker",
                                       "iron_law": "LAW",
                                       "directives": ["d"]}},
                    "always": [], "attach": {},
                    "flow": [{"step": "s", "tool": "alpha", "skills": ["tdd"]}]}),
        encoding="utf-8")
    skill = root / "superpowers" / "skills" / "tdd"
    skill.mkdir(parents=True, exist_ok=True)
    (skill / "SKILL.md").write_text(
        f"---\nname: tdd\ndescription: {description}\n---\nLAW\n",
        encoding="utf-8")
    pb = root / "plugins/pstack/skills/poteto-mode/playbooks"
    pb.mkdir(parents=True, exist_ok=True)
    (pb / "x.md").write_text(workbook_text, encoding="utf-8")
    if entries is None:
        entries = [{
            "id": "alpha", "subcommand": "alpha", "invocation_point": "post-plan",
            "purpose": "do the thing", "precedence": 10,
            "skills": ["superpowers:tdd"], "workbook": WB,
            "expected_output": ["name", "iron_law"], "failure_policy": "fail_run",
            "verification_participating": False, "requires": ["goal"],
            "chain": []}]
    manifest = {"schema_version": 1, "max_depth": 2, "entries": entries}
    (reg / "skill-chains.json").write_text(json.dumps(manifest), encoding="utf-8")
    return root


def entry(**over: object) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "alpha", "subcommand": "alpha", "invocation_point": "post-plan",
        "purpose": "do the thing", "precedence": 10,
        "skills": ["superpowers:tdd"], "workbook": WB,
        "expected_output": ["name", "iron_law"], "failure_policy": "fail_run",
        "verification_participating": False, "requires": ["goal"], "chain": []}
    base.update(over)
    return base


class DispatchPointTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_repo(self.root)

    def test_post_plan_invokes_the_entry(self) -> None:
        code, payload = pl.dispatch_point(self.root, "post-plan", goal="g", phase=83)
        self.assertEqual(code, pl.EXIT_OK, payload)
        self.assertEqual(payload["status"], "ok")
        att = payload["attachments"][0]
        self.assertEqual(att["status"], "invoked")
        self.assertEqual(att["entry_ids"], ["alpha"])
        self.assertEqual(att["skills"], ["tdd"])
        self.assertEqual(att["workbooks"], [WB])
        self.assertEqual(att["exit_code"], 0)
        self.assertFalse(att["verification_participating"])

    def test_empty_point_is_not_attached_with_reason(self) -> None:
        code, payload = pl.dispatch_point(self.root, "pre-discuss", goal="g", phase=83)
        self.assertEqual(code, pl.EXIT_OK)
        self.assertEqual(payload["status"], "not_attached")
        self.assertEqual(payload["skipped"][0]["reason"], "no_entry_at_point")

    def test_unknown_subcommand_is_not_attached(self) -> None:
        code, payload = pl.dispatch_point(self.root, "post-plan", goal="g",
                                          phase=83, subcommand="beta")
        self.assertEqual(code, pl.EXIT_OK)
        self.assertEqual(payload["status"], "not_attached")
        self.assertEqual(payload["skipped"][0]["subcommand"], "beta")

    def test_lower_precedence_entry_is_recorded_as_skipped(self) -> None:
        entries = [entry(id="alpha-hi", subcommand="alpha", precedence=20),
                   entry(id="alpha-lo", subcommand="alpha", precedence=10)]
        build_repo(self.root, entries=entries)
        code, payload = pl.dispatch_point(self.root, "post-plan", goal="g", phase=83)
        self.assertEqual(code, pl.EXIT_OK, payload)
        self.assertEqual(payload["attachments"][0]["entry_ids"], ["alpha-hi"])
        self.assertEqual(len(payload["skipped"]), 1)
        self.assertEqual(payload["skipped"][0]["entry"], "alpha-lo")
        self.assertIn("lower precedence", payload["skipped"][0]["reason"])

    def test_no_manifest_is_exit_ok_no_manifest(self) -> None:
        (self.root / "omp-plugin" / "registry" / "skill-chains.json").unlink()
        code, payload = pl.dispatch_point(self.root, "post-plan", goal="g", phase=83)
        self.assertEqual(code, pl.EXIT_OK)
        self.assertEqual(payload["status"], "no_manifest")
        self.assertEqual(payload["attachments"], [])
        self.assertEqual(payload["skipped"][0]["reason"], "no_manifest")

    def test_invalid_manifest_is_findings(self) -> None:
        (self.root / "omp-plugin" / "registry" / "skill-chains.json").write_text(
            json.dumps({"schema_version": 1, "max_depth": 2,
                        "entries": [entry(skills=["superpowers:nope"])]}),
            encoding="utf-8")
        code, payload = pl.dispatch_point(self.root, "post-plan", goal="g", phase=83)
        self.assertEqual(code, pl.EXIT_FINDINGS)
        self.assertEqual(payload["status"], "findings")
        self.assertTrue(any("alpha" in item for item in payload["findings"]))

    def test_verification_participating_failure_is_gate_failure(self) -> None:
        build_repo(self.root, entries=[entry(verification_participating=True)],
                   workbook_text="")
        code, payload = pl.dispatch_point(self.root, "post-plan", goal="g", phase=83)
        self.assertEqual(code, pl.EXIT_VERIFICATION)
        self.assertEqual(payload["status"], "verification_failed")
        att = payload["attachments"][0]
        self.assertEqual(att["status"], "verification_failed")
        self.assertTrue(att["verification_participating"])

    def test_degrade_failure_records_reason_and_continues(self) -> None:
        build_repo(self.root, entries=[entry(failure_policy="degrade")],
                   workbook_text="")
        code, payload = pl.dispatch_point(self.root, "post-plan", goal="g", phase=83)
        self.assertEqual(code, pl.EXIT_OK)
        self.assertEqual(payload["status"], "partial")
        self.assertEqual(payload["degraded"], ["alpha"])
        self.assertEqual(payload["attachments"][0]["status"], "degraded")
        self.assertIn("alpha:", payload["attachments"][0]["reason"])
        self.assertIn("empty", payload["attachments"][0]["reason"])

    def test_skill_failure_is_skill_failed(self) -> None:
        build_repo(self.root, entries=[entry(expected_output=["description"])],
                   description="")
        code, payload = pl.dispatch_point(self.root, "post-plan", goal="g", phase=83)
        self.assertEqual(code, pl.EXIT_SKILL)
        self.assertEqual(payload["status"], "skill_failed")
        self.assertIn("description", payload["attachments"][0]["reason"])

    def test_missing_required_goal_is_usage(self) -> None:
        code, payload = pl.dispatch_point(self.root, "post-plan", phase=83)
        self.assertEqual(code, pl.EXIT_USAGE)
        self.assertEqual(payload["attachments"][0]["status"], "usage_error")

    def test_unknown_point_raises(self) -> None:
        with self.assertRaises(pl.PhaseLoopError):
            pl.dispatch_point(self.root, "nope", goal="g", phase=83)


class DispatchPhaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_repo(self.root)

    def test_runs_all_four_points_in_order(self) -> None:
        code, report = pl.dispatch_phase(self.root, goal="g", phase=83)
        self.assertEqual(code, pl.EXIT_OK, report)
        self.assertEqual([point["point"] for point in report["points"]],
                         list(pl.PHASE_POINTS))
        self.assertEqual(report["status"], "ok")

    def test_worst_code_propagates(self) -> None:
        build_repo(self.root, entries=[entry(verification_participating=True)],
                   workbook_text="")
        code, report = pl.dispatch_phase(self.root, goal="g", phase=83)
        self.assertEqual(code, pl.EXIT_VERIFICATION)
        self.assertEqual(report["status"], "verification_failed")
        self.assertEqual(len(report["points"]), 2)

    def test_verification_failure_outranks_chain_error(self) -> None:
        self.assertEqual(pl._worse(pl.EXIT_CHAIN, pl.EXIT_VERIFICATION),
                         pl.EXIT_VERIFICATION)
        self.assertEqual(pl._worse(pl.EXIT_VERIFICATION, pl.EXIT_CHAIN),
                         pl.EXIT_VERIFICATION)

    def test_null_manifest_is_findings(self) -> None:
        (self.root / "omp-plugin" / "registry" / "skill-chains.json").write_text(
            "null", encoding="utf-8")
        code, payload = pl.dispatch_point(self.root, "post-plan", goal="g", phase=83)
        self.assertEqual(code, pl.EXIT_FINDINGS)
        self.assertEqual(payload["status"], "findings")

    def test_partial_phase_status(self) -> None:
        build_repo(self.root, entries=[entry(failure_policy="degrade")],
                   workbook_text="")
        code, report = pl.dispatch_phase(self.root, goal="g", phase=83)
        self.assertEqual(code, pl.EXIT_OK)
        self.assertEqual(report["status"], "partial")

    def test_step_report_is_one_worker_per_step(self) -> None:
        steps = pl.step_report()
        self.assertEqual([item["step"] for item in steps],
                         ["discuss", "plan", "execute", "audit"])
        self.assertTrue(all(item["workers"] == 1 for item in steps))


class FailureRoutingTests(unittest.TestCase):
    def test_ok_has_no_failure_class(self) -> None:
        self.assertIsNone(pl.classify_worker_failure(0))
        self.assertEqual(pl.route_worker_failure(0)["route"], "continue")

    def test_declared_failure_class_wins(self) -> None:
        self.assertEqual(pl.classify_worker_failure(3, {"failure_class": "transient"}),
                         "transient")
        self.assertEqual(pl.route_worker_failure(3, {"failure_class": "blocked_on_human"})["route"],
                         "hitl")

    def test_usage_is_config_and_preflight_stop(self) -> None:
        self.assertEqual(pl.classify_worker_failure(2), "config")
        self.assertEqual(pl.route_worker_failure(2)["route"], "preflight_stop")

    def test_other_failures_are_deterministic(self) -> None:
        self.assertEqual(pl.classify_worker_failure(5), "deterministic")
        self.assertEqual(pl.route_worker_failure(5)["route"], "escalate")


class RetryTests(unittest.TestCase):
    def test_transient_retried_to_success(self) -> None:
        seen: list[int] = []

        def flaky(attempt: int) -> tuple[int, dict[str, str]]:
            seen.append(attempt)
            if attempt < 3:
                return 3, {"failure_class": "transient"}
            return 0, {"status": "ok"}

        sleeps = []
        code, payload, attempts = pl.run_with_retry(
            flaky, sleep=lambda seconds: sleeps.append(seconds))
        self.assertEqual((code, attempts), (0, 3))
        self.assertEqual(seen, [1, 2, 3])
        self.assertEqual(sleeps, [1, 2])

    def test_transient_is_bounded_by_max_attempts(self) -> None:
        sleeps = []
        code, payload, attempts = pl.run_with_retry(
            lambda attempt: (3, {"failure_class": "transient"}),
            sleep=lambda seconds: sleeps.append(seconds))
        self.assertEqual((code, attempts), (3, 3))
        self.assertEqual(len(sleeps), 2)

    def test_deterministic_is_not_retried(self) -> None:
        calls: list[int] = []

        def fn(attempt: int) -> tuple[int, dict[str, str]]:
            calls.append(attempt)
            return 5, {"status": "verification_failed"}

        code, payload, attempts = pl.run_with_retry(
            fn, sleep=lambda seconds: self.fail("must not sleep"))
        self.assertEqual((code, attempts), (5, 1))
        self.assertEqual(calls, [1])

    def test_config_is_not_retried(self) -> None:
        code, payload, attempts = pl.run_with_retry(
            lambda attempt: (2, {"status": "usage_error"}),
            sleep=lambda seconds: self.fail("must not sleep"))
        self.assertEqual((code, attempts), (2, 1))


class CliTests(unittest.TestCase):
    def run_cli(self, argv: list[str]) -> tuple[int, Any]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = pl.main(argv)
        return code, json.loads(buf.getvalue())

    def test_points_command(self) -> None:
        code, payload = self.run_cli(["points"])
        self.assertEqual(code, 0)
        self.assertEqual(payload["points"], list(pl.PHASE_POINTS))

    def test_classify_command(self) -> None:
        code, payload = self.run_cli(["classify", "--exit", "5"])
        self.assertEqual(code, 0)
        self.assertEqual(payload["failure_class"], "deterministic")
        self.assertEqual(payload["outcome"], "verification_failed")

    def test_dispatch_command(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = build_repo(Path(raw))
            code, payload = self.run_cli(["dispatch", "--point", "post-plan",
                                          "--goal", "g", "--phase", "83",
                                          "--root", str(root)])
            self.assertEqual(code, 0)
            self.assertEqual(payload["status"], "ok")

    def test_no_action_is_usage(self) -> None:
        self.assertEqual(pl.main([]), 2)

    def test_self_test(self) -> None:
        code = pl.main(["--self-test"])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
