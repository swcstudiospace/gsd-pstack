"""Stdlib unittest suite for omp-plugin/scripts/ralph_milestone_tool.py.

Covers the SPE-47143 P6 acceptance paths in tempdirs with injected bodies
(no network, no real planning-dir writes; the runs dir is injected):
(a) synthetic milestone completes in 2 iterations with a done record and
loop summary on disk, (b) stall escalates to HITL, (c) an unhardened
judgement criterion escalates pre-loop with the body never called,
(d) a hardened judgement criterion loops as evidence, (e) a failing
workbook check after loop-complete is rework (never done, fail verdict
recorded), (f) bound exhaustion, (g) record-first + killed-run
resumability. Deterministic; no sleeping.
"""

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name + "_under_test", SCRIPTS / f"{name}.py")
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {name} from {SCRIPTS}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tool = _load("ralph_milestone_tool")
run_record = _load("run_record")
verdict_gate = _load("verdict_gate")

RalphMilestoneError = tool.RalphMilestoneError
run_milestone_tool = tool.run_milestone_tool
milestone_criteria = tool.milestone_criteria
harden_criteria = tool.harden_criteria


def _statuses(*rows: tuple[str, bool, str]) -> list[dict[str, Any]]:
    return [
        {"phase": phase, "complete": complete, "verification": verification}
        for phase, complete, verification in rows
    ]


class ToolCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.runs = self.base / "runs"
        self.repo = self.base / "repo"
        self.repo.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def load_record(self, run_id: str) -> dict[str, Any]:
        record: dict[str, Any] = run_record.load_run(self.runs, run_id)
        return record


class TestMilestoneCriteria(ToolCase):
    def test_ids_and_live_ctx_evaluation(self) -> None:
        criteria = milestone_criteria(
            _statuses(("01", False, "pending"), ("02", True, "passed"))
        )
        self.assertEqual(
            [c["id"] for c in criteria],
            ["phase-1-complete", "phase-2-complete"],
        )
        self.assertTrue(all(c["kind"] == "evidence" for c in criteria))
        ctx = {
            "phase_statuses": _statuses(
                ("01", False, "pending"), ("02", True, "passed")
            )
        }
        self.assertEqual(criteria[0]["evaluate"](ctx)[0], False)
        self.assertEqual(criteria[1]["evaluate"](ctx)[0], True)
        # Body refreshes the same ctx list; the closure sees the new state.
        ctx["phase_statuses"][0].update(complete=True, verification="passed")
        met, evidence = criteria[0]["evaluate"](ctx)
        self.assertTrue(met)
        self.assertIn("01", evidence)

    def test_missing_phase_is_unmet_not_a_crash(self) -> None:
        criteria = milestone_criteria(_statuses(("01", False, "pending")))
        met, evidence = criteria[0]["evaluate"]({"phase_statuses": []})
        self.assertFalse(met)
        self.assertIn("no status", evidence)

    def test_malformed_statuses_raise_typed_error(self) -> None:
        bad_inputs = [
            "not-a-list",
            [{"complete": True}],
            [{"phase": "01", "complete": "yes"}],
            [{"phase": "01", "verification": 7}],
            [{"phase": ""}],
        ]
        for bad in bad_inputs:
            with self.assertRaises(RalphMilestoneError, msg=repr(bad)):
                milestone_criteria(bad)


class TestHardenCriteria(ToolCase):
    def test_judgement_with_hardener_becomes_evidence(self) -> None:
        hardener = lambda ctx: (True, "checked")  # noqa: E731
        hardened, hitl = harden_criteria(
            [{"id": "looks-good", "kind": "judgement"}], {"looks-good": hardener}
        )
        self.assertEqual(hitl, [])
        self.assertEqual(len(hardened), 1)
        self.assertEqual(hardened[0]["id"], "looks-good")
        self.assertEqual(hardened[0]["kind"], "evidence")
        self.assertEqual(hardened[0]["hardened_from"], "judgement")
        self.assertIs(hardened[0]["evaluate"], hardener)

    def test_judgement_without_hardener_goes_to_hitl(self) -> None:
        hardened, hitl = harden_criteria(
            [
                {"id": "ev-1", "kind": "evidence", "evaluate": lambda ctx: (True, "e")},
                {"id": "vibes", "kind": "judgement"},
            ],
            {},
        )
        self.assertEqual([c["id"] for c in hardened], ["ev-1"])
        self.assertEqual(hitl, ["vibes"])

    def test_bad_hardener_and_duplicate_ids_raise(self) -> None:
        with self.assertRaises(RalphMilestoneError):
            harden_criteria(
                [{"id": "j", "kind": "judgement"}], {"j": "not-callable"}
            )
        with self.assertRaises(RalphMilestoneError):
            harden_criteria(
                [
                    {"id": "dup", "kind": "evidence", "evaluate": lambda ctx: (True, "e")},
                    {"id": "dup", "kind": "judgement"},
                ],
                {},
            )


