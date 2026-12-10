"""Stdlib unittest suite for the Phase 4 dispatch + enforcement core.

Covers omp-plugin/scripts/runner.py: selection (explicit wins,
autonomous scoring, fallback, material-ambiguity parking), the
verdict gate (no completion without an evidenced pass verdict on a
declared leg), single-writer state (nothing outside .gsd/), and
record-before-work resumability. The negative cases are the point:
unknown tool, ambiguous selection, ungated completion, and a
second-writer/state-escape attempt must each be refused.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"
REGISTRY = REPO_ROOT / "omp-plugin" / "registry" / "tools.json"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load("runner_under_test", SCRIPTS / "runner.py")
tool_registry = runner.tool_registry

FIXTURE = runner._fixture_registry()
PLAYBOOK = "plugins/pstack/skills/poteto-mode/playbooks/fix.md"


class RunnerCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)

    def dispatch(self, prompt="", explicit=None, registry=None):
        return runner.dispatch(self.repo, registry or FIXTURE, prompt=prompt, explicit=explicit)

    def drive_to_verifying(self, run_id, registry=None):
        reg = registry or FIXTURE
        runner.transition(self.repo, reg, run_id, "running")
        runner.transition(self.repo, reg, run_id, "verifying")


class TestSelection(RunnerCase):
    def test_explicit_name_wins_over_cues(self):
        code, out = self.dispatch(prompt="beta build everything", explicit="alpha-fix")
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["work_order"]["tool"], "alpha-fix")
        self.assertEqual(out["selection"]["mode"], "explicit")

    def test_unknown_tool_refused(self):
        with self.assertRaises(runner.RunnerError):
            self.dispatch(explicit="no-such-tool")

    def test_autonomous_cue_selection(self):
        code, out = self.dispatch(prompt="please alpha fix this")
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["work_order"]["tool"], "alpha-fix")
        self.assertEqual(out["selection"]["mode"], "autonomous")
        self.assertTrue(out["selection"]["cues_matched"])

    def test_below_threshold_falls_back_to_workbook_select(self):
        code, out = self.dispatch(prompt="write a haiku about autumn rain")
        self.assertEqual(code, runner.EXIT_FALLBACK)
        self.assertEqual(out["work_order"]["tool"], "workbook-select")
        self.assertEqual(out["selection"]["mode"], "fallback")

    def test_materially_ambiguous_selection_parks_for_hitl(self):
        code, out = self.dispatch(prompt="alpha fix and beta build together")
        self.assertEqual(code, runner.EXIT_BLOCKED)
        self.assertEqual(out["hitl"]["reason"], "ambiguous-selection")
        # Parked means NO run record: nothing was authorised.
        self.assertEqual(list((self.repo / ".gsd").glob("*/runs/*.json")), [])
        log = (self.repo / ".gsd/_dispatch/selections.jsonl").read_text(encoding="utf-8")
        self.assertIn('"parked"', log)


class TestRecordBeforeWork(RunnerCase):
    def test_record_exists_in_selected_before_any_transition(self):
        code, out = self.dispatch(prompt="please alpha fix this")
        run_id = out["work_order"]["run_id"]
        record, path = runner.find_run(self.repo, run_id)
        self.assertTrue(path.is_file())
        self.assertEqual(record["status"], "selected")
        self.assertEqual(record["transitions"][0]["to"], "selected")
        self.assertIsNone(record["verdict"])
        self.assertIn(".gsd", str(path))

    def test_selection_rationale_is_recorded(self):
        code, out = self.dispatch(prompt="please alpha fix this")
        record, _ = runner.find_run(self.repo, out["work_order"]["run_id"])
        self.assertTrue(record["selection"]["rationale"])
        log_lines = (self.repo / ".gsd/_dispatch/selections.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
        self.assertEqual(len(log_lines), 1)
        self.assertEqual(json.loads(log_lines[0])["tool"], "alpha-fix")


class TestVerdictGate(RunnerCase):
    def _verdict(self, **overrides):
        verdict = {
            "leg": PLAYBOOK,
            "result": "pass",
            "checks": [{"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 0}}],
        }
        verdict.update(overrides)
        return verdict

    def _run_to_verifying(self):
        code, out = self.dispatch(prompt="alpha fix the thing")
        run_id = out["work_order"]["run_id"]
        self.drive_to_verifying(run_id)
        return run_id

    def test_evidenced_pass_verdict_completes(self):
        run_id = self._run_to_verifying()
        code, out = runner.transition(
            self.repo, FIXTURE, run_id, "done", verdict=self._verdict()
        )
        self.assertEqual(code, runner.EXIT_COMPLETE)
        self.assertEqual(out["status"], "done")
        record, _ = runner.find_run(self.repo, run_id)
        self.assertIsNotNone(record["verdict"])

    def test_done_without_verdict_refused_and_record_unchanged(self):
        run_id = self._run_to_verifying()
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, run_id, "done")
        record, _ = runner.find_run(self.repo, run_id)
        self.assertEqual(record["status"], "verifying")
        self.assertIsNone(record["verdict"])

    def test_failing_verdict_refused(self):
        run_id = self._run_to_verifying()
        with self.assertRaises(runner.GateRefused):
            runner.transition(
                self.repo, FIXTURE, run_id, "done",
                verdict=self._verdict(result="fail"),
            )

    def test_failed_command_evidence_refused(self):
        run_id = self._run_to_verifying()
        verdict = self._verdict(
            checks=[{"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 1}}]
        )
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)

    def test_evidence_free_check_refused(self):
        run_id = self._run_to_verifying()
        verdict = self._verdict(checks=[{"name": "tests", "evidence": {}}])
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)

    def test_undeclared_leg_refused(self):
        run_id = self._run_to_verifying()
        with self.assertRaises(runner.GateRefused):
            runner.transition(
                self.repo, FIXTURE, run_id, "done",
                verdict=self._verdict(leg="plugins/pstack/skills/poteto-mode/playbooks/build.md"),
            )

    def test_missing_artefact_evidence_refused(self):
        run_id = self._run_to_verifying()
        verdict = self._verdict(
            checks=[{"name": "tests", "evidence": {"artefact": "no-such-file.txt"}}]
        )
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)

    def test_artefact_evidence_accepted_when_present(self):
        (self.repo / "evidence.txt").write_text("proof\n", encoding="utf-8")
        run_id = self._run_to_verifying()
        verdict = self._verdict(
            checks=[{"name": "tests", "evidence": {"artefact": "evidence.txt"}}]
        )
        code, _ = runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)
        self.assertEqual(code, runner.EXIT_COMPLETE)

    def test_illegal_transitions_refused(self):
        code, out = self.dispatch(prompt="alpha fix the thing")
        run_id = out["work_order"]["run_id"]
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, run_id, "verifying")
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, run_id, "done", verdict=self._verdict())
        with self.assertRaises(runner.RunnerError):
            runner.transition(self.repo, FIXTURE, run_id, "bogus-state")


class TestSingleWriter(RunnerCase):
    def test_planning_write_refused(self):
        with self.assertRaises(runner.GateRefused):
            runner.assert_state_path(self.repo, Path(".planning/STATE.md"))

    def test_path_escape_refused(self):
        with self.assertRaises(runner.GateRefused):
            runner.run_record_path(self.repo, "../evil", "run-x")
        with self.assertRaises(runner.GateRefused):
            runner.assert_state_path(self.repo, Path("/etc/passwd"))

    def test_gsd_path_accepted(self):
        resolved = runner.assert_state_path(self.repo, Path(".gsd/alpha-fix/state.json"))
        self.assertTrue(str(resolved).startswith(str((self.repo / ".gsd").resolve())))


class TestResume(RunnerCase):
    def test_killed_run_resumes_honestly(self):
        code, out = self.dispatch(prompt="alpha fix again")
        run_id = out["work_order"]["run_id"]
        runner.transition(self.repo, FIXTURE, run_id, "running")
        report = runner.resume(self.repo, run_id)
        self.assertTrue(report["interrupted"])
        self.assertFalse(report["terminal"])
        self.assertEqual(report["status"], "running")
        self.assertFalse(report["verdict_recorded"])
        self.assertIn("verifying", report["next_allowed"])

    def test_completed_run_reports_terminal(self):
        code, out = self.dispatch(prompt="alpha fix the thing")
        run_id = out["work_order"]["run_id"]
        self.drive_to_verifying(run_id)
        verdict = {
            "leg": PLAYBOOK,
            "result": "pass",
            "checks": [{"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 0}}],
        }
        runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)
        report = runner.resume(self.repo, run_id)
        self.assertTrue(report["terminal"])
        self.assertFalse(report["interrupted"])
        self.assertTrue(report["verdict_recorded"])

    def test_unknown_run_raises(self):
        with self.assertRaises(runner.RunnerError):
            runner.resume(self.repo, "run-does-not-exist")


class TestRealRegistryDispatch(RunnerCase):
    def setUp(self):
        super().setUp()
        self.registry = tool_registry.load_registry(REGISTRY)

    def test_explicit_dispatch_of_real_tool(self):
        code, out = runner.dispatch(
            self.repo, self.registry, prompt="", explicit="ci-ship"
        )
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["work_order"]["tool"], "ci-ship")
        self.assertEqual(out["work_order"]["state_dir"], ".gsd/ci-ship")
        record, path = runner.find_run(self.repo, out["work_order"]["run_id"])
        self.assertEqual(record["tool"], "ci-ship")
        self.assertIn(".gsd", str(path))

    def test_every_real_tool_dispatches_explicitly(self):
        for tool in self.registry["tools"]:
            with self.subTest(tool=tool["name"]):
                code, out = runner.dispatch(
                    self.repo, self.registry, prompt="", explicit=tool["name"]
                )
                self.assertIn(code, (runner.EXIT_OK, runner.EXIT_FALLBACK))
                self.assertEqual(out["work_order"]["tool"], tool["name"])

    def test_autonomous_selection_against_real_registry(self):
        # The router's own canonical case: this prompt is ci-ship's
        # shape in suite_route's self-test fixtures.
        code, out = runner.dispatch(
            self.repo, self.registry, prompt="watch CI and land the PR"
        )
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["selection"]["mode"], "autonomous")
        self.assertEqual(out["work_order"]["tool"], "ci-ship")
        self.assertTrue(out["selection"]["cues_matched"])

    def test_real_registry_below_threshold_falls_back(self):
        code, out = runner.dispatch(
            self.repo, self.registry, prompt="write a haiku about autumn rain"
        )
        self.assertEqual(code, runner.EXIT_FALLBACK)
        self.assertEqual(out["work_order"]["tool"], "workbook-select")


if __name__ == "__main__":
    unittest.main()
