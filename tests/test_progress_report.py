"""Stdlib unittest suite for omp-plugin/scripts/progress_report.py.

Subprocess pattern (mirrors tests/test_planning_health.py): every
test runs the script via ``[sys.executable, script, ...]`` against
tempfile fixtures, pinning exact exit codes (0/1/2) and key JSON
fields.  No network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_progress_report
  or: python3 -m unittest discover -s tests -p 'test_progress_report.py'
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "progress_report.py"

CLEAN_ROADMAP = (
    "# Roadmap\n\n"
    "- [x] Phase 1: Alpha\n"
    "- [ ] Phase 2: Beta\n\n"
    "### Phase 1: Alpha\n\n"
    "### Phase 2: Beta\n"
)
CLEAN_STATE = "# State\n\n## Phase 2: Beta\n\nWorking on beta.\n"


class ProgressReportCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "repo"

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_clean_tree(self) -> None:
        self.write(".planning/ROADMAP.md", CLEAN_ROADMAP)
        self.write(".planning/STATE.md", CLEAN_STATE)
        self.write(".planning/phases/01-alpha/01-01-PLAN.md", "plan\n")
        self.write(".planning/phases/01-alpha/01-01-SUMMARY.md", "summary\n")
        self.write(".planning/phases/02-beta/02-01-PLAN.md", "plan\n")

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(proc.stdout)
        return data


class TestCleanTree(ProgressReportCase):
    def test_clean_tree_report_names_next_phase(self) -> None:
        self.write_clean_tree()
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(
            set(result), {"blockers", "completed", "in_progress", "next"}
        )
        self.assertEqual(result["completed"], [1])
        self.assertEqual(result["in_progress"], [2])
        self.assertEqual(
            result["next"], {"phase": 2, "action": "execute-plan"}
        )
        self.assertEqual(result["blockers"], [])

    def test_output_is_sorted_and_deterministic(self) -> None:
        self.write_clean_tree()
        first = self.run_cli("--root", str(self.root))
        second = self.run_cli("--root", str(self.root))
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout)
        result = self.payload(first)
        self.assertEqual(
            first.stdout,
            json.dumps(result, indent=2, sort_keys=True) + "\n",
        )

    def test_unplanned_next_phase_actions_plan_phase(self) -> None:
        self.write_clean_tree()
        (self.root / ".planning" / "phases" / "02-beta"
         / "02-01-PLAN.md").unlink()
        self.write(".planning/STATE.md", "# State\n")
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(result["in_progress"], [])
        self.assertEqual(
            result["next"], {"phase": 2, "action": "plan-phase"}
        )

    def test_all_phases_complete_next_is_null(self) -> None:
        self.write_clean_tree()
        self.write(
            ".planning/ROADMAP.md", CLEAN_ROADMAP.replace("- [ ]", "- [x]")
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(result["completed"], [1, 2])
        self.assertEqual(result["in_progress"], [])
        self.assertIsNone(result["next"])


class TestBlockers(ProgressReportCase):
    def test_missing_state_is_an_exit1_blocker_entry(self) -> None:
        self.write_clean_tree()
        (self.root / ".planning" / "STATE.md").unlink()
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        result = self.payload(proc)
        self.assertTrue(
            any(b.startswith("missing-state:") for b in result["blockers"]),
            result["blockers"],
        )
        # The report is still derived from ROADMAP + artifacts.
        self.assertEqual(result["completed"], [1])
        self.assertEqual(result["next"]["phase"], 2)

    def test_missing_roadmap_is_an_exit1_blocker_entry(self) -> None:
        self.write_clean_tree()
        (self.root / ".planning" / "ROADMAP.md").unlink()
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        result = self.payload(proc)
        self.assertTrue(
            any(b.startswith("missing-roadmap:") for b in result["blockers"]),
            result["blockers"],
        )
        self.assertIsNone(result["next"])

    def test_state_unresolved_bullets_become_blockers(self) -> None:
        self.write_clean_tree()
        self.write(
            ".planning/STATE.md",
            CLEAN_STATE + "\n## Unresolved items\n\n"
            "- Waiting on vendor API key\n",
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn(
            "Waiting on vendor API key", self.payload(proc)["blockers"]
        )

    def test_phase_dir_without_roadmap_entry_is_a_blocker(self) -> None:
        self.write_clean_tree()
        self.write(".planning/phases/03-gamma/03-01-PLAN.md", "plan\n")
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertTrue(
            any(
                b.startswith("phase-dir-without-roadmap-entry:")
                for b in self.payload(proc)["blockers"]
            )
        )


class TestUsage(ProgressReportCase):
    def test_missing_root_dir_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.tmp / "nope"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_no_root_argument_exits_2(self) -> None:
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_help_exits_0(self) -> None:
        proc = self.run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--root", proc.stdout)


class TestSelfTest(ProgressReportCase):
    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)


if __name__ == "__main__":
    unittest.main()
