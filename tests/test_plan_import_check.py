"""Stdlib unittest suite for omp-plugin/scripts/plan_import_check.py.

Style mirrors tests/test_planning_health.py: the module is loaded
directly for parser-level assertions, and the CLI is driven via
subprocess [sys.executable, script, ...] over tempfile fixtures,
pinning exact exit codes (0 clean / 1 conflicts / 2 usage-malformed)
and key JSON fields.  Deterministic and isolated; no network.
"""

import contextlib
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "plan_import_check.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("plan_import_check_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plan_import_check = _load()

CONTEXT = (
    "# Context\n\n## Locked decisions\n\n- DEC-1: Use SQLite for local state.\n- DEC-2: Scripts are stdlib-only.\n"
)
STATE = "# State\n\n## Decisions\n\n1. Cache expires after one day.\n"


class PlanImportCheckCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = self.tmp / "repo"
        self._write(self.repo, ".planning/CONTEXT.md", CONTEXT)
        self._write(self.repo, ".planning/STATE.md", STATE)

    def _write(self, root: Path, rel: str, text: str) -> Path:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_cli(self, *args: str) -> tuple[int, Any, str, str]:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            check=False,
        )
        payload = json.loads(proc.stdout) if proc.stdout.strip() else None
        return proc.returncode, payload, proc.stdout, proc.stderr

    def snapshot(self, root: Path) -> dict[str, str]:
        return {
            p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*"))
            if p.is_file()
        }


class TestCleanPlan(PlanImportCheckCase):
    def test_conforming_markdown_plan_accepted(self) -> None:
        plan = self._write(
            self.tmp,
            "plan.md",
            (
                "# Import plan\n\n"
                "- DEC-1: Use SQLite for local state\n"  # trailing '.' normalised away
                "- NEW-1: Add an export command\n"
            ),
        )
        code, payload, _, _ = self.run_cli("--plan", str(plan), "--root", str(self.repo))
        self.assertEqual(code, 0)
        self.assertEqual(payload, {"accepted": ["DEC-1", "NEW-1"], "conflicts": []})

    def test_numbered_decision_synthesises_d_id(self) -> None:
        plan = self._write(self.tmp, "plan.md", "- D-1: Cache expires after one day\n")
        code, payload, _, _ = self.run_cli("--plan", str(plan), "--root", str(self.repo))
        self.assertEqual(code, 0)
        self.assertEqual(payload["accepted"], ["D-1"])
        self.assertEqual(payload["conflicts"], [])


class TestConflict(PlanImportCheckCase):
    def test_conflicting_decision_text_exit1(self) -> None:
        plan = self._write(self.tmp, "plan.md", "- DEC-1: Use Postgres for local state\n")
        code, payload, _, _ = self.run_cli("--plan", str(plan), "--root", str(self.repo))
        self.assertEqual(code, 1)
        self.assertEqual(payload["accepted"], [])
        self.assertEqual(len(payload["conflicts"]), 1)
        conflict = payload["conflicts"][0]
        self.assertEqual(conflict["id"], "DEC-1")
        self.assertTrue(conflict["plan_ref"].endswith("plan.md:1"), conflict)
        self.assertEqual(conflict["decision_ref"], ".planning/CONTEXT.md:5")
        self.assertIn("DEC-1", conflict["detail"])
        self.assertIn("Postgres", conflict["detail"])
        self.assertIn("SQLite", conflict["detail"])

    def test_duplicate_plan_id_with_different_text_conflicts(self) -> None:
        plan = self._write(self.tmp, "plan.md", ("- NEW-1: First wording\n- NEW-1: Second wording\n"))
        code, payload, _, _ = self.run_cli("--plan", str(plan), "--root", str(self.repo))
        self.assertEqual(code, 1)
        self.assertEqual([c["id"] for c in payload["conflicts"]], ["NEW-1"])
        self.assertEqual(payload["accepted"], [])


