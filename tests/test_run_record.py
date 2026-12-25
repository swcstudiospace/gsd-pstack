"""Stdlib unittest suite for omp-plugin/scripts/run_record.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
no network, no writes outside temp dirs.
Run: python3 -m unittest discover -s tests

Assumption (parallel lanes): the positive ``done`` tests and the
entry-without-verdicts refusal need the sibling gate module
``omp-plugin/scripts/verdict_gate.py`` (P4 VerdictGate lane). They are
skipped while that file has not landed and run for real once every lane
has joined; the orchestrator runs the full suite after the join.
The refusal of ``done`` without an entry needs no gate and always runs.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "run_record.py"
GATE_SCRIPT = SCRIPT.parent / "verdict_gate.py"
# Built by concatenation on purpose: this test file must itself pass the
# single-writer scan, which flags a marker+call on one line in a test.
RUNS_MARKER = ".gsd/" + "runs"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_record_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


run_record = _load()

EXPLICIT = {"mode": "explicit", "rationale": "named by user"}


def _entry(workbooks: tuple[str, ...] = ("wb-1",)) -> dict[str, Any]:
    """A frozen registry ENTRY (tools.json shape) for the gate calls."""
    return {
        "name": "demo-tool",
        "selection_cues": ["demo"],
        "subagent_kind": "task",
        "skills": [],
        "workbooks": list(workbooks),
        "termination": "demo terminates",
        "failure_behaviour": "demo fails closed",
        "coverage_status": "covered",
    }


class RunRecordCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.runs = self.tmp / "runs"

    def create(self, run_id: str = "run-1", now: int = 1000, tool: str = "demo-tool",
               selection: dict[str, str] | None = None) -> dict[str, Any]:
        record: dict[str, Any] = run_record.create_run(
            self.runs, run_id, tool, selection or dict(EXPLICIT), now=now
        )
        return record

    def running(self, run_id: str = "run-1", now: int = 1000) -> dict[str, Any]:
        record = self.create(run_id, now=now)
        run_record.transition(record, "running", now=now + 1)
        return record

    def evidence(self, body: str = "evidence body\n") -> Path:
        path = self.tmp / "evidence.txt"
        path.write_text(body, encoding="utf-8")
        return path

    def passing_verdict(self, body: str = "evidence body\n",
                        workbook_id: str = "wb-1") -> dict[str, Any]:
        path = self.evidence(body)
        return {
            "workbook_id": workbook_id,
            "status": "pass",
            "evidence_path": str(path),
            "evidence_digest": hashlib.sha256(path.read_bytes()).hexdigest(),
            "checks": ["demo check"],
        }


class TestCreate(unittest.TestCase):
    def test_allowed_writers_is_exactly_the_frozen_set(self) -> None:
        self.assertEqual(
            set(run_record.ALLOWED_WRITERS),
            {"run_record.py", "verdict_gate.py"},
        )


class TestCreateBeforeWork(RunRecordCase):
    def test_file_exists_in_planned_state_with_frozen_shape(self) -> None:
        record = self.create(now=1234)
        path = self.runs / "run-1.json"
        self.assertTrue(path.is_file())
        on_disk = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(on_disk, record)
        self.assertEqual(
            set(on_disk),
            {
                "run_id",
                "tool",
                "state",
                "selection",
                "verdicts",
                "created_at",
                "updated_at",
            },
        )
        self.assertEqual(on_disk["state"], "planned")
        self.assertEqual(on_disk["selection"], EXPLICIT)
        self.assertEqual(on_disk["verdicts"], [])
        self.assertEqual(on_disk["created_at"], 1234)
        self.assertEqual(on_disk["updated_at"], 1234)

    def test_duplicate_create_refused_and_original_untouched(self) -> None:
        self.create(now=1000)
        before = (self.runs / "run-1.json").read_text(encoding="utf-8")
        with self.assertRaises(run_record.DuplicateRunError):
            self.create(now=2000, tool="other-tool")
        self.assertEqual(
            (self.runs / "run-1.json").read_text(encoding="utf-8"), before
        )

    def test_invalid_run_ids_refused(self) -> None:
        for bad in ("", "../evil", "a/b", "a\\b", ".hidden", "x.json"):
            with self.subTest(run_id=bad):
                with self.assertRaises(run_record.RunRecordError):
                    run_record.create_run(
                        self.runs, bad, "demo-tool", dict(EXPLICIT), now=1
                    )

    def test_invalid_selection_refused(self) -> None:
        for bad_selection in (
            {"mode": "guess", "rationale": "x"},
            {"rationale": "x"},
            {"mode": "autonomous", "rationale": ""},
            {"mode": "autonomous"},
            "explicit",
        ):
            with self.subTest(selection=bad_selection):
                with self.assertRaises(run_record.RunRecordError):
                    run_record.create_run(
                        self.runs, "run-1", "demo-tool", bad_selection, now=1
                    )

    def test_autonomous_selection_with_rationale_accepted(self) -> None:
        record = self.create(
            selection={"mode": "autonomous", "rationale": "top score 3"}
        )
        self.assertEqual(record["selection"]["mode"], "autonomous")
        self.assertEqual(record["selection"]["rationale"], "top score 3")


class TestTransitions(RunRecordCase):
    def test_planned_to_running_then_failed(self) -> None:
        record = self.running(now=1000)
        self.assertEqual(record["state"], "running")
        self.assertEqual(record["updated_at"], 1001)
        run_record.transition(record, "failed", now=1002)
        self.assertEqual(record["state"], "failed")
        self.assertEqual(record["updated_at"], 1002)

    def test_illegal_edges_refused_and_state_unchanged(self) -> None:
        planned = self.create("run-1")
        for target in ("planned", "done", "failed"):
            with self.subTest(leg=f"planned->{target}"):
                with self.assertRaises(run_record.IllegalTransitionError):
                    run_record.transition(planned, target, entry=_entry())
                self.assertEqual(planned["state"], "planned")

        running = self.running("run-2")
        for target in ("planned", "running"):
            with self.subTest(leg=f"running->{target}"):
                with self.assertRaises(run_record.IllegalTransitionError):
                    run_record.transition(running, target)
                self.assertEqual(running["state"], "running")

        for terminal in ("done", "failed"):
            record = self.create(run_id=f"run-{terminal}")
            record["state"] = terminal
            for target in ("planned", "running", "done", "failed"):
                with self.subTest(leg=f"{terminal}->{target}"):
                    with self.assertRaises(run_record.IllegalTransitionError):
                        run_record.transition(record, target, entry=_entry())

    def test_unknown_target_state_refused(self) -> None:
        record = self.create()
        with self.assertRaises(run_record.IllegalTransitionError):
            run_record.transition(record, "paused")

    def test_done_without_entry_refused(self) -> None:
        record = self.running()
        record["verdicts"] = [self.passing_verdict()]
        with self.assertRaises(run_record.RunRecordError):
            run_record.transition(record, "done")
        self.assertEqual(record["state"], "running")


@unittest.skipUnless(
    GATE_SCRIPT.is_file(),
    "verdict_gate.py lane has not landed in this snapshot yet",
)
class TestGatedDone(RunRecordCase):
    def test_done_with_entry_but_no_verdicts_refused(self) -> None:
        record = self.running()
        with self.assertRaises(run_record.RunRecordError):
            run_record.transition(record, "done", entry=_entry())
        self.assertEqual(record["state"], "running")

    def test_done_with_passing_verdict_and_fresh_digest(self) -> None:
        record = self.running()
        record["verdicts"] = [self.passing_verdict()]
        run_record.transition(record, "done", entry=_entry(), now=2000)
        self.assertEqual(record["state"], "done")
        self.assertEqual(record["updated_at"], 2000)
        run_record.save_run(record, self.runs, now=2001)
        self.assertEqual(
            run_record.load_run(self.runs, "run-1")["state"], "done"
        )

    def test_done_with_tampered_evidence_refused(self) -> None:
        record = self.running()
        record["verdicts"] = [self.passing_verdict()]
        self.evidence("tampered after verdict\n")
        with self.assertRaises(run_record.RunRecordError):
            run_record.transition(record, "done", entry=_entry())
        self.assertEqual(record["state"], "running")

    def test_done_with_failed_verdict_refused(self) -> None:
        record = self.running()
        verdict = self.passing_verdict()
        verdict["status"] = "fail"
        record["verdicts"] = [verdict]
        with self.assertRaises(run_record.RunRecordError):
            run_record.transition(record, "done", entry=_entry())
        self.assertEqual(record["state"], "running")


class TestSaveLoad(RunRecordCase):
    def test_roundtrip_preserves_verdicts_and_timestamps(self) -> None:
        record = self.running(now=1000)
        record["verdicts"] = [self.passing_verdict()]
        run_record.save_run(record, self.runs, now=1500)
        loaded = run_record.load_run(self.runs, "run-1")
        self.assertEqual(loaded["verdicts"], record["verdicts"])
        self.assertEqual(loaded["state"], "running")
        self.assertEqual(loaded["created_at"], 1000)
        self.assertEqual(loaded["updated_at"], 1500)
        # load by explicit file path works too (CLI show path).
        self.assertEqual(
            run_record.load_run(self.runs / "run-1.json")["run_id"], "run-1"
        )

    def test_save_refuses_invalid_record(self) -> None:
        record = self.create()
        record["state"] = "paused"
        with self.assertRaises(run_record.RunRecordError):
            run_record.save_run(record, self.runs)

    def test_load_missing_and_corrupt_refused(self) -> None:
        with self.assertRaises(run_record.RunRecordError):
            run_record.load_run(self.runs, "nope")
        self.runs.mkdir(parents=True)
        (self.runs / "bad.json").write_text("{not json", encoding="utf-8")
        with self.assertRaises(run_record.RunRecordError):
            run_record.load_run(self.runs, "bad")


class TestListAndResumable(RunRecordCase):
    def test_resumable_is_planned_and_running_only(self) -> None:
        self.create("a-planned")
        running = self.running("b-running")
        run_record.save_run(running, self.runs, now=1100)
        failed = self.running("c-failed")
        run_record.transition(failed, "failed")
        run_record.save_run(failed, self.runs, now=1100)
        # A done record as a fixture: set directly, saved via save_run.
        done = self.create("d-done")
        done["state"] = "done"
        run_record.save_run(done, self.runs, now=1100)

        self.assertEqual(
            [r["run_id"] for r in run_record.list_runs(self.runs)],
            ["a-planned", "b-running", "c-failed", "d-done"],
        )
        self.assertEqual(
            [r["run_id"] for r in run_record.find_resumable(self.runs)],
            ["a-planned", "b-running"],
        )

    def test_missing_dir_lists_empty(self) -> None:
        self.assertEqual(run_record.list_runs(self.tmp / "absent"), [])
        self.assertEqual(run_record.find_resumable(self.tmp / "absent"), [])


class TestCrashSafety(RunRecordCase):
    def test_failed_create_leaves_no_file_and_the_id_stays_free(self) -> None:
        with mock.patch("os.fsync", side_effect=OSError("disk full")):
            with self.assertRaises(run_record.RunRecordError):
                self.create()
        self.assertEqual(list(self.runs.iterdir()), [])
        self.create()

    def test_unparseable_records_do_not_hide_the_others(self) -> None:
        self.create("good")
        bad = {"empty.json": "", "digits.json": "1" * 5000, "deep.json": "[" * 100_000}
        for name, text in bad.items():
            (self.runs / name).write_text(text, encoding="utf-8")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            listed = [r["run_id"] for r in run_record.find_resumable(self.runs)]
        self.assertEqual(listed, ["good"])
        for name in bad:
            self.assertIn(name, stderr.getvalue())

    def test_failed_staging_cleanup_does_not_fail_a_published_create(self) -> None:
        with mock.patch.object(Path, "unlink", side_effect=PermissionError("denied")):
            self.create()
        self.assertEqual(run_record.load_run(self.runs, "run-1")["state"], "planned")

    def test_run_id_with_trailing_newline_or_overlong_is_refused(self) -> None:
        for bad in ("run-1\n", "r" * 200):
            with self.subTest(run_id=bad):
                with self.assertRaises(run_record.RunRecordError):
                    self.create(bad)


class TestSingleWriterScan(RunRecordCase):
    def repo_tree(self, files: dict[str, str]) -> Path:
        repo = self.tmp / "repo"
        for rel, text in files.items():
            path = repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return repo

    def test_scan_passes_on_the_real_repo(self) -> None:
        self.assertEqual(run_record.scan_single_writer(REPO_ROOT), [])

    def test_scan_flags_direct_writer(self) -> None:
        bad_source = (
            "from pathlib import Path\n"
            "Path('" + RUNS_MARKER + "/bad.json').write_text('{}')\n"
        )
        repo = self.repo_tree({"omp-plugin/scripts/bad_writer.py": bad_source})
        violations = run_record.scan_single_writer(repo)
        self.assertEqual(len(violations), 1)
        self.assertIn("omp-plugin/scripts/bad_writer.py:2", violations[0])

    def test_scan_flags_writer_through_variable(self) -> None:
        bad_source = (
            "from pathlib import Path\n"
            "target = Path('" + RUNS_MARKER + "/v.json')\n"
            "target.write_text('{}')\n"
        )
        repo = self.repo_tree({"tests/test_bad_writer.py": bad_source})
        violations = run_record.scan_single_writer(repo)
        self.assertEqual(len(violations), 1)
        self.assertIn("tests/test_bad_writer.py:3", violations[0])

    def test_scan_flags_open_in_append_mode(self) -> None:
        bad_source = 'open("' + RUNS_MARKER + '/o.json", "a").write("x")\n'
        repo = self.repo_tree({"omp-plugin/scripts/bad_open.py": bad_source})
        violations = run_record.scan_single_writer(repo)
        self.assertTrue(
            any("bad_open.py:1" in v for v in violations),
            f"expected a flag, got {violations!r}",
        )

    def test_scan_exempts_allowed_writers_and_readers(self) -> None:
        repo = self.repo_tree(
            {
                "omp-plugin/scripts/run_record.py": (
                    "Path('" + RUNS_MARKER + "/x.json').write_text('{}')\n"
                ),
                "omp-plugin/scripts/verdict_gate.py": (
                    "Path('" + RUNS_MARKER + "/x.json').write_text('{}')\n"
                ),
                "omp-plugin/scripts/reader.py": (
                    "from pathlib import Path\n"
                    "print(Path('" + RUNS_MARKER + "/x.json').read_text())\n"
                ),
            }
        )
        self.assertEqual(run_record.scan_single_writer(repo), [])


class TestCli(RunRecordCase):
    def run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run_record.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_create_show_list_resumable(self) -> None:
        code, out, _ = self.run_cli(
            [
                "create",
                "cli-1",
                "demo-tool",
                "--runs-dir",
                str(self.runs),
                "--mode",
                "autonomous",
                "--rationale",
                "top score 3",
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["state"], "planned")

        code, out, _ = self.run_cli(
            ["show", "cli-1", "--runs-dir", str(self.runs)]
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["run_id"], "cli-1")

        code, out, _ = self.run_cli(["list", "--runs-dir", str(self.runs)])
        self.assertEqual(code, 0)
        self.assertEqual([r["run_id"] for r in json.loads(out)], ["cli-1"])

        code, out, _ = self.run_cli(
            ["resumable", "--runs-dir", str(self.runs)]
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)[0]["run_id"], "cli-1")

    def test_create_duplicate_and_bad_selection_exit_1(self) -> None:
        argv = ["create", "cli-1", "demo-tool", "--runs-dir", str(self.runs)]
        self.assertEqual(self.run_cli(argv)[0], 0)
        code, _, err = self.run_cli(argv)
        self.assertEqual(code, 1)
        self.assertIn("error:", err)

        code, _, err = self.run_cli(
            [
                "create",
                "cli-2",
                "demo-tool",
                "--runs-dir",
                str(self.runs),
                "--mode",
                "autonomous",
            ]
        )
        self.assertEqual(code, 1)
        self.assertIn("rationale", err)

    def test_scan_cli_exit_codes(self) -> None:
        clean = self.tmp / "clean-repo"
        (clean / "omp-plugin" / "scripts").mkdir(parents=True)
        code, out, _ = self.run_cli(["scan", "--repo", str(clean)])
        self.assertEqual(code, 0)
        self.assertIn("OK", out)

        dirty = clean / "omp-plugin" / "scripts" / "bad_writer.py"
        dirty.write_text(
            "Path('" + RUNS_MARKER + "/x.json').write_text('{}')\n",
            encoding="utf-8",
        )
        code, out, _ = self.run_cli(["scan", "--repo", str(clean)])
        self.assertEqual(code, 1)
        self.assertIn("bad_writer.py:1", out)

    def test_self_test_passes(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run_record._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
