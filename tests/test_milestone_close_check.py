"""Stdlib unittest suite for omp-plugin/scripts/milestone_close_check.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
no network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_milestone_close_check
  or: python3 -m unittest discover -s tests -p 'test_milestone_close_check.py'
"""

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any, Iterator
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "milestone_close_check.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "milestone_close_check_under_test", SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


milestone_close_check = _load()

COMPLETE_ROADMAP = "# Roadmap\n\n### Phase 1: Alpha\n\n- [x] Phase 2: Beta\n"


class MilestoneCase(unittest.TestCase):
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

    def write_complete_tree(self) -> None:
        self.write(".planning/ROADMAP.md", COMPLETE_ROADMAP)
        self.write(".planning/STATE.md", "# State\n")
        self.write(".planning/phases/01-alpha/01-01-PLAN.md", "plan\n")
        self.write(".planning/phases/01-alpha/01-01-SUMMARY.md", "done\n")
        self.write(".planning/phases/02-beta/02-01-SUMMARY.md", "done\n")

    def check(self) -> dict[str, Any]:
        result: dict[str, Any] = milestone_close_check.check_milestone(self.root)
        return result

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )


class TestCompleteMilestone(MilestoneCase):
    def test_ready_with_exact_phases(self) -> None:
        self.write_complete_tree()
        self.assertEqual(
            self.check(),
            {
                "blockers": [],
                "phases": [
                    {"missing_artifacts": [], "num": 1, "status": "complete"},
                    {"missing_artifacts": [], "num": 2, "status": "complete"},
                ],
                "ready": True,
            },
        )

    def test_deterministic_on_rerun(self) -> None:
        self.write_complete_tree()
        self.assertEqual(self.check(), self.check())

    def test_planning_dir_as_root_agrees(self) -> None:
        self.write_complete_tree()
        via_repo = self.check()
        via_planning = milestone_close_check.check_milestone(
            self.root / ".planning"
        )
        self.assertEqual(via_repo, via_planning)
        self.assertTrue(via_planning["ready"])


class TestIncompleteMilestone(MilestoneCase):
    def test_missing_summary_blocks_close(self) -> None:
        self.write_complete_tree()
        (self.root / ".planning/phases/02-beta/02-01-SUMMARY.md").unlink()
        result = self.check()
        self.assertFalse(result["ready"])
        self.assertEqual(
            result["blockers"], ["phase 2: missing SUMMARY.md"]
        )
        self.assertEqual(
            result["phases"],
            [
                {"missing_artifacts": [], "num": 1, "status": "complete"},
                {
                    "missing_artifacts": ["SUMMARY.md"],
                    "num": 2,
                    "status": "missing_summary",
                },
            ],
        )

    def test_missing_phase_dir_blocks_close(self) -> None:
        self.write_complete_tree()
        self.write(
            ".planning/ROADMAP.md",
            COMPLETE_ROADMAP + "\n- [ ] Phase 3: Gamma\n",
        )
        result = self.check()
        self.assertFalse(result["ready"])
        self.assertEqual(
            result["blockers"], ["phase 3: missing phase directory"]
        )
        self.assertEqual(
            result["phases"][2],
            {
                "missing_artifacts": ["phase_dir", "SUMMARY.md"],
                "num": 3,
                "status": "missing_dir",
            },
        )

    def test_missing_phases_dir_marks_every_phase_missing(self) -> None:
        self.write(".planning/ROADMAP.md", COMPLETE_ROADMAP)
        self.write(".planning/STATE.md", "# State\n")
        result = self.check()
        self.assertFalse(result["ready"])
        self.assertEqual(
            [p["status"] for p in result["phases"]],
            ["missing_dir", "missing_dir"],
        )
        self.assertEqual(
            result["blockers"],
            [
                "phase 1: missing phase directory",
                "phase 2: missing phase directory",
            ],
        )

    def test_missing_state_md_blocks_even_when_phases_complete(self) -> None:
        self.write_complete_tree()
        (self.root / ".planning/STATE.md").unlink()
        result = self.check()
        self.assertFalse(result["ready"])
        self.assertEqual(result["blockers"], ["missing .planning/STATE.md"])
        self.assertEqual(
            [p["status"] for p in result["phases"]],
            ["complete", "complete"],
        )

    def test_blocker_order_state_then_phases(self) -> None:
        self.write_complete_tree()
        (self.root / ".planning/STATE.md").unlink()
        (self.root / ".planning/phases/01-alpha/01-01-SUMMARY.md").unlink()
        result = self.check()
        self.assertEqual(
            result["blockers"],
            [
                "missing .planning/STATE.md",
                "phase 1: missing SUMMARY.md",
            ],
        )


