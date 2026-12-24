"""Stdlib unittest suite for omp-plugin/scripts/continual_learning.py.

Import by path via importlib.  No network; CLI subprocess checks feed
stdin / temp files only.
Run: python3 -m unittest discover -s tests
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "continual_learning.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("continual_learning_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


continual_learning = _load()

AGENTS_MD = "# AGENTS\n\n- Runs tests with `make test`.\n- Deploys on Fridays.\n"

FIXTURE_ROWS = [
    {"fact": "Caches embeddings locally.", "source_ref": "notes/cache.md"},
    {"fact": "Deploys on Fridays.", "source_ref": "notes/deploy.md"},
    {"fact": "Uses Bun for the gateway.", "source_ref": ""},
]


class TestFixtureOutcome(unittest.TestCase):
    def test_one_stale_one_duplicate_one_unsourced(self) -> None:
        plan = continual_learning.plan_edits(AGENTS_MD, FIXTURE_ROWS)

        self.assertEqual(len(plan["proposed_edits"]), 1)
        edit = plan["proposed_edits"][0]
        self.assertEqual(edit["anchor_line"], "- Deploys on Fridays.")
        self.assertEqual(edit["source_ref"], "notes/cache.md")
        self.assertEqual(
            edit["new_text"],
            "- Deploys on Fridays.\n- Caches embeddings locally.",
        )

        self.assertEqual(
            plan["skipped"],
            [
                {"fact": "Deploys on Fridays.", "reason": "duplicate"},
                {"fact": "Uses Bun for the gateway.", "reason": "unsourced"},
            ],
        )
        self.assertEqual(
            plan["counts"],
            {
                "total": 3,
                "proposed": 1,
                "skipped": 2,
                "duplicate": 1,
                "unsourced": 1,
                "anchor_missing": 0,
                "empty": 0,
            },
        )

    def test_idempotent_after_applying_edits_in_memory(self) -> None:
        plan = continual_learning.plan_edits(AGENTS_MD, FIXTURE_ROWS)
        applied = continual_learning.apply_proposed_edits(
            AGENTS_MD, plan["proposed_edits"]
        )
        self.assertIn("- Caches embeddings locally.", applied)

        rerun = continual_learning.plan_edits(applied, FIXTURE_ROWS)
        self.assertEqual(rerun["proposed_edits"], [])
        reasons = [entry["reason"] for entry in rerun["skipped"]]
        self.assertEqual(reasons, ["duplicate", "duplicate", "unsourced"])


class TestSkipRules(unittest.TestCase):
    def test_anchor_missing_for_explicit_anchor_not_in_text(self) -> None:
        rows = [
            {
                "fact": "Anchored nowhere.",
                "source_ref": "notes/x.md",
                "anchor": "- Missing line.",
            }
        ]
        plan = continual_learning.plan_edits(AGENTS_MD, rows)
        self.assertEqual(plan["proposed_edits"], [])
        self.assertEqual(
            plan["skipped"], [{"fact": "Anchored nowhere.", "reason": "anchor-missing"}]
        )
        self.assertEqual(plan["counts"]["anchor_missing"], 1)

    def test_anchor_missing_when_text_has_no_non_empty_line(self) -> None:
        rows = [{"fact": "New fact.", "source_ref": "notes/x.md"}]
        for text in ("", "\n\n  \n"):
            plan = continual_learning.plan_edits(text, rows)
            self.assertEqual(plan["proposed_edits"], [])
            self.assertEqual(plan["skipped"][0]["reason"], "anchor-missing")

    def test_explicit_anchor_present_is_used(self) -> None:
        rows = [
            {
                "fact": "New fact.",
                "source_ref": "notes/x.md",
                "anchor": "- Runs tests with `make test`.",
            }
        ]
        plan = continual_learning.plan_edits(AGENTS_MD, rows)
        self.assertEqual(len(plan["proposed_edits"]), 1)
        self.assertEqual(
            plan["proposed_edits"][0]["new_text"],
            "- Runs tests with `make test`.\n- New fact.",
        )

    def test_unsourced_variants(self) -> None:
        rows = [
            {"fact": "A."},
            {"fact": "B.", "source_ref": None},
            {"fact": "C.", "source_ref": "   "},
        ]
        plan = continual_learning.plan_edits(AGENTS_MD, rows)
        self.assertEqual(plan["proposed_edits"], [])
        self.assertEqual(
            [entry["reason"] for entry in plan["skipped"]],
            ["unsourced", "unsourced", "unsourced"],
        )
        self.assertEqual(plan["counts"]["unsourced"], 3)

    def test_unsourced_wins_over_duplicate(self) -> None:
        rows = [{"fact": "Deploys on Fridays."}]
        plan = continual_learning.plan_edits(AGENTS_MD, rows)
        self.assertEqual(plan["skipped"][0]["reason"], "unsourced")

    def test_duplicate_within_batch_second_row_skipped(self) -> None:
        rows = [
            {"fact": "Brand new fact.", "source_ref": "notes/a.md"},
            {"fact": "Brand new fact.", "source_ref": "notes/b.md"},
        ]
        plan = continual_learning.plan_edits(AGENTS_MD, rows)
        self.assertEqual(len(plan["proposed_edits"]), 1)
        self.assertEqual(
            plan["skipped"], [{"fact": "Brand new fact.", "reason": "duplicate"}]
        )

    def test_empty_fact_skipped(self) -> None:
        rows = [{"fact": "   ", "source_ref": "notes/a.md"}]
        plan = continual_learning.plan_edits(AGENTS_MD, rows)
        self.assertEqual(plan["proposed_edits"], [])
        self.assertEqual(plan["skipped"], [{"fact": "", "reason": "empty"}])
        self.assertEqual(plan["counts"]["empty"], 1)

    def test_malformed_rows_raise_value_error(self) -> None:
        with self.assertRaises(ValueError):
            continual_learning.plan_edits(AGENTS_MD, ["not-an-object"])
        with self.assertRaises(ValueError):
            continual_learning.plan_edits(AGENTS_MD, [{"source_ref": "x.md"}])
        with self.assertRaises(ValueError):
            continual_learning.plan_edits(
                AGENTS_MD, [{"fact": "A.", "source_ref": 42}]
            )


class TestApplyEdits(unittest.TestCase):
    def test_missing_anchor_raises(self) -> None:
        with self.assertRaises(ValueError):
            continual_learning.apply_proposed_edits(
                AGENTS_MD,
                [{"anchor_line": "- Nope.", "new_text": "- Nope.\n- X.", "source_ref": "n"}],
            )

    def test_apply_preserves_trailing_newline_shape(self) -> None:
        text = "# A\n- One."
        applied = continual_learning.apply_proposed_edits(
            text,
            [{"anchor_line": "- One.", "new_text": "- One.\n- Two.", "source_ref": "n"}],
        )
        self.assertEqual(applied, "# A\n- One.\n- Two.")


class TestCli(unittest.TestCase):
    def run_cli(self, args: list[str], stdin_text: str="") -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            input=stdin_text,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_stdin_json_plan(self) -> None:
        payload = {"agents_md_text": AGENTS_MD, "learning_rows": FIXTURE_ROWS}
        proc = self.run_cli([], json.dumps(payload))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        plan = json.loads(proc.stdout)
        self.assertEqual(len(plan["proposed_edits"]), 1)
        self.assertEqual(plan["counts"]["duplicate"], 1)
        self.assertEqual(plan["counts"]["unsourced"], 1)

    def test_input_file_and_agents_md_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "AGENTS.md").write_text(AGENTS_MD, encoding="utf-8")
            (root / "rows.json").write_text(
                json.dumps({"learning_rows": FIXTURE_ROWS}), encoding="utf-8"
            )
            proc = self.run_cli(
                ["--input", str(root / "rows.json"), "--agents-md", str(root / "AGENTS.md")]
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        plan = json.loads(proc.stdout)
        self.assertEqual(len(plan["proposed_edits"]), 1)
        self.assertEqual(plan["proposed_edits"][0]["source_ref"], "notes/cache.md")

    def test_malformed_json_exits_2(self) -> None:
        proc = self.run_cli([], "{not json")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("ERROR", proc.stderr)

    def test_missing_agents_md_text_exits_2(self) -> None:
        proc = self.run_cli([], json.dumps({"learning_rows": []}))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("agents_md_text", proc.stderr)

    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli(["--self-test"])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("FAIL ", proc.stdout)


if __name__ == "__main__":
    unittest.main()
