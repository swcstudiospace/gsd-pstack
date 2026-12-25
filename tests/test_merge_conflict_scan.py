"""Stdlib unittest suite for omp-plugin/scripts/merge_conflict_scan.py.

Subprocess pattern (mirrors tests/test_planning_stats.py): every
test runs the script via ``[sys.executable, script, ...]`` against
tempfile fixtures, pinning exact exit codes (0/1/2) and key JSON
fields. No network, no writes outside temp dirs. The live git leg
is exercised only through its absent path (non-repository root),
which must record "unavailable" and exit 2 without crashing; the
proven leg is the --porcelain-file fixture mode.
Run: python3 -m unittest tests.test_merge_conflict_scan
  or: python3 -m unittest discover -s tests -p 'test_merge_conflict_scan.py'
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "merge_conflict_scan.py"
LT = chr(60)
MARKER = LT * 7
CLEAN_PORCELAIN = " M a.txt\n?? src.py\n"
SEEDED_PORCELAIN = "UU src.py\n M a.txt\n"


class MergeConflictScanCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "repo"

    def write(self, rel: str, text: str, base: Path | None = None) -> Path:
        path = (base or self.root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_clean_tree(self) -> Path:
        self.write("a.txt", "hello\n")
        self.write("src.py", "ok = 1\nx = 2\n")
        porcelain = self.tmp / "clean.porc"
        porcelain.write_text(CLEAN_PORCELAIN, encoding="utf-8")
        return porcelain

    def write_seeded_tree(self) -> Path:
        self.write_clean_tree()
        self.write(
            "src.py",
            "ok = 1\n" + MARKER + " HEAD\nx = 2\n"
            + LT * 7 + "\n"
            + LT * 8 + " extra\n"
            + "value " + MARKER + " not at column zero\n",
        )
        porcelain = self.tmp / "seeded.porc"
        porcelain.write_text(SEEDED_PORCELAIN, encoding="utf-8")
        return porcelain

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        result: dict[str, Any] = json.loads(proc.stdout)
        return result


class TestCleanFixture(MergeConflictScanCase):
    def test_clean_fixture_exits_0_with_exact_shape(self) -> None:
        porcelain = self.write_clean_tree()
        proc = self.run_cli("--root", str(self.root),
                            "--porcelain-file", str(porcelain))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(
            set(result), {"unmerged", "conflict_markers", "counts"})
        self.assertEqual(result["unmerged"], [])
        self.assertEqual(result["conflict_markers"], [])
        self.assertEqual(result["counts"], {
            "conflict_markers": 0, "files_scanned": 2,
            "live_leg": "fixture", "unmerged": 0,
        })

    def test_output_is_sorted_and_deterministic(self) -> None:
        porcelain = self.write_clean_tree()
        args = ("--root", str(self.root),
                "--porcelain-file", str(porcelain))
        first = self.run_cli(*args)
        second = self.run_cli(*args)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout)
        result = self.payload(first)
        self.assertEqual(
            first.stdout,
            json.dumps(result, indent=2, sort_keys=True) + "\n")

    def test_non_unmerged_xy_pairs_are_not_unmerged(self) -> None:
        self.write_clean_tree()
        porcelain = self.tmp / "mixed.porc"
        porcelain.write_text(
            "M  staged.py\n M unstaged.py\nA  added.py\n"
            " D deleted.py\n?? untracked.py\n",
            encoding="utf-8")
        proc = self.run_cli("--root", str(self.root),
                            "--porcelain-file", str(porcelain))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.payload(proc)["unmerged"], [])


class TestSeededConflicts(MergeConflictScanCase):
    def test_seeded_markers_and_unmerged_exit_1(self) -> None:
        porcelain = self.write_seeded_tree()
        proc = self.run_cli("--root", str(self.root),
                            "--porcelain-file", str(porcelain))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(result["unmerged"], ["src.py"])
        self.assertEqual(result["conflict_markers"], [
            {"line": 2, "path": "src.py"},
            {"line": 4, "path": "src.py"},
        ])
        self.assertEqual(result["counts"], {
            "conflict_markers": 2, "files_scanned": 2,
            "live_leg": "fixture", "unmerged": 1,
        })

    def test_unmerged_without_markers_exits_1(self) -> None:
        self.write_clean_tree()
        porcelain = self.tmp / "uu.porc"
        porcelain.write_text("DU src.py\nAA both-added.py\n",
                             encoding="utf-8")
        proc = self.run_cli("--root", str(self.root),
                            "--porcelain-file", str(porcelain))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(result["unmerged"],
                         ["both-added.py", "src.py"])
        self.assertEqual(result["counts"]["conflict_markers"], 0)

    def test_markers_inside_dot_git_are_ignored(self) -> None:
        porcelain = self.write_clean_tree()
        self.write(".git/hooks/bad.py",
                   MARKER + " HEAD\nvalue\n")
        proc = self.run_cli("--root", str(self.root),
                            "--porcelain-file", str(porcelain))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.payload(proc)["conflict_markers"], [])


class TestLiveLegAbsent(MergeConflictScanCase):
    def test_non_repo_root_records_unavailable_exit_2(self) -> None:
        self.root.mkdir(parents=True)
        self.write("a.txt", "hello\n")
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertEqual(proc.stdout, "")
        self.assertIn("unavailable", proc.stderr.lower())
        self.assertNotIn("Traceback", proc.stderr)

    def test_non_repo_root_with_markers_still_exit_2(self) -> None:
        self.write("src.py", MARKER + " HEAD\n")
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("unavailable", proc.stderr.lower())


class TestLiveLegDecoding(MergeConflictScanCase):
    def test_undecodable_and_spaced_paths_are_reported_verbatim(self) -> None:
        self.root.mkdir(parents=True)
        git = self.tmp / "bin" / "git"
        self.write("git", "#!/bin/sh\nprintf 'UU caf\\377 \"a\".py\\0UU caf\\376 \"a\".py\\0R  new\\0UU old\\0'\n", base=git.parent)
        git.chmod(0o755)
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(self.root)],
            capture_output=True, text=True, check=False,
            env={**os.environ, "PATH": f"{git.parent}{os.pathsep}{os.environ['PATH']}"},
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(self.payload(proc)["unmerged"], ['caf\\xfe "a".py', 'caf\\xff "a".py'])


class TestUsage(MergeConflictScanCase):
    def test_missing_root_dir_exits_2(self) -> None:
        porcelain = self.write_clean_tree()
        proc = self.run_cli("--root", str(self.tmp / "nope"),
                            "--porcelain-file", str(porcelain))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_missing_root_without_porcelain_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.tmp / "nope"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_missing_porcelain_file_exits_2(self) -> None:
        self.write_clean_tree()
        proc = self.run_cli("--root", str(self.root),
                            "--porcelain-file",
                            str(self.tmp / "nope.porc"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_malformed_porcelain_file_exits_2(self) -> None:
        self.write_clean_tree()
        bad = self.tmp / "bad.porc"
        bad.write_text("x\n", encoding="utf-8")
        proc = self.run_cli("--root", str(self.root),
                            "--porcelain-file", str(bad))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_malformed_porcelain_no_space_exits_2(self) -> None:
        self.write_clean_tree()
        bad = self.tmp / "bad2.porc"
        bad.write_text("UUxsrc.py\n", encoding="utf-8")
        proc = self.run_cli("--root", str(self.root),
                            "--porcelain-file", str(bad))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_help_exits_0(self) -> None:
        proc = self.run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--root", proc.stdout)
        self.assertIn("--porcelain-file", proc.stdout)


class TestSelfTest(MergeConflictScanCase):
    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)


if __name__ == "__main__":
    unittest.main()
