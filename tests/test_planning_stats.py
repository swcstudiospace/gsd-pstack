"""Stdlib unittest suite for omp-plugin/scripts/planning_stats.py.

Subprocess pattern (mirrors tests/test_planning_health.py): every
test runs the script via ``[sys.executable, script, ...]`` against
tempfile fixtures, pinning exact exit codes (0/1/2) and key JSON
fields.  No network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_planning_stats
  or: python3 -m unittest discover -s tests -p 'test_planning_stats.py'
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "planning_stats.py"

CLEAN_ROADMAP = (
    "# Roadmap\n\n"
    "- [x] Phase 1: Alpha\n"
    "- [ ] Phase 2: Beta\n\n"
    "### Phase 1: Alpha\n\n"
    "### Phase 2: Beta\n"
)
CLEAN_STATE = "# State\n"
CLEAN_REQUIREMENTS = "- [x] Req one\n- [ ] Req two\n- [x] Req three\n"
COMMITS = [
    {"sha": "aaa", "date": "2026-01-01", "subject": "first"},
    {"sha": "bbb", "date": "2026-01-03", "subject": "last"},
]


class PlanningStatsCase(unittest.TestCase):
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

    def write_clean_tree(self) -> Path:
        self.write(".planning/ROADMAP.md", CLEAN_ROADMAP)
        self.write(".planning/STATE.md", CLEAN_STATE)
        self.write(".planning/REQUIREMENTS.md", CLEAN_REQUIREMENTS)
        self.write(".planning/phases/01-alpha/01-01-PLAN.md", "plan\n")
        self.write(".planning/phases/01-alpha/01-01-SUMMARY.md", "summary\n")
        self.write(".planning/phases/02-beta/02-01-PLAN.md", "plan\n")
        commits = self.tmp / "commits.json"
        commits.write_text(json.dumps(COMMITS), encoding="utf-8")
        return commits

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(proc.stdout)
        return data


class TestCleanTree(PlanningStatsCase):
    def test_clean_tree_counts_and_timeline(self) -> None:
        self.write_clean_tree()
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(
            set(result),
            {"findings", "git", "phases", "plans", "requirements", "timeline"},
        )
        self.assertEqual(result["findings"], [])
        self.assertEqual(
            result["phases"], {"total": 2, "complete": 1, "pending": 1}
        )
        self.assertEqual(result["plans"], {"total": 2, "done": 1})
        self.assertEqual(
            result["requirements"], {"total": 3, "checked": 2}
        )
        self.assertIsNone(result["git"])  # no --commits-file: never shell git
        self.assertIsNotNone(result["timeline"])
        self.assertLessEqual(
            result["timeline"]["first"], result["timeline"]["last"]
        )

    def test_commits_file_supplies_git_span(self) -> None:
        commits = self.write_clean_tree()
        proc = self.run_cli(
            "--root", str(self.root), "--commits-file", str(commits)
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            self.payload(proc)["git"],
            {"commits": 2, "first": "2026-01-01", "last": "2026-01-03"},
        )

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

    def test_planning_dir_itself_as_root(self) -> None:
        self.write_clean_tree()
        proc = self.run_cli("--root", str(self.root / ".planning"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.payload(proc)["phases"]["total"], 2)

    def test_missing_requirements_file_counts_zero_without_finding(self) -> None:
        self.write_clean_tree()
        (self.root / ".planning" / "REQUIREMENTS.md").unlink()
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            self.payload(proc)["requirements"], {"total": 0, "checked": 0}
        )


class TestFindings(PlanningStatsCase):
    def codes(self, proc: subprocess.CompletedProcess[str]) -> set[str]:
        self.assertEqual(proc.returncode, 1, proc.stderr)
        return {f["code"] for f in self.payload(proc)["findings"]}

    def test_missing_state_is_a_finding(self) -> None:
        self.write_clean_tree()
        (self.root / ".planning" / "STATE.md").unlink()
        proc = self.run_cli("--root", str(self.root))
        self.assertIn("missing_state", self.codes(proc))

    def test_missing_roadmap_is_a_finding(self) -> None:
        self.write_clean_tree()
        (self.root / ".planning" / "ROADMAP.md").unlink()
        proc = self.run_cli("--root", str(self.root))
        self.assertIn("missing_roadmap", self.codes(proc))

    def test_roadmap_phase_without_dir_is_a_finding(self) -> None:
        self.write_clean_tree()
        self.write(
            ".planning/ROADMAP.md",
            CLEAN_ROADMAP + "- [ ] Phase 3: Gamma\n### Phase 3: Gamma\n",
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertIn("roadmap_phase_without_dir", self.codes(proc))

    def test_phase_dir_without_roadmap_entry_is_a_finding(self) -> None:
        self.write_clean_tree()
        self.write(".planning/phases/03-gamma/03-01-PLAN.md", "plan\n")
        proc = self.run_cli("--root", str(self.root))
        self.assertIn("phase_dir_without_roadmap_entry", self.codes(proc))


class TestUsage(PlanningStatsCase):
    def test_missing_root_dir_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.tmp / "nope"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_no_root_argument_exits_2(self) -> None:
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_malformed_commits_file_exits_2(self) -> None:
        self.write_clean_tree()
        bad = self.tmp / "bad.json"
        bad.write_text("not json\n", encoding="utf-8")
        proc = self.run_cli(
            "--root", str(self.root), "--commits-file", str(bad)
        )
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_missing_commits_file_exits_2(self) -> None:
        self.write_clean_tree()
        proc = self.run_cli(
            "--root", str(self.root),
            "--commits-file", str(self.tmp / "nope.json"),
        )
        self.assertEqual(proc.returncode, 2)

    def test_help_exits_0(self) -> None:
        proc = self.run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--root", proc.stdout)
        self.assertIn("--commits-file", proc.stdout)


class TestSelfTest(PlanningStatsCase):
    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)


if __name__ == "__main__":
    unittest.main()
