"""Stdlib unittest suite for omp-plugin/scripts/verdict_gate.py.

Import by path via importlib. Fixtures live in tempdirs; no repo writes.
Run: python3 -m unittest tests.test_verdict_gate
"""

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

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "verdict_gate.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("verdict_gate_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


verdict_gate = _load()
VerdictError = verdict_gate.VerdictError


class VerdictGateCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.evidence_bytes = b"evidence v1\n"
        self.evidence = self.base / "evidence.txt"
        self.evidence.write_bytes(self.evidence_bytes)
        self.entry = {"name": "demo-entry", "workbooks": ["wb-demo", "wb-extra"]}
        self.record = {
            "run_id": "run-1",
            "tool": "demo-entry",
            "state": "running",
            "verdicts": [],
        }

    def make_pass(self, workbook_id: str="wb-demo") -> dict[str, Any]:
        verdict: dict[str, Any] = verdict_gate.make_verdict(
            workbook_id, "pass", self.evidence, ["wb-check-1", "wb-check-2"]
        )
        return verdict

    def recorded_with(self, verdict: dict[str, Any]) -> dict[str, Any]:
        record: dict[str, Any] = verdict_gate.record_verdict(self.record, verdict)
        return record

    def run_main(self, args: list[str]) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = verdict_gate.main(args)
        return code, out.getvalue()


class TestMakeVerdict(VerdictGateCase):
    def test_valid_pass_verdict_fields_and_digest(self) -> None:
        verdict = self.make_pass()
        self.assertEqual(verdict["workbook_id"], "wb-demo")
        self.assertEqual(verdict["status"], "pass")
        self.assertEqual(verdict["evidence_path"], str(self.evidence))
        self.assertEqual(
            verdict["evidence_digest"],
            hashlib.sha256(self.evidence_bytes).hexdigest(),
        )
        self.assertEqual(verdict["checks"], ["wb-check-1", "wb-check-2"])

    def test_fail_status_is_a_valid_verdict_to_make(self) -> None:
        verdict = verdict_gate.make_verdict(
            "wb-demo", "fail", self.evidence, ["wb-check-1"]
        )
        self.assertEqual(verdict["status"], "fail")

    def test_empty_workbook_id_refused(self) -> None:
        for bad in ("", "   "):
            with self.assertRaises(VerdictError):
                verdict_gate.make_verdict(bad, "pass", self.evidence, ["c1"])

    def test_bad_status_refused(self) -> None:
        for bad in ("passed", "", "PASS", None):
            with self.assertRaises(VerdictError):
                verdict_gate.make_verdict("wb-demo", bad, self.evidence, ["c1"])

    def test_empty_checks_refused(self) -> None:
        with self.assertRaises(VerdictError) as ctx:
            verdict_gate.make_verdict("wb-demo", "pass", self.evidence, [])
        self.assertIn("checks", str(ctx.exception))

    def test_non_list_checks_refused(self) -> None:
        with self.assertRaises(VerdictError):
            verdict_gate.make_verdict("wb-demo", "pass", self.evidence, "c1")

    def test_blank_check_name_refused(self) -> None:
        with self.assertRaises(VerdictError):
            verdict_gate.make_verdict("wb-demo", "pass", self.evidence, [""])

    def test_missing_evidence_refused(self) -> None:
        with self.assertRaises(VerdictError):
            verdict_gate.make_verdict(
                "wb-demo", "pass", self.base / "absent.txt", ["c1"]
            )

    def test_directory_as_evidence_refused(self) -> None:
        with self.assertRaises(VerdictError):
            verdict_gate.make_verdict("wb-demo", "pass", self.base, ["c1"])

    def test_checks_list_is_copied(self) -> None:
        checks = ["c1"]
        verdict = verdict_gate.make_verdict(
            "wb-demo", "pass", self.evidence, checks
        )
        checks.append("c2")
        self.assertEqual(verdict["checks"], ["c1"])



class TestRecordVerdict(VerdictGateCase):
    def test_appends_to_copy_without_mutating_record(self) -> None:
        recorded = self.recorded_with(self.make_pass())
        self.assertEqual(self.record["verdicts"], [])
        self.assertEqual(len(recorded["verdicts"]), 1)
        self.assertEqual(recorded["verdicts"][0]["workbook_id"], "wb-demo")

    def test_creates_verdicts_list_when_missing(self) -> None:
        bare = {"run_id": "run-1", "state": "running"}
        recorded = verdict_gate.record_verdict(bare, self.make_pass())
        self.assertEqual(len(recorded["verdicts"]), 1)
        self.assertNotIn("verdicts", bare)

    def test_verdict_is_deep_copied(self) -> None:
        verdict = self.make_pass()
        recorded = self.recorded_with(verdict)
        verdict["checks"].append("mutated")
        verdict["status"] = "fail"
        stored = recorded["verdicts"][0]
        self.assertEqual(stored["checks"], ["wb-check-1", "wb-check-2"])
        self.assertEqual(stored["status"], "pass")

    def test_non_dict_record_refused(self) -> None:
        with self.assertRaises(VerdictError):
            verdict_gate.record_verdict([], self.make_pass())


