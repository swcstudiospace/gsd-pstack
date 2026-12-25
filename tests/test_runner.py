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

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"
REGISTRY = REPO_ROOT / "omp-plugin" / "registry" / "tools.json"


def _load(name: str, path: Path) -> ModuleType:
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
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)

    def dispatch(self, prompt: str="", explicit: str | None = None,
                 registry: dict[str, Any] | None = None) -> Any:
        return runner.dispatch(self.repo, registry or FIXTURE, prompt=prompt, explicit=explicit)

    def drive_to_verifying(self, run_id: str, registry: dict[str, Any] | None = None) -> None:
        reg = registry or FIXTURE
        runner.transition(self.repo, reg, run_id, "running")
        runner.transition(self.repo, reg, run_id, "verifying")


class TestSelection(RunnerCase):
    def test_explicit_name_wins_over_cues(self) -> None:
        code, out = self.dispatch(prompt="beta build everything", explicit="alpha-fix")
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["work_order"]["tool"], "alpha-fix")
        self.assertEqual(out["selection"]["mode"], "explicit")

    def test_unknown_tool_refused(self) -> None:
        with self.assertRaises(runner.RunnerError):
            self.dispatch(explicit="no-such-tool")

    def test_autonomous_cue_selection(self) -> None:
        code, out = self.dispatch(prompt="please alpha fix this")
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["work_order"]["tool"], "alpha-fix")
        self.assertEqual(out["selection"]["mode"], "autonomous")
        self.assertTrue(out["selection"]["cues_matched"])

    def test_below_threshold_falls_back_to_workbook_select(self) -> None:
        code, out = self.dispatch(prompt="write a haiku about autumn rain")
        self.assertEqual(code, runner.EXIT_FALLBACK)
        self.assertEqual(out["work_order"]["tool"], "workbook-select")
        self.assertEqual(out["selection"]["mode"], "fallback")

    def test_materially_ambiguous_selection_parks_for_hitl(self) -> None:
        code, out = self.dispatch(prompt="alpha fix and beta build together")
        self.assertEqual(code, runner.EXIT_BLOCKED)
        self.assertEqual(out["hitl"]["reason"], "ambiguous-selection")
        # Parked means NO run record: nothing was authorised.
        self.assertEqual(list((self.repo / ".gsd").glob("*/runs/*.json")), [])
        log = (self.repo / ".gsd/_dispatch/selections.jsonl").read_text(encoding="utf-8")
        self.assertIn('"parked"', log)


class TestFirstTokenSelection(RunnerCase):
    """explicit_first_token parser mode: a registry name as the first
    prompt token (optionally /-prefixed, or :;, -suffixed, or after
    leading spaces) wins explicitly with score null; the remainder is
    the effective prompt. Unknown tokens fall through to scoring."""

    def test_exact_name_first_token_wins_with_null_score(self) -> None:
        code, out = self.dispatch(prompt="alpha-fix fix the thing")
        self.assertEqual(code, runner.EXIT_OK)
        selection = out["selection"]
        self.assertEqual(selection["mode"], "explicit_first_token")
        self.assertEqual(selection["tool"], "alpha-fix")
        self.assertIsNone(selection["score"])
        self.assertEqual(selection["cues_matched"], ["first_token:alpha-fix"])
        self.assertEqual(selection["effective_prompt"], "fix the thing")
        self.assertEqual(out["work_order"]["tool"], "alpha-fix")
        record, _ = runner.find_run(self.repo, out["work_order"]["run_id"])
        self.assertEqual(record["prompt"], "fix the thing")
        self.assertEqual(
            record["selection"]["effective_prompt"], "fix the thing"
        )
        # The canonical D-LOG line records the same effective prompt.
        log = json.loads(
            (self.repo / ".gsd/_dispatch/selections.jsonl").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(list(log), runner.suite_route.SELECTION_LOG_KEYS)
        self.assertEqual(log["schema_version"], 2)
        self.assertEqual(log["mode"], "explicit_first_token")
        self.assertEqual(log["effective_prompt"], "fix the thing")
        self.assertIsNone(log["score"])

    def test_slash_colon_semicolon_and_spaced_first_token(self) -> None:
        variants = [
            "/alpha-fix do the thing",
            "alpha-fix: do the thing",
            "alpha-fix; do the thing",
            "alpha-fix, do the thing",
            "  alpha-fix   do the thing",
            "ALPHA-FIX do the thing",
        ]
        for prompt in variants:
            with self.subTest(prompt=prompt):
                code, out = self.dispatch(prompt=prompt)
                self.assertEqual(code, runner.EXIT_OK)
                self.assertEqual(
                    out["selection"]["mode"], "explicit_first_token"
                )
                self.assertEqual(out["selection"]["tool"], "alpha-fix")
                self.assertIsNone(out["selection"]["score"])
                self.assertEqual(
                    out["selection"]["effective_prompt"], "do the thing"
                )
                # Same-tool live runs block re-dispatch; terminate this
                # variant's run before the next prompt variant.
                runner.transition(
                    self.repo, FIXTURE, out["work_order"]["run_id"], "blocked"
                )

    def test_bare_name_alone_has_empty_effective_prompt(self) -> None:
        code, out = self.dispatch(prompt="alpha-fix")
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["selection"]["mode"], "explicit_first_token")
        self.assertEqual(out["selection"]["effective_prompt"], "")

    def test_unknown_first_token_falls_through_to_autonomous_full_prompt(self) -> None:
        prompt = "no-such-token please alpha fix this"
        code, out = self.dispatch(prompt=prompt)
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["selection"]["mode"], "autonomous")
        self.assertEqual(out["selection"]["tool"], "alpha-fix")
        # Full prompt is scored and carried through untouched.
        self.assertEqual(out["selection"]["effective_prompt"], prompt)
        self.assertIsNotNone(out["selection"]["score"])
        self.assertTrue(out["selection"]["cues_matched"])

    def test_tool_flag_beats_first_token(self) -> None:
        code, out = self.dispatch(
            prompt="alpha-fix do the thing", explicit="beta-build"
        )
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["selection"]["mode"], "explicit")
        self.assertEqual(out["selection"]["tool"], "beta-build")
        self.assertIsNone(out["selection"]["score"])
        self.assertEqual(out["selection"]["cues_matched"], ["name:beta-build"])
        self.assertEqual(
            out["selection"]["effective_prompt"], "alpha-fix do the thing"
        )
        self.assertEqual(out["work_order"]["tool"], "beta-build")