class TestCompletion(ToolCase):
    # (a) synthetic milestone completes in 2 iterations, record done.
    def test_completes_in_two_iterations_record_done_with_loop_summary(self) -> None:
        def body(ctx: dict[str, Any], index: int) -> None:
            if index == 0:
                ctx["phase_statuses"][0].update(
                    complete=True, verification="passed"
                )
            elif index == 1:
                ctx["phase_statuses"][1].update(
                    complete=True, verification="passed"
                )

        result = run_milestone_tool(
            self.repo,
            body,
            phase_statuses=_statuses(
                ("01", False, "pending"), ("02", False, "pending")
            ),
            runs_dir=self.runs,
            run_id="run-a",
        )
        self.assertEqual(result["status"], "complete")
        self.assertEqual(len(result["iterations"]), 2)
        self.assertEqual(
            result["iterations"][1]["met_ids"],
            ["phase-1-complete", "phase-2-complete"],
        )
        record = self.load_record("run-a")
        self.assertEqual(record["state"], "done")
        self.assertEqual(record["tool"], "ralph-milestone")
        self.assertEqual(
            record["selection"],
            {"mode": "explicit", "rationale": "named tool invocation"},
        )
        self.assertEqual(record["loop"]["status"], "complete")
        self.assertEqual(len(record["loop"]["iterations"]), 2)
        self.assertEqual(
            record["loop"]["iterations"][1]["met_ids"],
            ["phase-1-complete", "phase-2-complete"],
        )
        self.assertEqual(record["loop"]["iterations"][1]["progress"], 2)
        self.assertEqual(record["loop"]["hitl_required"], [])
        self.assertTrue(record["verdicts"])
        self.assertEqual(record["verdicts"][0]["status"], "pass")


class TestStallAndBound(ToolCase):
    # (b) body never progresses -> escalated_hitl after stall_limit.
    def test_stall_escalates_after_stall_limit_record_not_done(self) -> None:
        result = run_milestone_tool(
            self.repo,
            lambda ctx, _i: None,
            phase_statuses=_statuses(("01", False, "pending")),
            stall_limit=3,
            runs_dir=self.runs,
            run_id="run-stall",
        )
        self.assertEqual(result["status"], "escalated_hitl")
        self.assertEqual(len(result["iterations"]), 3)
        record = self.load_record("run-stall")
        self.assertEqual(record["state"], "failed")
        self.assertEqual(record["loop"]["status"], "escalated_hitl")

    # (f) bound exhausted before stall/completion.
    def test_bound_exhausted_record_not_done(self) -> None:
        criteria = [
            {
                "id": "c1",
                "kind": "evidence",
                "evaluate": lambda ctx: (ctx.get("n", 0) >= 1, "c1"),
            },
            {
                "id": "c2",
                "kind": "evidence",
                "evaluate": lambda ctx: (ctx.get("n", 0) >= 100, "c2"),
            },
        ]

        def body(ctx: dict[str, Any], _index: int) -> None:
            ctx["n"] = ctx.get("n", 0) + 1

        result = run_milestone_tool(
            self.repo,
            body,
            criteria=criteria,
            max_iterations=3,
            stall_limit=10,
            runs_dir=self.runs,
            run_id="run-bound",
        )
        self.assertEqual(result["status"], "bound_exhausted")
        self.assertEqual(len(result["iterations"]), 3)
        record = self.load_record("run-bound")
        self.assertEqual(record["state"], "failed")
        self.assertEqual(record["loop"]["status"], "bound_exhausted")


