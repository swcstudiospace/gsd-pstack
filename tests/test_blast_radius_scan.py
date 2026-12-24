"""Stdlib unittest suite for omp-plugin/scripts/blast_radius_scan.py.

Subprocess pattern (mirrors tests/test_planning_health.py): every
test runs the script via ``[sys.executable, script, ...]`` against
tempfile fixture trees, pinning exact exit codes (0/1/2) and the
exact affected set with depths and via links.
Run: python3 -m unittest tests.test_blast_radius_scan
  or: python3 -m unittest discover -s tests -p 'test_blast_radius_scan.py'
"""

import json
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Iterable
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "blast_radius_scan.py"

EXPECTED_AFFECTED = [
    {"path": "app/readme.py", "via": "lib/core.py", "depth": 1},
    {"path": "lib/util.py", "via": "lib/core.py", "depth": 1},
    {"path": "web/ui.ts", "via": "lib/core.py", "depth": 1},
    {"path": "app/main.py", "via": "lib/util.py", "depth": 2},
]


class BlastRadiusCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "repo"

    def write(self, rel: str, content: str | bytes) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path

    def write_clean_tree(self) -> None:
        self.write("lib/core.py", "def f():\n    return 1\n")
        self.write("lib/util.py",
                   "from lib.core import f\n\n\ndef g():\n    return f()\n")
        self.write("app/main.py", "from lib.util import g\n")
        self.write("app/readme.py",
                   "# notes\n# see lib/core.py for the core logic\n")
        self.write("app/other.py", "VALUE = 1\n")
        self.write("web/ui.ts", 'import { f } from "../lib/core.py";\n')

    def write_changed(self, entries: Iterable[str], name: str="changed.txt") -> Path:
        path = self.tmp / name
        path.write_text("".join(f"{entry}\n" for entry in entries),
                        encoding="utf-8")
        return path

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )

    def scan(self, entries: Iterable[str]) -> subprocess.CompletedProcess[str]:
        self.write_clean_tree()
        changed = self.write_changed(entries)
        return self.run_cli("--root", str(self.root),
                            "--changed", str(changed))

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        result: dict[str, Any] = json.loads(proc.stdout)
        return result

    def codes(self, proc: subprocess.CompletedProcess[str]) -> set[str]:
        return {f["code"] for f in self.payload(proc)["findings"]}


class TestCleanScan(BlastRadiusCase):
    def test_exact_affected_set_depths_and_counts(self) -> None:
        proc = self.scan(["lib/core.py"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(
            set(result), {"affected", "changed", "counts", "findings"})
        self.assertEqual(result["affected"], EXPECTED_AFFECTED)
        self.assertEqual(result["changed"], ["lib/core.py"])
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["counts"]["by_depth"], {"1": 3, "2": 1})
        self.assertEqual(result["counts"]["affected"], 4)
        self.assertEqual(result["counts"]["changed"], 1)
        self.assertEqual(result["counts"]["files"], 6)

    def test_changed_file_itself_is_not_affected(self) -> None:
        proc = self.scan(["lib/util.py"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(result["affected"], [
            {"path": "app/main.py", "via": "lib/util.py", "depth": 1}])

    def test_deterministic_on_rerun(self) -> None:
        self.write_clean_tree()
        changed = self.write_changed(["lib/core.py"])
        args = ("--root", str(self.root), "--changed", str(changed))
        self.assertEqual(self.run_cli(*args).stdout,
                         self.run_cli(*args).stdout)


class TestFindings(BlastRadiusCase):
    def test_absent_changed_path_exits_1(self) -> None:
        proc = self.scan(["lib/missing.py"])
        self.assertEqual(proc.returncode, 1, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(result["changed"], ["lib/missing.py"])
        self.assertEqual(result["affected"], [])
        self.assertIn(
            ("changed_absent", "lib/missing.py"),
            {(f["code"], f["path"]) for f in result["findings"]})

    def test_dangling_relative_reference_exits_1(self) -> None:
        self.write_clean_tree()
        self.write("web/dangling.ts",
                   'import { y } from "./gone.ts";\n')
        changed = self.write_changed(["lib/core.py"])
        proc = self.run_cli("--root", str(self.root),
                            "--changed", str(changed))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(result["affected"], EXPECTED_AFFECTED)
        self.assertIn(
            ("dangling_ref", "web/dangling.ts"),
            {(f["code"], f["path"]) for f in result["findings"]})

    def test_unreadable_file_exits_1(self) -> None:
        # Invalid UTF-8 (no chmod tricks: permission bits are
        # ineffective when the suite runs as root).
        self.write_clean_tree()
        self.write("app/bad.py", b"\xff\xfe not utf-8\n")
        changed = self.write_changed(["lib/core.py"])
        proc = self.run_cli("--root", str(self.root),
                            "--changed", str(changed))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn(
            ("unreadable_file", "app/bad.py"),
            {(f["code"], f["path"]) for f in self.payload(proc)["findings"]})

    def test_empty_changed_file_exits_1(self) -> None:
        self.write_clean_tree()
        changed = self.write_changed([])
        proc = self.run_cli("--root", str(self.root),
                            "--changed", str(changed))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("empty_changed", self.codes(proc))


class TestUsage(BlastRadiusCase):
    def test_missing_root_dir_exits_2(self) -> None:
        self.write_clean_tree()
        changed = self.write_changed(["lib/core.py"])
        proc = self.run_cli("--root", str(self.tmp / "nope"),
                            "--changed", str(changed))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_missing_changed_file_exits_2(self) -> None:
        self.write_clean_tree()
        proc = self.run_cli("--root", str(self.root),
                            "--changed", str(self.tmp / "nope.txt"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_no_arguments_exits_2(self) -> None:
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_missing_changed_argument_exits_2(self) -> None:
        self.write_clean_tree()
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_help_exits_0(self) -> None:
        proc = self.run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--root", proc.stdout)
        self.assertIn("--changed", proc.stdout)


class TestSelfTest(BlastRadiusCase):
    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)
        self.assertNotIn("FAIL ", proc.stdout)


if __name__ == "__main__":
    unittest.main()