class TestDryRun(RunnerCase):
    """dispatch(dry_run=True) / CLI --dry-run: select only, persist and
    log nothing, exit codes mirroring real dispatch (0/1/3)."""

    def _snapshot(self) -> dict[str, bytes]:
        return {
            str(p.relative_to(self.repo)): p.read_bytes()
            for p in sorted(self.repo.rglob("*"))
            if p.is_file()
        }

    def _dry(self, prompt: str, registry: dict[str, Any] | None = None) -> Any:
        return runner.dispatch(
            self.repo, registry or FIXTURE, prompt=prompt, dry_run=True
        )

    def test_dry_run_twice_identical_and_zero_mutation(self) -> None:
        before = self._snapshot()
        code1, out1 = self._dry(prompt="please alpha fix this")
        code2, out2 = self._dry(prompt="please alpha fix this")
        self.assertEqual(code1, runner.EXIT_OK)
        self.assertEqual(code1, code2)
        self.assertEqual(out1, out2)
        self.assertFalse(out1["would_persist"])
        self.assertNotIn("work_order", out1)
        self.assertIn("work_order_preview", out1)
        self.assertNotIn("run_id", json.dumps(out1["work_order_preview"]))
        self.assertEqual(self._snapshot(), before)
        self.assertFalse((self.repo / ".gsd").exists())

    def test_dry_run_does_not_change_existing_gsd_tree(self) -> None:
        code, out = self.dispatch(prompt="please alpha fix this")
        self.assertEqual(code, runner.EXIT_OK)
        before = self._snapshot()
        self.assertTrue(before, "real dispatch must have persisted state")
        self._dry(prompt="please alpha fix this")
        self._dry(prompt="alpha fix and beta build together")
        self.assertEqual(self._snapshot(), before)

    def test_parked_dry_run_mirrors_exit_3_and_persists_nothing(self) -> None:
        code, out = self._dry(prompt="alpha fix and beta build together")
        self.assertEqual(code, runner.EXIT_BLOCKED)
        self.assertEqual(code, 3)
        self.assertEqual(out["selection"]["mode"], "parked")
        self.assertEqual(out["hitl"]["reason"], "ambiguous-selection")
        self.assertFalse(out["would_persist"])
        self.assertFalse((self.repo / ".gsd").exists())

    def test_fallback_dry_run_mirrors_exit_1(self) -> None:
        code, out = self._dry(prompt="write a haiku about autumn rain")
        self.assertEqual(code, runner.EXIT_FALLBACK)
        self.assertEqual(out["selection"]["mode"], "fallback")
        self.assertEqual(out["selection"]["tool"], "workbook-select")
        self.assertFalse(out["would_persist"])
        self.assertFalse((self.repo / ".gsd").exists())

    def test_cli_dry_run_twice_identical_json_and_zero_mutation(self) -> None:
        argv = [
            "--repo", str(self.repo), "--registry", str(REGISTRY),
            "dispatch", "--prompt", "watch CI and report status",
            "--dry-run", "--json",
        ]
        payloads = []
        for _ in range(2):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = runner.main(argv)
            self.assertEqual(code, runner.EXIT_OK)
            payloads.append(json.loads(out.getvalue()))
        self.assertEqual(payloads[0], payloads[1])
        self.assertEqual(payloads[0]["selection"]["tool"], "watch-pr")
        self.assertFalse(payloads[0]["would_persist"])
        self.assertFalse((self.repo / ".gsd").exists())