class TestJudgementPaths(ToolCase):
    # (c) judgement without hardener -> escalated pre-loop, body never runs.
    def test_unhardened_judgement_escalates_pre_loop(self) -> None:
        calls = []

        def body(ctx: dict[str, Any], index: int) -> None:
            calls.append(index)

        result = run_milestone_tool(
            self.repo,
            body,
            criteria=[
                {
                    "id": "looks-good",
                    "kind": "judgement",
                    "evaluate": lambda ctx: (True, "vibes"),
                }
            ],
            runs_dir=self.runs,
            run_id="run-judge",
        )
        self.assertEqual(result["status"], "escalated_hitl")
        self.assertEqual(
            result["reason"], "judgement criteria require HITL"
        )
        self.assertEqual(result["hitl_required"], ["looks-good"])
        self.assertEqual(result["iterations"], [])
        self.assertEqual(calls, [])
        record = self.load_record("run-judge")
        self.assertEqual(record["state"], "failed")
        self.assertEqual(record["loop"]["hitl_required"], ["looks-good"])
        self.assertEqual(record["loop"]["iterations"], [])

    # (d) judgement with hardener -> looped as evidence.
    def test_hardened_judgement_loops_as_evidence(self) -> None:
        def body(ctx: dict[str, Any], _index: int) -> None:
            ctx["n"] = ctx.get("n", 0) + 1

        result = run_milestone_tool(
            self.repo,
            body,
            criteria=[{"id": "looks-good", "kind": "judgement"}],
            hardeners={
                "looks-good": lambda ctx: (
                    ctx.get("n", 0) >= 2,
                    f"n={ctx.get('n', 0)}",
                )
            },
            runs_dir=self.runs,
            run_id="run-hardened",
        )
        self.assertEqual(result["status"], "complete")
        self.assertEqual(len(result["iterations"]), 2)
        self.assertEqual(
            self.load_record("run-hardened")["state"], "done"
        )


class TestWorkbookGate(ToolCase):
    def _entry_workbook(self) -> str:
        entry = verdict_gate.load_registry_entry(
            tool.DEFAULT_REGISTRY, "ralph-milestone"
        )
        workbook: str = verdict_gate.entry_workbooks(entry)[0]
        return workbook

    def _complete_statuses(self) -> list[dict[str, Any]]:
        return _statuses(("01", True, "passed"))

    # (e) failing workbook check after loop-complete -> rework, not done.
    def test_failing_workbook_is_rework_with_fail_verdict_recorded(self) -> None:
        evidence = self.base / "evidence.txt"
        evidence.write_text("workbook evidence\n", encoding="utf-8")
        workbook_id = self._entry_workbook()
        result = run_milestone_tool(
            self.repo,
            lambda ctx, _i: None,
            workbook_checks=[
                (workbook_id, evidence, [("will-fail", lambda: False)])
            ],
            phase_statuses=self._complete_statuses(),
            runs_dir=self.runs,
            run_id="run-workbook-fail",
        )
        self.assertEqual(result["status"], "rework_required")
        record = self.load_record("run-workbook-fail")
        self.assertEqual(record["state"], "failed")
        self.assertEqual(record["loop"]["status"], "rework_required")
        self.assertEqual(len(record["verdicts"]), 1)
        self.assertEqual(record["verdicts"][0]["workbook_id"], workbook_id)
        self.assertEqual(record["verdicts"][0]["status"], "fail")
        self.assertEqual(record["verdicts"][0]["checks"], ["will-fail"])

    def test_passing_workbook_completes_done(self) -> None:
        evidence = self.base / "evidence.txt"
        evidence.write_text("workbook evidence\n", encoding="utf-8")
        workbook_id = self._entry_workbook()
        result = run_milestone_tool(
            self.repo,
            lambda ctx, _i: None,
            workbook_checks=[
                (workbook_id, evidence, [("ok", lambda: True)])
            ],
            phase_statuses=self._complete_statuses(),
            runs_dir=self.runs,
            run_id="run-workbook-pass",
        )
        self.assertEqual(result["status"], "complete")
        record = self.load_record("run-workbook-pass")
        self.assertEqual(record["state"], "done")
        self.assertEqual(record["verdicts"][0]["status"], "pass")


