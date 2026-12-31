"""Stdlib unittest suite for Core 40 F18 (chaos drills).

Covers omp-plugin/scripts/chaos_drills.py. Import is by path via importlib,
mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import contextlib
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
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "chaos_drills.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("chaos_drills_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


m: Any = _load()


class TestDrillSuite(unittest.TestCase):
    def test_suite_passes_and_files_claims(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = m.run_drills(Path(tmp) / "drills")
            self.assertTrue(report["all_ok"])
            self.assertTrue(m.drills_ok(report))
            self.assertEqual([d["drill"] for d in report["drills"]], ["killed-driver", "wedged-runner", "full-disk"])
            self.assertEqual([c["feature"] for c in report["claims"]], ["F11", "F16", "F17", "F18", "F20", "F36"])
            self.assertTrue(all(c["claim"] == "landed" for c in report["claims"]))

    def test_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(m.run_drills(Path(tmp) / "a"), m.run_drills(Path(tmp) / "b"))

    def test_drills_ok_rejects_failed_reports(self) -> None:
        self.assertFalse(m.drills_ok({"all_ok": False, "claims": [{"claim": "landed"}]}))
        self.assertFalse(m.drills_ok({"all_ok": True, "claims": [{"claim": "not-landed"}]}))
        self.assertFalse(m.drills_ok({}))

    def test_killed_driver_not_rediscovered(self) -> None:
        original = m.run_record.find_resumable
        m.run_record.find_resumable = lambda _dir: []
        try:
            with tempfile.TemporaryDirectory() as tmp:
                drill = m._drill_killed_driver(Path(tmp) / "killed")
                claims = m._claim_register(Path(tmp), [drill])
        finally:
            m.run_record.find_resumable = original
        self.assertFalse(drill["ok"])
        self.assertFalse(drill["replay_identical"])
        self.assertEqual(drill["sealed_seams"], 0)
        f36 = [c for c in claims if c["feature"] == "F36"][0]
        self.assertEqual(f36["claim"], "not-landed")
        self.assertFalse(f36["evidence"]["replay_identical"])

    def test_full_disk_backup_unexpectedly_succeeds(self) -> None:
        original = m.disaster_recovery.backup
        calls = {"n": 0}

        def flaky(*args: object, **kwargs: object) -> dict[str, object]:
            calls["n"] += 1
            if calls["n"] == 1:
                return {"file_count": 0}
            result: dict[str, object] = original(*args, **kwargs)
            return result

        m.disaster_recovery.backup = flaky
        try:
            with tempfile.TemporaryDirectory() as tmp:
                drill = m._drill_full_disk(Path(tmp) / "disk")
        finally:
            m.disaster_recovery.backup = original
        self.assertFalse(drill["backup_refused_when_full"])
        self.assertFalse(drill["ok"])
        self.assertTrue(drill["restore_clean"])

    def test_f11_claim_requires_a_passing_exercise(self) -> None:
        original = m.workbook_versions.exercise

        def broken(_path: object) -> dict[str, object]:
            return {
                "versions": {"v1": 1, "v2": 2},
                "canary_split_200_keys": {"canary": 0, "stable": 200},
                "promoted_stable": 2,
                "rolled_back_to": 1,
                "promotion_log": [],
            }

        m.workbook_versions.exercise = broken
        try:
            with tempfile.TemporaryDirectory() as tmp:
                claims = m._claim_register(Path(tmp), [])
        finally:
            m.workbook_versions.exercise = original
        f11 = [c for c in claims if c["feature"] == "F11"][0]
        self.assertEqual(f11["claim"], "not-landed")

    def test_drill_exception_is_isolated(self) -> None:
        original = m._drill_wedged_runner

        def boom(_work: Path) -> dict[str, object]:
            raise RuntimeError("wedged drill exploded")

        m._drill_wedged_runner = boom
        try:
            with tempfile.TemporaryDirectory() as tmp:
                report = m.run_drills(Path(tmp) / "drills")
        finally:
            m._drill_wedged_runner = original
        wedged = [d for d in report["drills"] if d["drill"] == "wedged-runner"][0]
        self.assertFalse(wedged["ok"])
        self.assertIn("RuntimeError", wedged["error"])
        self.assertFalse(report["all_ok"])
        self.assertFalse(m.drills_ok(report))
        f17 = [c for c in report["claims"] if c["feature"] == "F17"][0]
        self.assertEqual(f17["claim"], "not-landed")


class TestEntryPoints(unittest.TestCase):
    def test_self_test(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(m.self_test(), 0)

    def test_main_self_test_flag(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(m.main(["--self-test"]), 0)

    def test_main_requires_work_dir(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(m.main([]), 2)

    def test_main_runs_and_writes_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "nested" / "report.json"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = m.main(["--work-dir", str(Path(tmp) / "work"), "--out", str(out)])
            self.assertEqual(rc, 0)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertTrue(report["all_ok"])
            self.assertTrue(m.drills_ok(report))

    def test_main_stdout_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = m.main(["--work-dir", str(Path(tmp) / "work")])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(buf.getvalue())["all_ok"])


if __name__ == "__main__":
    unittest.main()
