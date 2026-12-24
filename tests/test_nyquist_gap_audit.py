"""Stdlib unittest suite for omp-plugin/scripts/nyquist_gap_audit.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
no network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_nyquist_gap_audit
  or: python3 -m unittest discover -s tests -p 'test_nyquist_gap_audit.py'
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "nyquist_gap_audit.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("nyquist_gap_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


nyquist = _load()


class NyquistCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.phase = Path(self._tmp.name) / "01-alpha"

    def write(self, rel: str, text: str) -> Path:
        path = self.phase / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def audit(self) -> dict[str, Any]:
        result: dict[str, Any] = nyquist.audit_phase(self.phase)
        return result

    def by_id(self, result: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return {c["id"]: c for c in result["checks"]}

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )


class TestCovered(NyquistCase):
    def test_fully_evidenced_phase_is_covered(self) -> None:
        self.write("01-01-PLAN.md", "# Plan\n\nCovers REQ-1 and REQ-2.\n")
        self.write("01-01-SUMMARY.md", "Done REQ-1, REQ-2.\n")
        self.write("01-VALIDATION.md", "Verified REQ-1 and REQ-2.\n")
        result = self.audit()
        self.assertEqual(result["phase"], "01-alpha")
        self.assertEqual(result["gaps"], [])
        self.assertEqual(
            self.by_id(result),
            {
                "REQ-1": {"evidence": ["01-01-SUMMARY.md", "01-VALIDATION.md"],
                          "id": "REQ-1", "state": "covered"},
                "REQ-2": {"evidence": ["01-01-SUMMARY.md", "01-VALIDATION.md"],
                          "id": "REQ-2", "state": "covered"},
            },
        )
        for check in result["checks"]:
            self.assertIn(check["state"], nyquist.STATES)

    def test_validation_or_verification_alone_covers(self) -> None:
        self.write("PLAN.md", "REQ-7\n")
        self.write("01-VERIFICATION.md", "REQ-7 verified\n")
        result = self.audit()
        self.assertEqual(self.by_id(result)["REQ-7"]["state"], "covered")
        self.assertEqual(result["gaps"], [])

    def test_requirements_file_is_also_a_source(self) -> None:
        self.write("REQUIREMENTS.md", "- **AC-TEST-1** done\n")
        self.write("01-VALIDATION.md", "AC-TEST-1 ok\n")
        result = self.audit()
        self.assertEqual(self.by_id(result)["AC-TEST-1"]["state"], "covered")


class TestGap(NyquistCase):
    def test_id_only_in_plan_is_a_gap(self) -> None:
        self.write("01-01-PLAN.md", "Covers REQ-1 and REQ-3.\n")
        self.write("01-01-SUMMARY.md", "Done REQ-1.\n")
        self.write("01-VALIDATION.md", "Verified REQ-1.\n")
        result = self.audit()
        self.assertEqual(
            self.by_id(result)["REQ-3"],
            {"evidence": [], "id": "REQ-3", "state": "gap"},
        )
        self.assertEqual(result["gaps"], ["REQ-3"])


class TestWordBoundary(NyquistCase):
    def test_longer_id_does_not_cover_shorter_id(self) -> None:
        self.write("PLAN.md", "Covers REQ-1 and REQ-10.\n")
        self.write("01-VALIDATION.md", "Verified REQ-10 only.\n")
        result = self.audit()
        by_id = self.by_id(result)
        self.assertEqual(by_id["REQ-10"]["state"], "covered")
        self.assertEqual(
            by_id["REQ-1"],
            {"evidence": [], "id": "REQ-1", "state": "gap"},
        )
        self.assertEqual(result["gaps"], ["REQ-1"])

    def test_longer_id_in_execution_does_not_make_shorter_unproven(self) -> None:
        self.write("PLAN.md", "Covers REQ-1 and REQ-10.\n")
        self.write("SUMMARY.md", "Claimed REQ-10.\n")
        result = self.audit()
        by_id = self.by_id(result)
        self.assertEqual(by_id["REQ-10"]["state"], "unproven")
        self.assertEqual(by_id["REQ-1"]["state"], "gap")


class TestUnproven(NyquistCase):
    def test_summary_only_is_unproven(self) -> None:
        self.write("PLAN.md", "Covers REQ-4.\n")
        self.write("SUMMARY.md", "Claimed REQ-4.\n")
        result = self.audit()
        self.assertEqual(self.by_id(result)["REQ-4"]["state"], "unproven")
        self.assertEqual(
            self.by_id(result)["REQ-4"]["evidence"], ["SUMMARY.md"])
        self.assertEqual(result["gaps"], ["REQ-4"])

    def test_uat_only_is_unproven(self) -> None:
        self.write("PLAN.md", "Covers REQ-5.\n")
        self.write("01-UAT.md", "Observed REQ-5.\n")
        result = self.audit()
        self.assertEqual(self.by_id(result)["REQ-5"]["state"], "unproven")


class TestEmptyPhase(NyquistCase):
    def test_no_planning_artifacts_yields_no_checks(self) -> None:
        self.write("NOTES.md", "REQ-9 mentioned but not planned.\n")
        result = self.audit()
        self.assertEqual(result["checks"], [])
        self.assertEqual(result["gaps"], [])

    def test_extract_ids_ignores_plain_words_and_dates(self) -> None:
        self.assertEqual(
            nyquist.extract_requirement_ids(
                "Phase 15 on 2026-12-14 covers E-L1 and P12.1"),
            ["E-L1", "P12.1"],
        )


class TestCli(NyquistCase):
    def test_clean_exits_0(self) -> None:
        self.write("01-01-PLAN.md", "REQ-1\n")
        self.write("01-VALIDATION.md", "REQ-1\n")
        proc = self.run_cli("--phase-dir", str(self.phase))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(set(payload), {"checks", "gaps", "phase"})
        self.assertEqual(payload["gaps"], [])

    def test_gap_exits_1(self) -> None:
        self.write("01-01-PLAN.md", "REQ-1 and REQ-2\n")
        self.write("01-VALIDATION.md", "REQ-1\n")
        proc = self.run_cli("--phase-dir", str(self.phase))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["gaps"], ["REQ-2"])

    def test_empty_phase_exits_1(self) -> None:
        self.phase.mkdir(parents=True)
        proc = self.run_cli("--phase-dir", str(self.phase))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["checks"], [])

    def test_missing_dir_exits_2(self) -> None:
        proc = self.run_cli("--phase-dir", str(Path(self._tmp.name) / "nope"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("error", json.loads(proc.stderr))

    def test_missing_flag_exits_2(self) -> None:
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 2)

    def test_help_exits_0(self) -> None:
        proc = self.run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--phase-dir", proc.stdout)

    def test_output_is_deterministic(self) -> None:
        self.write("01-01-PLAN.md", "REQ-1 and REQ-2\n")
        self.write("01-VALIDATION.md", "REQ-1\n")
        first = self.run_cli("--phase-dir", str(self.phase))
        second = self.run_cli("--phase-dir", str(self.phase))
        self.assertEqual(first.stdout, second.stdout)

    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(nyquist._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