class TestRecordFirstAndResumable(ToolCase):
    # (g) record exists in running state during work; a killed run (body
    # raises KeyboardInterrupt, which the loop does not swallow) is
    # returned by find_resumable.
    def test_record_written_before_work_and_killed_run_resumable(self) -> None:
        seen_states = []

        def body(ctx: dict[str, Any], _index: int) -> None:
            seen_states.append(self.load_record("run-killed")["state"])
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            run_milestone_tool(
                self.repo,
                body,
                phase_statuses=_statuses(("01", False, "pending")),
                runs_dir=self.runs,
                run_id="run-killed",
            )
        self.assertEqual(seen_states, ["running"])
        resumable_ids = [r["run_id"] for r in run_record.find_resumable(self.runs)]
        self.assertEqual(resumable_ids, ["run-killed"])
        self.assertEqual(self.load_record("run-killed")["state"], "running")


class TestValidation(ToolCase):
    def test_non_callable_body_and_bad_bounds_raise_before_record(self) -> None:
        with self.assertRaises(RalphMilestoneError):
            run_milestone_tool(
                self.repo, "not-callable", runs_dir=self.runs, run_id="bad-1"
            )
        with self.assertRaises(RalphMilestoneError):
            run_milestone_tool(
                self.repo,
                lambda ctx, _i: None,
                max_iterations=0,
                runs_dir=self.runs,
                run_id="bad-2",
            )
        self.assertEqual(run_record.list_runs(self.runs), [])

    def test_empty_criteria_is_error_terminal_record_failed(self) -> None:
        result = run_milestone_tool(
            self.repo,
            lambda ctx, _i: None,
            phase_statuses=[],
            runs_dir=self.runs,
            run_id="run-empty",
        )
        self.assertEqual(result["status"], "error")
        record = self.load_record("run-empty")
        self.assertEqual(record["state"], "failed")
        self.assertEqual(record["loop"]["status"], "error")


class TestRoadmapReaderAndCli(ToolCase):
    def _write_phase(self, repo: Path, dirname: str, filename: str, status: str) -> None:
        phase_dir = repo / ".planning" / "phases" / dirname
        phase_dir.mkdir(parents=True)
        (phase_dir / filename).write_text(
            f"---\nphase: {dirname}\nstatus: {status}\n---\nbody\n",
            encoding="utf-8",
        )

    def test_read_phase_statuses_from_disk(self) -> None:
        self._write_phase(self.repo, "01-alpha", "01-VERIFICATION.md", "passed")
        self._write_phase(self.repo, "02-beta", "02-VERIFICATION.md", "pending")
        statuses = tool.read_phase_statuses(self.repo)
        self.assertEqual(
            statuses,
            [
                {
                    "phase": "01-alpha",
                    "complete": True,
                    "verification": "passed",
                },
                {
                    "phase": "02-beta",
                    "complete": False,
                    "verification": "pending",
                },
            ],
        )

    def test_cli_run_complete_exit0(self) -> None:
        self._write_phase(self.repo, "01-alpha", "01-VERIFICATION.md", "passed")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = tool.main(
                [
                    "run",
                    "--repo",
                    str(self.repo),
                    "--runs-dir",
                    str(self.runs),
                    "--run-id",
                    "cli-done",
                ]
            )
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["status"], "complete")
        self.assertEqual(payload["run_id"], "cli-done")
        self.assertNotIn("record", payload)
        self.assertEqual(self.load_record("cli-done")["state"], "done")

    def test_cli_run_incomplete_exit1(self) -> None:
        self._write_phase(self.repo, "01-alpha", "01-VERIFICATION.md", "pending")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = tool.main(
                [
                    "run",
                    "--repo",
                    str(self.repo),
                    "--runs-dir",
                    str(self.runs),
                    "--run-id",
                    "cli-stall",
                    "--stall-limit",
                    "2",
                ]
            )
        self.assertEqual(code, 1)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["status"], "escalated_hitl")

    def test_cli_usage_error_exit2(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                tool.main([])
        self.assertEqual(ctx.exception.code, 2)


class TestRegistry(ToolCase):
    def test_registry_71_names_and_flagship_entry_declares_legs(self) -> None:
        registry = json.loads(
            (REPO_ROOT / "omp-plugin" / "registry" / "tools.json").read_text(
                encoding="utf-8"
            )
        )
        names = [entry["name"] for entry in registry["tools"]]
        self.assertEqual(len(names), 79)
        self.assertEqual(names.count("ralph-milestone"), 1)
        entry = next(e for e in registry["tools"] if e["name"] == "ralph-milestone")
        self.assertTrue(verdict_gate.entry_workbooks(entry))


if __name__ == "__main__":
    unittest.main()