class TestRecordBeforeWork(RunnerCase):
    def test_record_exists_in_selected_before_any_transition(self) -> None:
        code, out = self.dispatch(prompt="please alpha fix this")
        run_id = out["work_order"]["run_id"]
        record, path = runner.find_run(self.repo, run_id)
        self.assertTrue(path.is_file())
        self.assertEqual(record["status"], "selected")
        self.assertEqual(record["transitions"][0]["to"], "selected")
        self.assertIsNone(record["verdict"])
        self.assertIn(".gsd", str(path))

    def test_selection_rationale_is_recorded(self) -> None:
        code, out = self.dispatch(prompt="please alpha fix this")
        record, _ = runner.find_run(self.repo, out["work_order"]["run_id"])
        self.assertTrue(record["selection"]["rationale"])
        log_lines = (self.repo / ".gsd/_dispatch/selections.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
        self.assertEqual(len(log_lines), 1)
        self.assertEqual(json.loads(log_lines[0])["tool"], "alpha-fix")


class TestVerdictGate(RunnerCase):
    def _verdict(self, **overrides: object) -> dict[str, Any]:
        verdict: dict[str, Any] = {
            "leg": PLAYBOOK,
            "result": "pass",
            "checks": [{"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 0}}],
        }
        verdict.update(overrides)
        return verdict

    def _run_to_verifying(self) -> str:
        code, out = self.dispatch(prompt="alpha fix the thing")
        run_id: str = out["work_order"]["run_id"]
        self.drive_to_verifying(run_id)
        return run_id

    def test_evidenced_pass_verdict_completes(self) -> None:
        run_id = self._run_to_verifying()
        code, out = runner.transition(
            self.repo, FIXTURE, run_id, "done", verdict=self._verdict()
        )
        self.assertEqual(code, runner.EXIT_COMPLETE)
        self.assertEqual(out["status"], "done")
        record, _ = runner.find_run(self.repo, run_id)
        self.assertIsNotNone(record["verdict"])

    def test_done_without_verdict_refused_and_record_unchanged(self) -> None:
        run_id = self._run_to_verifying()
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, run_id, "done")
        record, _ = runner.find_run(self.repo, run_id)
        self.assertEqual(record["status"], "verifying")
        self.assertIsNone(record["verdict"])

    def test_failing_verdict_refused(self) -> None:
        run_id = self._run_to_verifying()
        with self.assertRaises(runner.GateRefused):
            runner.transition(
                self.repo, FIXTURE, run_id, "done",
                verdict=self._verdict(result="fail"),
            )

    def test_failed_command_evidence_refused(self) -> None:
        run_id = self._run_to_verifying()
        verdict = self._verdict(
            checks=[{"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 1}}]
        )
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)

    def test_evidence_free_check_refused(self) -> None:
        run_id = self._run_to_verifying()
        verdict = self._verdict(checks=[{"name": "tests", "evidence": {}}])
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)

    def test_undeclared_leg_refused(self) -> None:
        run_id = self._run_to_verifying()
        with self.assertRaises(runner.GateRefused):
            runner.transition(
                self.repo, FIXTURE, run_id, "done",
                verdict=self._verdict(leg="plugins/pstack/skills/poteto-mode/playbooks/build.md"),
            )

    def test_missing_artefact_evidence_refused(self) -> None:
        run_id = self._run_to_verifying()
        verdict = self._verdict(
            checks=[{"name": "tests", "evidence": {"artefact": "no-such-file.txt"}}]
        )
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)

    def test_artefact_evidence_accepted_when_present(self) -> None:
        (self.repo / "evidence.txt").write_text("proof\n", encoding="utf-8")
        run_id = self._run_to_verifying()
        verdict = self._verdict(
            checks=[{"name": "tests", "evidence": {"artefact": "evidence.txt"}}]
        )
        code, _ = runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)
        self.assertEqual(code, runner.EXIT_COMPLETE)

    def test_illegal_transitions_refused(self) -> None:
        code, out = self.dispatch(prompt="alpha fix the thing")
        run_id = out["work_order"]["run_id"]
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, run_id, "verifying")
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, run_id, "done", verdict=self._verdict())
        with self.assertRaises(runner.RunnerError):
            runner.transition(self.repo, FIXTURE, run_id, "bogus-state")


class TestSingleWriter(RunnerCase):
    def test_planning_write_refused(self) -> None:
        with self.assertRaises(runner.GateRefused):
            runner.assert_state_path(self.repo, Path(".planning/STATE.md"))

    def test_path_escape_refused(self) -> None:
        with self.assertRaises(runner.GateRefused):
            runner.run_record_path(self.repo, "../evil", "run-x")
        with self.assertRaises(runner.GateRefused):
            runner.assert_state_path(self.repo, Path("/etc/passwd"))

    def test_gsd_path_accepted(self) -> None:
        resolved = runner.assert_state_path(self.repo, Path(".gsd/alpha-fix/state.json"))
        self.assertTrue(str(resolved).startswith(str((self.repo / ".gsd").resolve())))