class TestSummaryAndDirShapes(MilestoneCase):
    def test_bare_summary_md_counts(self) -> None:
        self.write(".planning/ROADMAP.md", "# R\n\n### Phase 1: Alpha\n")
        self.write(".planning/STATE.md", "# State\n")
        self.write(".planning/phases/01-alpha/SUMMARY.md", "done\n")
        result = self.check()
        self.assertTrue(result["ready"], result)

    def test_lowercase_summary_name_counts(self) -> None:
        self.write(".planning/ROADMAP.md", "# R\n\n### Phase 1: Alpha\n")
        self.write(".planning/STATE.md", "# State\n")
        self.write(".planning/phases/01-alpha/01-01-summary.md", "done\n")
        result = self.check()
        self.assertEqual(result["phases"][0]["status"], "complete")

    def test_nested_summary_does_not_count(self) -> None:
        self.write(".planning/ROADMAP.md", "# R\n\n### Phase 1: Alpha\n")
        self.write(".planning/STATE.md", "# State\n")
        self.write(
            ".planning/phases/01-alpha/notes/SUMMARY.md", "done\n"
        )
        result = self.check()
        self.assertEqual(result["phases"][0]["status"], "missing_summary")
        self.assertEqual(
            result["phases"][0]["missing_artifacts"], ["SUMMARY.md"]
        )

    def test_duplicate_phase_dirs_any_summary_wins(self) -> None:
        self.write_complete_tree()
        (self.root / ".planning/phases/01-alpha/01-01-SUMMARY.md").unlink()
        self.write(
            ".planning/phases/01-alpha-copy/01-09-SUMMARY.md", "done\n"
        )
        result = self.check()
        self.assertEqual(result["phases"][0]["status"], "complete")
        self.assertTrue(result["ready"], result)

    def test_non_numeric_phase_entries_ignored(self) -> None:
        self.write_complete_tree()
        self.write(".planning/phases/notes/SUMMARY.md", "done\n")
        self.write(".planning/phases/stray.md", "stray\n")
        result = self.check()
        self.assertTrue(result["ready"], result)
        self.assertEqual([p["num"] for p in result["phases"]], [1, 2])

    def test_numeric_file_under_phases_is_not_a_dir(self) -> None:
        self.write_complete_tree()
        self.write(
            ".planning/ROADMAP.md",
            COMPLETE_ROADMAP + "\n- [ ] Phase 3: Gamma\n",
        )
        self.write(".planning/phases/03-gamma", "not a directory\n")
        result = self.check()
        self.assertEqual(result["phases"][2]["status"], "missing_dir")


class TestRoadmapParsing(MilestoneCase):
    def test_heading_and_checklist_styles_dedupe(self) -> None:
        text = (
            "# Roadmap\n\n"
            "### Phase 1: Alpha\n\n"
            "- [x] Phase 1: Alpha\n"
            "- [ ] Phase 2: Beta\n"
            "* Phase 3: Gamma\n"
            "## Milestones\n\n"
            "Prose mentioning Phase 9 without heading or bullet shape.\n"
        )
        self.assertEqual(
            milestone_close_check.parse_roadmap_phases(text), [1, 2, 3]
        )

    def test_leading_zero_numbers_normalise(self) -> None:
        text = "### Phase 01: Alpha\n\n- [x] Phase 007: Bond\n"
        self.assertEqual(
            milestone_close_check.parse_roadmap_phases(text), [1, 7]
        )