class TestJsonPlan(PlanImportCheckCase):
    def test_conforming_json_plan_accepted(self) -> None:
        plan = self._write(
            self.tmp,
            "plan.json",
            json.dumps(
                {
                    "items": [
                        {"id": "DEC-2", "text": "Scripts are stdlib-only"},
                        {"id": "NEW-9", "title": "Ship it"},
                    ]
                }
            ),
        )
        code, payload, _, _ = self.run_cli("--plan", str(plan), "--root", str(self.repo))
        self.assertEqual(code, 0)
        self.assertEqual(payload["accepted"], ["DEC-2", "NEW-9"])
        self.assertEqual(payload["conflicts"], [])

    def test_conflicting_json_plan_exit1_with_items_ref(self) -> None:
        plan = self._write(
            self.tmp,
            "plan.json",
            json.dumps(
                [
                    {"id": "DEC-2", "statement": "Scripts may use any library"},
                ]
            ),
        )
        code, payload, _, _ = self.run_cli("--plan", str(plan), "--root", str(self.repo))
        self.assertEqual(code, 1)
        self.assertEqual(payload["conflicts"][0]["id"], "DEC-2")
        self.assertTrue(
            payload["conflicts"][0]["plan_ref"].endswith("plan.json:items[0]"),
            payload["conflicts"],
        )


class TestMalformedAndUsage(PlanImportCheckCase):
    def test_malformed_json_exit2(self) -> None:
        plan = self._write(self.tmp, "bad.json", "{not json")
        code, payload, stdout, stderr = self.run_cli("--plan", str(plan), "--root", str(self.repo))
        self.assertEqual(code, 2)
        self.assertIsNone(payload)
        self.assertIn("error", json.loads(stderr))

    def test_json_entry_without_id_exit2(self) -> None:
        plan = self._write(self.tmp, "bad.json", json.dumps({"items": [{"text": "x"}]}))
        code, _, _, _ = self.run_cli("--plan", str(plan), "--root", str(self.repo))
        self.assertEqual(code, 2)

    def test_markdown_plan_without_ids_exit2(self) -> None:
        plan = self._write(self.tmp, "plan.md", "# Plan\n\nJust prose, no ids.\n")
        code, _, _, _ = self.run_cli("--plan", str(plan), "--root", str(self.repo))
        self.assertEqual(code, 2)

    def test_missing_plan_file_exit2(self) -> None:
        code, _, _, _ = self.run_cli("--plan", str(self.tmp / "absent.md"), "--root", str(self.repo))
        self.assertEqual(code, 2)

    def test_missing_root_exit2(self) -> None:
        plan = self._write(self.tmp, "plan.md", "- NEW-1: Anything\n")
        code, _, _, _ = self.run_cli("--plan", str(plan), "--root", str(self.tmp / "absent"))
        self.assertEqual(code, 2)

    def test_root_without_decision_sources_exit2(self) -> None:
        plan = self._write(self.tmp, "plan.md", "- NEW-1: Anything\n")
        bare = self.tmp / "bare"
        bare.mkdir()
        code, _, _, _ = self.run_cli("--plan", str(plan), "--root", str(bare))
        self.assertEqual(code, 2)

    def test_no_arguments_exit2(self) -> None:
        code, _, _, _ = self.run_cli()
        self.assertEqual(code, 2)


class TestReadOnlyAndDeterminism(PlanImportCheckCase):
    def test_writes_nothing(self) -> None:
        plan = self._write(self.tmp, "plan.md", "- DEC-1: Use SQLite for local state\n")
        before = self.snapshot(self.tmp)
        code, _, _, _ = self.run_cli("--plan", str(plan), "--root", str(self.repo))
        self.assertEqual(code, 0)
        self.assertEqual(self.snapshot(self.tmp), before)

    def test_deterministic_output(self) -> None:
        plan = self._write(self.tmp, "plan.md", "- DEC-1: Different text\n- NEW-1: New\n")
        code1, _, out1, _ = self.run_cli("--plan", str(plan), "--root", str(self.repo))
        code2, _, out2, _ = self.run_cli("--plan", str(plan), "--root", str(self.repo))
        self.assertEqual(code1, code2)
        self.assertEqual(out1, out2)


class TestParsers(PlanImportCheckCase):
    def test_extract_entries_heading_bullet_and_bold(self) -> None:
        text = "## DEC-10: Heading decision\n\n- **DEC-11** -- Bullet decision.\nplain prose without an entry line\n"
        entries = plan_import_check.extract_entries(text)
        self.assertEqual([e["id"] for e in entries], ["DEC-10", "DEC-11"])
        self.assertEqual(entries[0]["line"], 1)
        self.assertEqual(entries[1]["text"], "Bullet decision")

    def test_parse_plan_json_rejects_empty_list(self) -> None:
        with self.assertRaises(ValueError):
            plan_import_check.parse_plan_json([], "plan.json")
        with self.assertRaises(ValueError):
            plan_import_check.parse_plan_json({"nope": []}, "plan.json")

    def test_self_test_passes(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(plan_import_check._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