class TestResume(RunnerCase):
    def test_killed_run_resumes_honestly(self) -> None:
        code, out = self.dispatch(prompt="alpha fix again")
        run_id = out["work_order"]["run_id"]
        runner.transition(self.repo, FIXTURE, run_id, "running")
        report = runner.resume(self.repo, run_id)
        self.assertTrue(report["interrupted"])
        self.assertFalse(report["terminal"])
        self.assertEqual(report["status"], "running")
        self.assertFalse(report["verdict_recorded"])
        self.assertIn("verifying", report["next_allowed"])

    def test_completed_run_reports_terminal(self) -> None:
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

    def test_unknown_run_raises(self) -> None:
        with self.assertRaises(runner.RunnerError):
            runner.resume(self.repo, "run-does-not-exist")


class TestRealRegistryDispatch(RunnerCase):
    def setUp(self) -> None:
        super().setUp()
        self.registry = tool_registry.load_registry(REGISTRY)

    def test_explicit_dispatch_of_real_tool(self) -> None:
        code, out = runner.dispatch(
            self.repo, self.registry, prompt="", explicit="ci-ship"
        )
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["work_order"]["tool"], "ci-ship")
        self.assertEqual(out["work_order"]["state_dir"], ".gsd/ci-ship")
        record, path = runner.find_run(self.repo, out["work_order"]["run_id"])
        self.assertEqual(record["tool"], "ci-ship")
        self.assertIn(".gsd", str(path))

    def test_every_real_tool_dispatches_explicitly(self) -> None:
        for tool in self.registry["tools"]:
            with self.subTest(tool=tool["name"]):
                code, out = runner.dispatch(
                    self.repo, self.registry, prompt="", explicit=tool["name"]
                )
                self.assertIn(code, (runner.EXIT_OK, runner.EXIT_FALLBACK))
                self.assertEqual(out["work_order"]["tool"], tool["name"])

    def test_autonomous_selection_against_real_registry(self) -> None:
        # The router's own canonical case: this prompt is ci-ship's
        # shape in suite_route's self-test fixtures.
        code, out = runner.dispatch(
            self.repo, self.registry, prompt="watch CI and land the PR"
        )
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["selection"]["mode"], "autonomous")
        self.assertEqual(out["work_order"]["tool"], "ci-ship")
        self.assertTrue(out["selection"]["cues_matched"])

    def test_real_registry_below_threshold_falls_back(self) -> None:
        code, out = runner.dispatch(
            self.repo, self.registry, prompt="write a haiku about autumn rain"
        )
        self.assertEqual(code, runner.EXIT_FALLBACK)
        self.assertEqual(out["work_order"]["tool"], "workbook-select")

    def test_single_name_bonus_is_exactly_five(self) -> None:
        # Single-+5: the bare name contributes exactly one +5 in total,
        # hyphenated or spaced -- never the bare pattern plus a name
        # bonus stacked on top.
        ci_ship = next(
            tool for tool in self.registry["tools"] if tool["name"] == "ci-ship"
        )
        for text in ("ci-ship", "ci ship", "please run ci-ship now"):
            with self.subTest(text=text):
                score, matched = runner.score_tool(text, ci_ship)
                self.assertEqual(score, 5)
                self.assertEqual(len(matched), 1)

    def test_watch_only_routes_to_watch_pr_with_babysit_workbook(self) -> None:
        code, out = runner.dispatch(
            self.repo, self.registry, prompt="watch CI and report status"
        )
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["selection"]["mode"], "autonomous")
        self.assertEqual(out["selection"]["tool"], "watch-pr")
        self.assertEqual(
            out["selection"]["workbook"],
            "plugins/pstack/skills/poteto-mode/playbooks/babysit.md",
        )
        self.assertEqual(out["work_order"]["tool"], "watch-pr")
        self.assertEqual(out["work_order"]["state_dir"], ".gsd/watch-pr")

    def test_watch_and_land_still_routes_to_ci_ship_never_watch_pr(self) -> None:
        code, out = runner.dispatch(
            self.repo, self.registry, prompt="watch CI and land the PR"
        )
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["selection"]["mode"], "autonomous")
        self.assertEqual(out["selection"]["tool"], "ci-ship")
        self.assertNotEqual(out["selection"]["tool"], "watch-pr")
        self.assertEqual(
            out["selection"]["workbook"],
            "plugins/pstack/skills/poteto-mode/playbooks/shipping.md",
        )

    def test_selection_workbook_is_the_sole_declared_leg(self) -> None:
        expected = {
            "watch-pr": "plugins/pstack/skills/poteto-mode/playbooks/babysit.md",
            "ci-ship": "plugins/pstack/skills/poteto-mode/playbooks/shipping.md",
        }
        for tool_name, workbook in expected.items():
            with self.subTest(tool=tool_name):
                code, out = runner.dispatch(
                    self.repo, self.registry, prompt="", explicit=tool_name
                )
                self.assertEqual(code, runner.EXIT_OK)
                self.assertEqual(out["selection"]["workbook"], workbook)


