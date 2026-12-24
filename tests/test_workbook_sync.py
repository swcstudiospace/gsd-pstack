"""Stdlib unittest suite for omp-plugin/scripts/workbook_sync.py.

Subprocess pattern (mirrors tests/test_progress_report.py): every test runs
the script via ``[sys.executable, script, ...]`` against tempfile fixtures,
pinning exit codes (0/1/2/3) and the exact bytes of CONTEXT.md. No network,
no writes outside temp dirs.
Run: python3 -m unittest tests.test_workbook_sync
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
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "workbook_sync.py"

BEGIN = "<!-- gsd:workbook:begin -->"
END = "<!-- gsd:workbook:end -->"
CONTEXT = "# Phase 2 context\n\nSome notes.\nKeep   these bytes\t exactly.\n"


class WorkbookSyncCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.phase_dir = self.root / ".planning" / "phases" / "02-beta"
        self.phase_dir.mkdir(parents=True)
        self.context = self.phase_dir / "CONTEXT.md"

    def run_cli(self, *args: str, phase: str="2",
                root: str | Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(root or self.root),
             "--phase", phase, *args],
            capture_output=True, text=True, check=False,
        )

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        result: dict[str, Any] = json.loads(proc.stdout)
        return result

    def read(self) -> str:
        return self.context.read_bytes().decode("utf-8")

    def test_first_write_creates_context_with_one_block(self) -> None:
        proc = self.run_cli("--workbook", "feature")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        text = self.read()
        self.assertEqual(text.count(BEGIN), 1)
        self.assertEqual(text.count(END), 1)
        self.assertTrue(text.startswith(BEGIN + "\n"))
        self.assertIn("- chosen: feature\n", text)
        self.assertIn("- stage_reached: explicit\n", text)
        self.assertTrue(text.endswith(END + "\n"))
        result = self.payload(proc)
        self.assertEqual(result["chosen"], "feature")
        self.assertTrue(result["written"])
        self.assertFalse(result["degraded"])

    def test_first_write_appends_and_preserves_existing_bytes(self) -> None:
        self.context.write_text(CONTEXT, encoding="utf-8")
        proc = self.run_cli("--workbook", "bug-fix")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        text = self.read()
        self.assertTrue(text.startswith(CONTEXT))
        self.assertEqual(text[len(CONTEXT):].split("\n")[0], "")
        self.assertIn("- chosen: bug-fix\n", text)

    def test_second_identical_write_is_byte_identical(self) -> None:
        self.context.write_text(CONTEXT, encoding="utf-8")
        self.assertEqual(self.run_cli("--workbook", "feature").returncode, 0)
        first = self.context.read_bytes()
        mtime = self.context.stat().st_mtime_ns
        proc = self.run_cli("--workbook", "feature")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.context.read_bytes(), first)
        self.assertEqual(self.context.stat().st_mtime_ns, mtime)
        self.assertFalse(self.payload(proc)["written"])

    def test_changed_workbook_replaces_only_the_block(self) -> None:
        self.context.write_text(CONTEXT, encoding="utf-8")
        self.run_cli("--workbook", "feature")
        before = self.read()
        proc = self.run_cli("--workbook", "shipping")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        after = self.read()
        self.assertEqual(after.count(BEGIN), 1)
        self.assertEqual(after.count(END), 1)
        self.assertEqual(after, before.replace("- chosen: feature\n",
                                               "- chosen: shipping\n"))
        self.assertTrue(after.startswith(CONTEXT))

    def test_explicit_none_records_none(self) -> None:
        self.context.write_text(CONTEXT, encoding="utf-8")
        proc = self.run_cli("--workbook", "none")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        text = self.read()
        self.assertIn("- chosen: none\n", text)
        self.assertIn("- stage_reached: explicit-none\n", text)
        self.assertTrue(text.startswith(CONTEXT))

    def test_injected_names_exit_2_and_write_nothing(self) -> None:
        for name in ("../x", "/etc/passwd", "a/b", "Feature", "-lead",
                     "x" * 42, "a\nb", ""):
            with self.subTest(name=name):
                proc = self.run_cli("--workbook", name)
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertFalse(self.context.exists())

    def test_non_integer_phase_exits_2(self) -> None:
        for phase in ("x", "1.5", "-1", "../2", ""):
            with self.subTest(phase=phase):
                proc = self.run_cli("--workbook", "none", phase=phase)
                self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertFalse(self.context.exists())

    def test_missing_phase_dir_exits_1_and_creates_nothing(self) -> None:
        proc = self.run_cli("--workbook", "none", phase="7")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(
            sorted(p.name for p in (self.root / ".planning" / "phases").iterdir()),
            ["02-beta"])
        no_phases = self.root / "empty"
        no_phases.mkdir()
        proc = self.run_cli("--workbook", "none", root=no_phases)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(list(no_phases.iterdir()), [])

    def test_missing_root_exits_2(self) -> None:
        proc = self.run_cli("--workbook", "none", root=self.root / "nope")
        self.assertEqual(proc.returncode, 2, proc.stderr)

    def test_symlinked_context_is_refused(self) -> None:
        target = self.root / "outside.md"
        target.write_text("outside\n", encoding="utf-8")
        os.symlink(target, self.context)
        proc = self.run_cli("--workbook", "feature")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(target.read_text(encoding="utf-8"), "outside\n")
        self.assertTrue(self.context.is_symlink())

    def test_symlinked_phase_dir_escaping_root_is_refused(self) -> None:
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        (self.root / ".planning" / "phases" / "03-escape").symlink_to(
            outside.name, target_is_directory=True)
        proc = self.run_cli("--workbook", "feature", phase="3")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(os.listdir(outside.name), [])

    def test_symlinked_phases_dir_is_refused(self) -> None:
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        (Path(outside.name) / "02-beta").mkdir()
        phases = self.root / ".planning" / "phases"
        for child in phases.iterdir():
            child.rmdir()
        phases.rmdir()
        phases.symlink_to(outside.name, target_is_directory=True)
        proc = self.run_cli("--workbook", "feature")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(os.listdir(Path(outside.name) / "02-beta"), [])

    def test_unknown_but_valid_name_degrades_to_none_exit_3(self) -> None:
        self.context.write_text(CONTEXT, encoding="utf-8")
        proc = self.run_cli("--workbook", "no-such-workbook")
        self.assertEqual(proc.returncode, 3, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(result["chosen"], "none")
        self.assertTrue(result["degraded"])
        self.assertIn("unknown-workbook:no-such-workbook", result["issues"])
        text = self.read()
        self.assertTrue(text.startswith(CONTEXT))
        self.assertIn("- chosen: none\n", text)
        self.assertIn("- issues: unknown-workbook:no-such-workbook\n", text)

    def test_malformed_registry_degrades_with_reason(self) -> None:
        bad = self.root / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        proc = self.run_cli("--workbook", "feature", "--registry", str(bad))
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertEqual(self.payload(proc)["issues"], ["registry-unreadable"])
        wrong = self.root / "wrong.json"
        wrong.write_text('{"tools": 3}', encoding="utf-8")
        proc = self.run_cli("--prompt", "debug the failing run",
                            "--registry", str(wrong))
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertEqual(self.payload(proc)["issues"], ["registry-malformed"])
        self.assertIn("- chosen: none\n", self.read())

    def test_autonomous_prompt_routes_through_suite_entry(self) -> None:
        proc = self.run_cli("--prompt", "root-cause debugging of a failing run")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(result["chosen"], "bug-fix")
        self.assertIn(result["stage_reached"], ("T1", "T2"))
        self.assertIn("- chosen: bug-fix\n", self.read())

    def test_autonomous_unconfident_prompt_records_none_exit_0(self) -> None:
        proc = self.run_cli("--prompt", "hello there")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(result["chosen"], "none")
        self.assertEqual(result["stage_reached"], "fallback")
        self.assertFalse(result["degraded"])

    def test_autonomous_uses_context_text_and_ignores_own_block(self) -> None:
        self.context.write_text(
            "# Ctx\n\nroot-cause debugging of a failing run\n", encoding="utf-8")
        self.assertEqual(self.run_cli().returncode, 0)
        first = self.read()
        self.assertIn("- chosen: bug-fix\n", first)
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.read(), first)

    def test_hostile_marker_text_is_preserved_and_last_pair_replaced(self) -> None:
        hostile = (
            f"intro {BEGIN} inline\n{END}\n"
            f"{BEGIN}\nfake block\n{END}\ntail text\n{BEGIN}\ndangling\n"
        )
        self.context.write_text(hostile, encoding="utf-8")
        self.assertEqual(self.run_cli("--workbook", "feature").returncode, 0)
        first = self.read()
        self.assertTrue(first.startswith(hostile))
        self.assertEqual(first.count(BEGIN), hostile.count(BEGIN) + 1)
        self.assertEqual(self.run_cli("--workbook", "feature").returncode, 0)
        self.assertEqual(self.read(), first)
        self.assertEqual(self.run_cli("--workbook", "shipping").returncode, 0)
        second = self.read()
        self.assertTrue(second.startswith(hostile))
        self.assertEqual(second.count(BEGIN), first.count(BEGIN))
        self.assertIn("- chosen: shipping\n", second)
        self.assertEqual(second.count("- chosen: "), 1)

    def test_trailing_whitespace_after_block_is_preserved(self) -> None:
        self.assertEqual(self.run_cli("--workbook", "feature").returncode, 0)
        edited = self.read() + "\n\n"
        self.context.write_text(edited, encoding="utf-8")
        self.assertEqual(self.run_cli("--workbook", "shipping").returncode, 0)
        self.assertTrue(self.read().endswith(END + "\n\n\n"))

    def test_non_utf8_bytes_round_trip(self) -> None:
        raw = b"# Ctx\n\xff\xfe raw bytes\r\nline\r\n"
        self.context.write_bytes(raw)
        self.assertEqual(self.run_cli("--workbook", "feature").returncode, 0)
        self.assertTrue(self.context.read_bytes().startswith(raw))

    def test_no_temp_files_left_behind(self) -> None:
        self.run_cli("--workbook", "feature")
        self.run_cli("--workbook", "shipping")
        self.assertEqual(sorted(p.name for p in self.phase_dir.iterdir()),
                         ["CONTEXT.md"])

    def test_self_test_passes(self) -> None:
        proc = subprocess.run([sys.executable, str(SCRIPT), "--self-test"],
                              capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