class TestBypassRefused(VerdictGateCase):
    def test_a_no_verdict_refused(self) -> None:
        for record in (self.record, {"run_id": "run-1", "verdicts": []}):
            with self.assertRaises(VerdictError) as ctx:
                verdict_gate.complete(record, self.entry)
            self.assertIn("no verdict", str(ctx.exception))

    def test_b_different_workbook_verdict_refused(self) -> None:
        recorded = self.recorded_with(self.make_pass("wb-other"))
        with self.assertRaises(VerdictError) as ctx:
            verdict_gate.complete(recorded, self.entry)
        self.assertIn("wrong workbook", str(ctx.exception))
        self.assertIn("wb-other", str(ctx.exception))

    def test_c_tampered_evidence_refused(self) -> None:
        recorded = self.recorded_with(self.make_pass())
        self.evidence.write_bytes(b"tampered after verdict\n")
        with self.assertRaises(VerdictError) as ctx:
            verdict_gate.complete(recorded, self.entry)
        self.assertIn("stale digest", str(ctx.exception))

    def test_c_missing_evidence_at_gate_refused_as_stale(self) -> None:
        recorded = self.recorded_with(self.make_pass())
        self.evidence.unlink()
        with self.assertRaises(VerdictError) as ctx:
            verdict_gate.complete(recorded, self.entry)
        self.assertIn("stale digest", str(ctx.exception))

    def test_d_fail_verdict_refused(self) -> None:
        verdict = verdict_gate.make_verdict(
            "wb-demo", "fail", self.evidence, ["wb-check-1"]
        )
        recorded = self.recorded_with(verdict)
        with self.assertRaises(VerdictError) as ctx:
            verdict_gate.complete(recorded, self.entry)
        self.assertIn("fail verdict", str(ctx.exception))

    def test_e_empty_checks_refused(self) -> None:
        verdict = dict(self.make_pass(), checks=[])
        recorded = self.recorded_with(verdict)
        with self.assertRaises(VerdictError) as ctx:
            verdict_gate.complete(recorded, self.entry)
        self.assertIn("empty checks", str(ctx.exception))

    def test_forged_digest_refused(self) -> None:
        verdict = dict(self.make_pass(), evidence_digest="0" * 64)
        recorded = self.recorded_with(verdict)
        with self.assertRaises(VerdictError) as ctx:
            verdict_gate.complete(recorded, self.entry)
        self.assertIn("stale digest", str(ctx.exception))

    def test_entry_without_workbooks_refused(self) -> None:
        recorded = self.recorded_with(self.make_pass())
        with self.assertRaises(VerdictError) as ctx:
            verdict_gate.complete(recorded, {"name": "demo-entry", "workbooks": []})
        self.assertIn("no workbooks", str(ctx.exception))

    def test_f_matching_pass_verdict_completes(self) -> None:
        recorded = self.recorded_with(self.make_pass())
        self.assertIsNone(verdict_gate.assert_completable(recorded, self.entry))
        done = verdict_gate.complete(recorded, self.entry)
        self.assertEqual(done["state"], "done")
        self.assertEqual(recorded["state"], "running")

    def test_second_listed_workbook_also_completes(self) -> None:
        recorded = self.recorded_with(self.make_pass("wb-extra"))
        self.assertEqual(verdict_gate.complete(recorded, self.entry)["state"], "done")

    def test_one_good_verdict_among_bad_ones_completes(self) -> None:
        recorded = self.recorded_with(self.make_pass("wb-other"))
        recorded = verdict_gate.record_verdict(recorded, self.make_pass())
        self.assertEqual(verdict_gate.complete(recorded, self.entry)["state"], "done")



class TestCli(VerdictGateCase):
    def setUp(self) -> None:
        super().setUp()
        self.registry = self.base / "tools.json"
        self.registry.write_text(
            json.dumps({"version": 1, "tools": [self.entry]}), encoding="utf-8"
        )

    def write_record(self, record: object, name: str="run.json") -> Path:
        path = self.base / name
        path.write_text(json.dumps(record), encoding="utf-8")
        return path

    def test_check_pass_exits_0(self) -> None:
        record_path = self.write_record(self.recorded_with(self.make_pass()))
        code, out = self.run_main(
            ["check", str(record_path), "demo-entry", "--registry", str(self.registry)]
        )
        self.assertEqual(code, 0)
        self.assertIn("PASS:", out)

    def test_check_no_verdict_exits_1(self) -> None:
        record_path = self.write_record(self.record)
        code, out = self.run_main(
            ["check", str(record_path), "demo-entry", "--registry", str(self.registry)]
        )
        self.assertEqual(code, 1)
        self.assertIn("FAIL:", out)
        self.assertIn("no verdict", out)

    def test_check_tampered_evidence_exits_1(self) -> None:
        record_path = self.write_record(self.recorded_with(self.make_pass()))
        self.evidence.write_bytes(b"tampered\n")
        code, out = self.run_main(
            ["check", str(record_path), "demo-entry", "--registry", str(self.registry)]
        )
        self.assertEqual(code, 1)
        self.assertIn("stale digest", out)

    def test_check_unknown_entry_exits_1(self) -> None:
        record_path = self.write_record(self.recorded_with(self.make_pass()))
        code, out = self.run_main(
            ["check", str(record_path), "nope-entry", "--registry", str(self.registry)]
        )
        self.assertEqual(code, 1)
        self.assertIn("FAIL:", out)
        self.assertIn("not found", out)

    def test_check_missing_record_file_exits_1(self) -> None:
        code, out = self.run_main(
            [
                "check",
                str(self.base / "absent.json"),
                "demo-entry",
                "--registry",
                str(self.registry),
            ]
        )
        self.assertEqual(code, 1)
        self.assertIn("FAIL:", out)

    def test_load_registry_entry_returns_named_entry(self) -> None:
        entry = verdict_gate.load_registry_entry(self.registry, "demo-entry")
        self.assertEqual(entry["workbooks"], ["wb-demo", "wb-extra"])

    def test_self_test_exits_0(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = verdict_gate.self_test()
        self.assertEqual(code, 0)
        self.assertIn("(f) matching pass verdict completes", out.getvalue())


if __name__ == "__main__":
    unittest.main()