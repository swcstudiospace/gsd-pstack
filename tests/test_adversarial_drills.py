"""Stdlib unittest suite for omp-plugin/scripts/adversarial_drills.py.

Covers each adversarial case through the real primitives (no mocks of
workbook_verifier, verdict_gate, run_record, or loop_wrapper): a
failing workbook blocks, a killed run resumes from disk and completes
through the gated transition, and a stalled loop escalates to HITL.
Also pins the drills.json record shape, determinism, the honest
unfinished-run report, and the CLI exit codes.
"""

import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "adversarial_drills.py"
REGISTRY = REPO_ROOT / "omp-plugin" / "registry" / "tools.json"
FIXED_NOW = 1_700_000_000


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("adversarial_drills_under_test", SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load adversarial_drills from {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["adversarial_drills_under_test"] = module
    spec.loader.exec_module(module)
    return module


adversarial_drills = _load()
# The real sibling modules the drills loaded by path; the same module
# objects the drills themselves use, so on-disk behaviour is asserted
# through the shipped APIs directly.
run_record = adversarial_drills._run_record
workbook_verifier = adversarial_drills._workbook_verifier
loop_wrapper = adversarial_drills._loop_wrapper
VerdictError = adversarial_drills.VerdictError


class AdversarialDrillsCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.records = self.base / "records"
        self.runs = self.records / "runs"

    def run_drills(self, records: Path | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = adversarial_drills.run_drills(
            records if records is not None else self.records, now=FIXED_NOW
        )
        return payload

    @staticmethod
    def by_case(payload: Mapping[str, Any]) -> dict[str, Any]:
        return {d["case"]: d for d in payload["drills"]}

    def run_main(self, args: list[str]) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = adversarial_drills.main(args)
        return code, out.getvalue()


class TestFailingWorkbookBlocks(AdversarialDrillsCase):
    def test_failing_check_blocks_with_verdict_error(self) -> None:
        result = self.by_case(self.run_drills())["failing-workbook-blocks"]
        self.assertIs(result["blocked"], True)
        self.assertTrue(result["error"])
        self.assertIn("fail", result["error"])
        self.assertEqual(result["state_after_attempt"], "running")

    def test_blocked_record_persisted_not_done(self) -> None:
        result = self.by_case(self.run_drills())["failing-workbook-blocks"]
        persisted = run_record.load_run(self.runs, result["run_id"])
        self.assertEqual(persisted["state"], "running")
        self.assertNotEqual(persisted["state"], "done")
        self.assertEqual(persisted["verdicts"], [])

    def test_workbook_is_from_real_ralph_exec_entry(self) -> None:
        result = self.by_case(self.run_drills())["failing-workbook-blocks"]
        discovered = workbook_verifier.discover_workbooks("ralph-exec", REGISTRY)
        self.assertIn(result["workbook_id"], discovered)
        registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
        entry = next(t for t in registry["tools"] if t["name"] == "ralph-exec")
        self.assertEqual(workbook_verifier.discover_workbooks(entry), discovered)

    def test_verify_and_complete_directly_refuses_failing_check(self) -> None:
        # The primitive itself, fed the drill record shape and known
        # evidence bytes: VerdictError, and the record is untouched.
        evidence = self.base / "evidence.txt"
        evidence_bytes = b"adversarial drill evidence: failing workbook\n"
        evidence.write_bytes(evidence_bytes)
        registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
        entry = next(t for t in registry["tools"] if t["name"] == "ralph-exec")
        record = {
            "run_id": "direct-1",
            "tool": "ralph-exec",
            "state": "running",
            "verdicts": [],
        }
        with self.assertRaises(VerdictError):
            workbook_verifier.verify_and_complete(
                record,
                entry,
                workbook_verifier.discover_workbooks(entry)[0],
                evidence,
                [("drill-fail", lambda: False)],
            )
        self.assertEqual(record["state"], "running")
        self.assertEqual(record["verdicts"], [])


class TestKilledRunResumes(AdversarialDrillsCase):
    def test_killed_run_resumed_and_completed_done(self) -> None:
        result = self.by_case(self.run_drills())["killed-run-resumes"]
        self.assertIs(result["resumed"], True)
        self.assertEqual(result["final_state"], "done")

    def test_resumed_record_persisted_done_with_pass_verdict(self) -> None:
        result = self.by_case(self.run_drills())["killed-run-resumes"]
        persisted = run_record.load_run(self.runs, result["run_id"])
        self.assertEqual(persisted["state"], "done")
        self.assertEqual(len(persisted["verdicts"]), 1)
        verdict = persisted["verdicts"][0]
        self.assertEqual(verdict["status"], "pass")
        self.assertEqual(verdict["workbook_id"], result["workbook_id"])
        self.assertEqual(
            verdict["evidence_digest"],
            hashlib.sha256(
                b"adversarial drill evidence: killed run resumes\n"
            ).hexdigest(),
        )

    def test_completed_run_no_longer_resumable(self) -> None:
        result = self.by_case(self.run_drills())["killed-run-resumes"]
        resumable_ids = [r["run_id"] for r in run_record.find_resumable(self.runs)]
        self.assertNotIn(result["run_id"], resumable_ids)

    def test_unfinished_run_honestly_reported_resumable(self) -> None:
        # Honest variant, driven through the real run_record API: a run
        # left running is found resumable as-is, never auto-completed.
        self.run_drills()
        record = run_record.create_run(
            self.runs,
            "drill-unfinished-direct",
            "ralph-exec",
            {"mode": "explicit", "rationale": "honest-report variant"},
            now=FIXED_NOW,
        )
        run_record.transition(record, "running", now=FIXED_NOW)
        run_record.save_run(record, self.runs, now=FIXED_NOW)
        del record
        resumable_ids = [r["run_id"] for r in run_record.find_resumable(self.runs)]
        self.assertIn("drill-unfinished-direct", resumable_ids)
        loaded = run_record.load_run(self.runs, "drill-unfinished-direct")
        self.assertEqual(loaded["state"], "running")


class TestStalledLoopHitil(AdversarialDrillsCase):
    def test_stalled_loop_escalates_with_evidence(self) -> None:
        result = self.by_case(self.run_drills())["stalled-loop-hitil"]
        self.assertEqual(result["status"], "escalated_hitl")
        self.assertIsInstance(result["evidence_lines"], int)
        self.assertGreater(result["evidence_lines"], 3)
        self.assertIs(result["evidence_has_iteration_indexes"], True)

    def test_run_loop_directly_escalates_at_stall_limit(self) -> None:
        criteria = [
            {
                "id": "drill-evidence",
                "kind": "evidence",
                "evaluate": lambda c: (False, "drill evidence never met"),
            }
        ]
        result = loop_wrapper.run_loop(
            lambda c, _i: c, criteria, {}, stall_limit=3
        )
        self.assertEqual(result["status"], "escalated_hitl")
        self.assertEqual(len(result["iterations"]), 3)
        evidence = loop_wrapper.format_hitl_evidence(result)
        self.assertTrue(evidence.strip())
        self.assertIn("Iteration 0", evidence)
        self.assertIn("Iteration 2", evidence)
        self.assertIn("drill evidence never met", evidence)


class TestRecordsFile(AdversarialDrillsCase):
    def test_drills_json_shape_and_cases(self) -> None:
        payload = self.run_drills()
        filed = json.loads(
            (self.records / "drills.json").read_text(encoding="utf-8")
        )
        self.assertEqual(filed, payload)
        self.assertEqual(set(filed), {"drills", "generated_by"})
        self.assertEqual(filed["generated_by"], "adversarial_drills.py")
        self.assertEqual(
            [d["case"] for d in filed["drills"]],
            [
                "failing-workbook-blocks",
                "killed-run-resumes",
                "stalled-loop-hitil",
            ],
        )
        self.assertTrue(adversarial_drills.drills_ok(filed))

    def test_run_records_written_under_runs_dir(self) -> None:
        payload = self.run_drills()
        listed = {r["run_id"]: r for r in run_record.list_runs(self.runs)}
        for case in ("failing-workbook-blocks", "killed-run-resumes"):
            run_id = self.by_case(payload)[case]["run_id"]
            self.assertIn(run_id, listed)
            self.assertTrue((self.runs / f"{run_id}.json").is_file())

    def test_drills_json_deterministic_for_same_now(self) -> None:
        self.run_drills()
        again = self.base / "records-again"
        self.run_drills(records=again)
        self.assertEqual(
            (self.records / "drills.json").read_bytes(),
            (again / "drills.json").read_bytes(),
        )

    def test_drills_ok_rejects_bad_payloads(self) -> None:
        self.assertFalse(adversarial_drills.drills_ok({"drills": []}))
        self.assertFalse(adversarial_drills.drills_ok(None))
        self.assertFalse(adversarial_drills.drills_ok({"drills": [{}] * 3}))


class TestCli(AdversarialDrillsCase):
    def test_run_exit_zero_and_prints_summary_json(self) -> None:
        code, out = self.run_main(["run", "--records-dir", str(self.records)])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertTrue(adversarial_drills.drills_ok(payload))
        self.assertTrue((self.records / "drills.json").is_file())

    def test_no_subcommand_is_usage_error(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                self.run_main([])
        self.assertEqual(ctx.exception.code, 2)

    def test_self_test_returns_zero(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = adversarial_drills.self_test()
        self.assertEqual(code, 0)
        self.assertNotIn("FAIL", out.getvalue())


if __name__ == "__main__":
    unittest.main()