class TestConcurrencyRefusal(RunnerCase):
    """Same-tool non-terminal refusal (scan + O_EXCL claim, n5 §6):
    a live holder blocks re-dispatch naming run + next_allowed, other
    tools proceed, terminal-only proceeds, and a Barrier race has
    exactly one winner. Dry-run advisory scan stays advisory."""

    def _complete_alpha(self, run_id: str) -> None:
        self.drive_to_verifying(run_id)
        verdict = {
            "leg": PLAYBOOK, "result": "pass",
            "checks": [{"name": "tests",
                        "evidence": {"command": "pytest -q", "exit_code": 0}}],
        }
        runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)

    def test_sequential_same_tool_refused_naming_holder(self) -> None:
        code, out = self.dispatch(prompt="please alpha fix this")
        self.assertEqual(code, runner.EXIT_OK)
        run_id = out["work_order"]["run_id"]
        code, refused = self.dispatch(prompt="please alpha fix this again")
        self.assertEqual(code, runner.EXIT_BLOCKED)
        self.assertEqual(refused["refusal"]["existing_run_id"], run_id)
        self.assertEqual(refused["refusal"]["status"], "selected")
        self.assertIn("running", refused["refusal"]["next_allowed"])
        self.assertEqual(refused["lock_holders"][0]["run_id"], run_id)
        records = list((self.repo / ".gsd").glob("*/runs/*.json"))
        self.assertEqual(len(records), 1)

    def test_other_tool_proceeds_and_terminal_only_proceeds(self) -> None:
        _, out = self.dispatch(prompt="please alpha fix this")
        run_id = out["work_order"]["run_id"]
        code, beta = self.dispatch(prompt="please beta build this")
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(beta["work_order"]["tool"], "beta-build")
        self._complete_alpha(run_id)
        code, again = self.dispatch(prompt="please alpha fix this again")
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(again["work_order"]["tool"], "alpha-fix")

    def test_dry_run_advisory_names_holder_and_persists_nothing(self) -> None:
        _, out = self.dispatch(prompt="please alpha fix this")
        run_id = out["work_order"]["run_id"]
        code, preview = runner.dispatch(
            self.repo, FIXTURE, prompt="please alpha fix this", dry_run=True
        )
        self.assertEqual(code, runner.EXIT_OK)
        self.assertFalse(preview["would_persist"])
        self.assertEqual(
            [h["run_id"] for h in preview["lock_holders"]], [run_id]
        )
        self.assertIn(
            "running", preview["lock_holders"][0]["next_allowed"]
        )
        records = list((self.repo / ".gsd").glob("*/runs/*.json"))
        self.assertEqual(len(records), 1)

    def test_barrier_race_exactly_one_winner(self) -> None:
        barrier = threading.Barrier(2)
        results = []
        errors = []

        def worker() -> None:
            try:
                barrier.wait(timeout=10)
                results.append(
                    runner.dispatch(
                        self.repo, FIXTURE, prompt="please alpha fix this"
                    )
                )
            except BaseException as exc:  # surfaced by assertions below
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 2)
        wins = [out for code, out in results if code == runner.EXIT_OK]
        losses = [
            out for code, out in results if code == runner.EXIT_BLOCKED
        ]
        self.assertEqual(len(wins), 1, results)
        self.assertEqual(len(losses), 1, results)
        winner_id = wins[0]["work_order"]["run_id"]
        self.assertEqual(
            losses[0]["refusal"]["existing_run_id"], winner_id
        )
        records = list((self.repo / ".gsd").glob("*/runs/*.json"))
        self.assertEqual([p.name for p in records], [f"{winner_id}.json"])

    def test_transitions_closed_set_unchanged(self) -> None:
        self.assertEqual(
            set(runner.TRANSITIONS),
            {
                "selected", "running", "verifying", "parked-hitl",
                "done", "blocked", "failed",
            },
        )
        for state in runner.TERMINAL:
            self.assertEqual(runner.TRANSITIONS[state], ())