class TestMalformed(MilestoneCase):
    def test_missing_roadmap_raises_value_error(self) -> None:
        self.write(".planning/STATE.md", "# State\n")
        with self.assertRaises(ValueError):
            self.check()

    def test_roadmap_with_no_phases_raises_value_error(self) -> None:
        self.write(".planning/ROADMAP.md", "# Roadmap\n\nno phases here\n")
        self.write(".planning/STATE.md", "# State\n")
        with self.assertRaises(ValueError):
            self.check()

    def test_missing_planning_tree_raises_value_error(self) -> None:
        self.root.mkdir(parents=True)
        with self.assertRaises(ValueError):
            self.check()


class TestUnreadablePhasesDir(MilestoneCase):
    # Patch Path.iterdir to raise PermissionError for phases/ (chmod
    # is ineffective as root); mirrors the planning_health tests.

    def test_unreadable_phases_dir_blocks_with_note(self) -> None:
        self.write_complete_tree()
        real_iterdir = Path.iterdir

        def flaky(self_path: Path) -> Iterator[Path]:
            if self_path.name == "phases":
                raise PermissionError(
                    13, "Permission denied", str(self_path)
                )
            return real_iterdir(self_path)

        with mock.patch.object(Path, "iterdir", flaky):
            result = self.check()
        self.assertFalse(result["ready"])
        self.assertIn(
            "unreadable .planning/phases/ directory", result["blockers"]
        )
        self.assertEqual(
            [p["status"] for p in result["phases"]],
            ["missing_dir", "missing_dir"],
        )


class TestCli(MilestoneCase):
    def test_ready_exits_0(self) -> None:
        self.write_complete_tree()
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ready"])
        self.assertEqual(payload["blockers"], [])

    def test_not_ready_exits_1_with_json_on_stdout(self) -> None:
        self.write_complete_tree()
        (self.root / ".planning/phases/02-beta/02-01-SUMMARY.md").unlink()
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertFalse(payload["ready"])
        self.assertEqual(
            payload["blockers"], ["phase 2: missing SUMMARY.md"]
        )

    def test_stdout_byte_identical_on_rerun(self) -> None:
        self.write_complete_tree()
        first = self.run_cli("--root", str(self.root))
        second = self.run_cli("--root", str(self.root))
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout)

    def test_missing_roadmap_exits_2_stderr_only(self) -> None:
        self.write(".planning/STATE.md", "# State\n")
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("ROADMAP.md", proc.stderr)

    def test_empty_roadmap_exits_2_stderr_only(self) -> None:
        self.write(".planning/ROADMAP.md", "# Roadmap\n\nno phases\n")
        self.write(".planning/STATE.md", "# State\n")
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_missing_root_argument_exits_2(self) -> None:
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_nonexistent_root_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.tmp / "no-such-dir"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("does not exist", proc.stderr)

    def test_root_that_is_a_file_exits_2(self) -> None:
        file_path = self.write("plain.txt", "x\n")
        proc = self.run_cli("--root", str(file_path))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_planning_dir_as_root_exits_0(self) -> None:
        self.write_complete_tree()
        proc = self.run_cli("--root", str(self.root / ".planning"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(json.loads(proc.stdout)["ready"])

    def test_main_returns_1_and_prints_json(self) -> None:
        self.write_complete_tree()
        (self.root / ".planning/STATE.md").unlink()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = milestone_close_check.main(["--root", str(self.root)])
        self.assertEqual(rc, 1)
        self.assertEqual(
            json.loads(buf.getvalue())["blockers"],
            ["missing .planning/STATE.md"],
        )

    def test_help_exits_0(self) -> None:
        proc = self.run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--root", proc.stdout)

    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