class TestNearMissWarning(RunnerCase):
    WARN_KEYS = ("warnings", "near_miss")

    def select(self, prompt: str, explicit: str | None = None, strict: bool=False) -> Any:
        return runner.select_tool(FIXTURE, prompt, explicit, strict_first_token=strict)

    def assertSelectionUnchanged(self, prompt: str) -> Any:
        selection = self.select(prompt)
        stripped = {k: v for k, v in selection.items() if k not in self.WARN_KEYS}
        self.assertEqual(stripped, runner._select_tool(FIXTURE, prompt, None))
        return selection

    def test_separator_variant_warns_and_keeps_routing(self) -> None:
        selection = self.assertSelectionUnchanged("alpha_fix do it")
        self.assertEqual(selection["near_miss"]["reason"], "separator")
        self.assertEqual(selection["near_miss"]["token"], "alpha_fix")
        self.assertEqual(selection["near_miss"]["suggestions"], ["alpha-fix"])
        self.assertEqual(len(selection["warnings"]), 1)
        self.assertIn("'alpha_fix'", selection["warnings"][0])
        self.assertIn("alpha-fix", selection["warnings"][0])
        self.assertIn(f"mode {selection['mode']}", selection["warnings"][0])
        self.assertNotEqual(selection["mode"], "explicit_first_token")

    def test_prefix_warns(self) -> None:
        selection = self.assertSelectionUnchanged("alpha-f do it")
        self.assertEqual(selection["near_miss"]["reason"], "prefix")
        self.assertEqual(selection["near_miss"]["suggestions"], ["alpha-fix"])

    def test_typo_warns(self) -> None:
        selection = self.assertSelectionUnchanged("alpha-fx do it")
        self.assertEqual(selection["near_miss"]["reason"], "typo")
        self.assertEqual(selection["near_miss"]["suggestions"], ["alpha-fix"])

    def test_slash_prefixed_plain_slug_warns(self) -> None:
        selection = self.assertSelectionUnchanged("/alpha-fx do it")
        self.assertEqual(selection["near_miss"]["reason"], "typo")
        self.assertEqual(selection["near_miss"]["token"], "alpha-fx")
        self.assertEqual(selection["near_miss"]["suggestions"], ["alpha-fix"])

    def test_exact_first_token_has_no_warning(self) -> None:
        for prompt in ("alpha-fix do the thing", "/alpha-fix: do the thing"):
            selection = self.select(prompt)
            self.assertEqual(selection["mode"], "explicit_first_token")
            for key in self.WARN_KEYS:
                self.assertNotIn(key, selection)

    def test_free_text_has_no_warning(self) -> None:
        for prompt in ("please alpha fix this", "frobnicate the widget", "", "alpha fix", "write a haiku"):
            selection = self.select(prompt)
            for key in self.WARN_KEYS:
                self.assertNotIn(key, selection, prompt)
            self.assertEqual(selection, runner._select_tool(FIXTURE, prompt, None))

    def test_explicit_tool_never_warns(self) -> None:
        selection = self.select("alpha_fix do it", explicit="beta-build")
        self.assertEqual(selection["mode"], "explicit")
        self.assertEqual(selection["tool"], "beta-build")
        for key in self.WARN_KEYS:
            self.assertNotIn(key, selection)
        # strict does not trip on an explicit tool either
        self.assertEqual(self.select("alpha_fix do it", explicit="beta-build", strict=True)["tool"], "beta-build")

    def test_near_miss_is_pure_and_bounded(self) -> None:
        by_name = tool_registry.tools_by_name(FIXTURE)
        self.assertIsNone(runner.near_miss(by_name, ""))
        self.assertIsNone(runner.near_miss(by_name, "   "))
        self.assertIsNone(runner.near_miss(by_name, "alpha-fix"))
        self.assertIsNone(runner.near_miss(by_name, "alpha"))  # plain word, no slash
        self.assertIsNone(runner.near_miss(by_name, "zzzz-qqqq"))
        names = {f"cmd-{c}": {"name": f"cmd-{c}"} for c in "abcde"}
        near = runner.near_miss(names, "cmd-")
        self.assertIsNone(near)  # trailing separator is not name-shaped
        near = runner.near_miss(names, "/cmd-")
        self.assertEqual(near["reason"], "prefix")
        self.assertEqual(near["suggestions"], ["cmd-a", "cmd-b", "cmd-c"])
        self.assertLessEqual(len(near["suggestions"]), runner.NEAR_MISS_MAX_SUGGESTIONS)

    def test_strict_error_text_is_truthful(self) -> None:
        warned = self.select("alpha_fix do it")["warnings"][0]
        with self.assertRaises(runner.RunnerError) as ctx:
            self.select("alpha_fix do it", strict=True)
        message = str(ctx.exception)
        self.assertIn("first token 'alpha_fix' is not a registered subcommand; did you mean alpha-fix?", message)
        self.assertIn("Nothing was recorded", message)
        self.assertNotIn("Routing continued", message)
        self.assertNotIn("make this an error", message)
        self.assertNotEqual(message, warned)

    def test_non_strict_warning_text_unchanged(self) -> None:
        warned = self.select("alpha_fix do it")["warnings"][0]
        self.assertIn("Routing continued autonomously", warned)
        self.assertIn("--strict-first-token", warned)
        self.assertNotIn("Nothing was recorded", warned)

    def test_strict_dispatch_records_nothing(self) -> None:
        for dry_run in (False, True):
            with self.assertRaises(runner.RunnerError):
                runner.dispatch(self.repo, FIXTURE, prompt="alpha_fix do it",
                                dry_run=dry_run, strict_first_token=True)
        self.assertEqual(sorted(self.repo.rglob("*.json")), [])
        self.assertFalse((self.repo / ".gsd/_dispatch/selections.jsonl").exists())

    def test_strict_does_not_affect_clean_prompts(self) -> None:
        code, out = runner.dispatch(self.repo, FIXTURE, prompt="please alpha fix this",
                                    strict_first_token=True)
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["work_order"]["tool"], "alpha-fix")
        self.assertNotIn("warnings", out["selection"])

    def test_default_dispatch_writes_run_and_log_as_before(self) -> None:
        expected_code, _ = runner.dispatch(self.repo, FIXTURE, prompt="alpha_fix do it", dry_run=True)
        code, out = self.dispatch(prompt="alpha_fix do it")
        self.assertEqual(code, expected_code)
        self.assertEqual(len(out["selection"]["warnings"]), 1)
        record, _ = runner.find_run(self.repo, out["work_order"]["run_id"])
        self.assertNotIn("warnings", record["selection"])
        self.assertNotIn("near_miss", record["selection"])
        lines = (self.repo / ".gsd/_dispatch/selections.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(sorted(json.loads(lines[0])), sorted(runner.suite_route.SELECTION_LOG_KEYS))

    def _cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        registry_path = self.repo / "registry.json"
        registry_path.write_text(json.dumps(FIXTURE), encoding="utf-8")
        state_repo = self.repo / "state"
        state_repo.mkdir(exist_ok=True)
        return subprocess.run(
            [sys.executable, str(SCRIPTS / "runner.py"), "--repo", str(state_repo),
             "--registry", str(registry_path), "dispatch", "--dry-run", *args],
            capture_output=True, text=True, timeout=60,
        )

    def test_cli_warns_on_stderr_and_keeps_exit_code(self) -> None:
        expected_code, _ = runner.dispatch(self.repo, FIXTURE, prompt="alpha_fix do it", dry_run=True)
        proc = self._cli("--prompt", "alpha_fix do it")
        self.assertEqual(proc.returncode, expected_code)
        self.assertIn("WARNING:", proc.stderr)
        self.assertIn("alpha-fix", proc.stderr)
        self.assertNotIn("WARNING:", proc.stdout)

    def test_cli_clean_prompt_has_empty_stderr(self) -> None:
        proc = self._cli("--prompt", "please alpha fix this")
        self.assertEqual(proc.returncode, runner.EXIT_OK)
        self.assertEqual(proc.stderr, "")

    def test_cli_strict_first_token_is_usage_error(self) -> None:
        proc = self._cli("--prompt", "alpha_fix do it", "--strict-first-token")
        self.assertEqual(proc.returncode, runner.EXIT_USAGE)
        self.assertTrue(proc.stdout.startswith("ERROR:"))
        self.assertIn("alpha-fix", proc.stdout)
        self.assertNotIn("WARNING:", proc.stderr)


class TestHardening(RunnerCase):
    def start(self) -> str:
        run_id: str = self.dispatch(prompt="please alpha fix this")[1]["work_order"]["run_id"]
        return run_id

    def cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        registry = self.repo / "registry.json"
        registry.write_text(json.dumps(FIXTURE), encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(SCRIPTS / "runner.py"), "--repo", str(self.repo),
             "--registry", str(registry), *args],
            capture_output=True, text=True, timeout=60,
        )

    def test_concurrent_conflicting_transitions_admit_one(self) -> None:
        run_id = self.start()
        self.drive_to_verifying(run_id)
        persist = runner._persist
        entered = threading.Barrier(2)
        outcomes: list[str] = []

        def slow_persist(repo: Path, record: dict[str, Any]) -> Any:
            # Unlocked, both movers arrive here having read "verifying".
            with contextlib.suppress(threading.BrokenBarrierError):
                entered.wait(timeout=0.5)
            return persist(repo, record)

        def move(target: str) -> None:
            try:
                runner.transition(self.repo, FIXTURE, run_id, target)
                outcomes.append(target)
            except runner.GateRefused:
                outcomes.append("refused")

        with mock.patch.object(runner, "_persist", slow_persist):
            movers = [threading.Thread(target=move, args=(to,)) for to in ("blocked", "failed")]
            for mover in movers:
                mover.start()
            for mover in movers:
                mover.join(timeout=10)
        self.assertEqual(outcomes.count("refused"), 1, outcomes)
        record, _ = runner.find_run(self.repo, run_id)
        self.assertIn(record["status"], outcomes)
        self.assertEqual(len(record["transitions"]), 4)

    def test_transition_refuses_a_run_that_moved_since_it_was_read(self) -> None:
        run_id = self.start()
        runner.transition(self.repo, FIXTURE, run_id, "running")
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, run_id, "failed", expect_transitions=1)

    def test_pattern_and_path_run_ids_are_rejected(self) -> None:
        run_id = self.start()
        for bad in ("*", "run-*", "../x", f"a/../{run_id}", f"{run_id}\n", ""):
            with self.subTest(run_id=bad):
                with self.assertRaises(runner.RunnerError):
                    runner.transition(self.repo, FIXTURE, bad, "failed")
        self.assertEqual(runner.find_run(self.repo, run_id)[0]["status"], "selected")

    def test_cli_errors_exit_2_not_fallback(self) -> None:
        run_id = self.start()
        missing = self.cli("transition", "--run", run_id, "--to", "done",
                           "--verdict", str(self.repo / "nope.json"))
        self.assertEqual(missing.returncode, runner.EXIT_USAGE, missing.stderr)
        _, path = runner.find_run(self.repo, run_id)
        path.write_text(json.dumps({"run_id": run_id}), encoding="utf-8")
        corrupt = self.cli("resume", "--run", run_id)
        self.assertEqual(corrupt.returncode, runner.EXIT_USAGE, corrupt.stderr)
        self.assertIn("corrupt", corrupt.stdout)

    def test_stray_non_object_run_file_does_not_stop_dispatch(self) -> None:
        stray = self.repo / ".gsd" / "alpha-fix" / "runs" / "stray.json"
        stray.parent.mkdir(parents=True)
        stray.write_text("[]", encoding="utf-8")
        code, _ = self.dispatch(prompt="please alpha fix this")
        self.assertEqual(code, runner.EXIT_OK)

    def test_damaged_records_are_refused_without_a_traceback(self) -> None:
        run_id = self.start()
        _, path = runner.find_run(self.repo, run_id)
        original = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**original, "transitions": [1]}), encoding="utf-8")
        with self.assertRaises(runner.RunnerError):
            runner.resume(self.repo, run_id)
        path.write_text(json.dumps({**original, "status": [], "transitions": 5}), encoding="utf-8")
        code, _ = self.dispatch(prompt="please alpha fix this")
        self.assertEqual(code, runner.EXIT_BLOCKED)

    def test_non_utf8_prompt_and_note_are_persisted_as_valid_text(self) -> None:
        code, out = self.dispatch(prompt="please alpha fix caf\udce9")
        self.assertEqual(code, runner.EXIT_OK)
        run_id = out["work_order"]["run_id"]
        runner.transition(self.repo, FIXTURE, run_id, "running", note="n\udce9")
        record, _ = runner.find_run(self.repo, run_id)
        self.assertEqual(record["transitions"][-1]["note"], "n?")
        self.assertTrue(record["prompt"].endswith("caf?"))

    def test_secret_in_tuple_verdict_evidence_is_redacted(self) -> None:
        run_id = self.start()
        self.drive_to_verifying(run_id)
        secret = "ghp_" + "a1" * 15  # built at runtime: no secret-shaped literal is tracked
        verdict = {"leg": PLAYBOOK, "result": "pass", "checks": [
            {"name": "tests", "evidence": {"command": ("run", secret), "exit_code": 0}},
        ]}
        runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)
        _, path = runner.find_run(self.repo, run_id)
        self.assertNotIn(secret, path.read_text(encoding="utf-8"))

    def test_secret_shaped_artefact_path_is_kept_and_still_validates(self) -> None:
        artefact = "docs/sk" "-learn-comparison-report.md"  # matches the sk- pattern
        (self.repo / "docs").mkdir()
        (self.repo / artefact).write_text("report\n", encoding="utf-8")
        run_id = self.start()
        self.drive_to_verifying(run_id)
        secret = "ghp_" + "a1" * 15
        verdict = {"leg": PLAYBOOK, "result": "pass", "checks": [
            {"name": secret, "evidence": {"artefact": artefact, "detail": secret}},
        ]}
        runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)
        record, path = runner.find_run(self.repo, run_id)
        self.assertEqual(record["verdict"]["checks"][0]["evidence"]["artefact"], artefact)
        self.assertNotIn(secret, path.read_text(encoding="utf-8"))
        tool = runner.tool_registry.tools_by_name(FIXTURE)[record["tool"]]
        self.assertEqual(runner.validate_verdict(self.repo, tool, record["verdict"]), [])

    def test_record_naming_another_file_is_corrupt_and_not_copied(self) -> None:
        run_id = self.start()
        _, path = runner.find_run(self.repo, run_id)
        original = json.loads(path.read_text(encoding="utf-8"))
        for field, value in (("run_id", "run-other"), ("tool", "beta-build")):
            with self.subTest(field=field):
                path.write_text(json.dumps({**original, field: value}), encoding="utf-8")
                with self.assertRaises(runner.RunnerError):
                    runner.transition(self.repo, FIXTURE, run_id, "running")
                self.assertEqual([p.resolve() for p in (self.repo / ".gsd").glob("*/runs/*.json")],
                                 [path.resolve()])

    def test_dotted_run_ids_keep_their_own_lock_file(self) -> None:
        with mock.patch.object(runner, "_run_id", return_value="run-1.2"):
            run_id = self.start()
        runner.transition(self.repo, FIXTURE, run_id, "running")
        _, path = runner.find_run(self.repo, run_id)
        self.assertEqual([p.name for p in path.parent.glob("*.lock")], ["run-1.2.lock"])


if __name__ == "__main__":
    unittest.main()
