"""Stdlib unittest suite for omp-plugin/scripts/poteto_explain.py.

Subprocess pattern (mirrors tests/test_progress_report.py): every test
runs the script via ``[sys.executable, script, ...]`` against tempfile
fixtures, pinning exact exit codes and key JSON fields. No network, no
writes outside temp dirs.
Run: python3 -m unittest tests.test_poteto_explain
"""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "poteto_explain.py"
LIFECYCLE = REPO_ROOT / "omp-plugin" / "scripts" / "lifecycle_next.py"

ROADMAP = "# Roadmap\n\n- [ ] Phase 1: Alpha\n\n### Phase 1: Alpha\n"
STATE = "# State\n\n## Phase 1: Alpha\n\nWorking on alpha.\n"

# Designed material-difference tie from tests/test_selection_corpus.py.
PARKED_PROMPT = "show gsd stats and tell me what did i get done"


def tree_hash(root: Path) -> str:
    """Digest of every path (and file content) under root."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        digest.update(str(path.relative_to(root)).encode() + b"\0")
        if path.is_file():
            digest.update(path.read_bytes())
    return digest.hexdigest()


class ExplainCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.write(".planning/ROADMAP.md", ROADMAP)
        self.write(".planning/STATE.md", STATE)
        self.write(".planning/phases/01-alpha/01-CONTEXT.md", "context\n")

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_cli(self, *args: str, root: bool = True) -> subprocess.CompletedProcess[str]:
        argv = ["--root", str(self.root)] if root else []
        return subprocess.run(
            [sys.executable, str(SCRIPT), *argv, *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(proc.stdout)
        return data


class TestSelection(ExplainCase):
    def test_explicit_first_token_tool(self) -> None:
        proc = self.run_cli("ci-ship", "land", "this", "pull", "request")
        out = self.payload(proc)
        self.assertEqual(out["schema_version"], 1)
        self.assertEqual(out["selection"]["mode"], "explicit_first_token")
        self.assertEqual(out["selection"]["tool"], "ci-ship")
        self.assertEqual(out["selection"]["effective_prompt"], "land this pull request")
        self.assertEqual(out["selection"]["dispatch_exit"], 0)
        self.assertFalse(out["selection"]["would_persist"])
        self.assertEqual(out["would_write"], [])
        self.assertEqual(out["workbook"]["entry"], "ci-ship")
        self.assertIn("lifecycle", out)

    def test_explicit_tool_flag_beats_first_token(self) -> None:
        out = self.payload(self.run_cli("--tool", "ci-ship", "ralph-debug debug this crash"))
        self.assertEqual(out["selection"]["mode"], "explicit")
        self.assertEqual(out["selection"]["tool"], "ci-ship")
        self.assertEqual(out["tool_flag"], "ci-ship")

    def test_autonomous_prompt(self) -> None:
        proc = self.run_cli("please run ci-ship now")
        out = self.payload(proc)
        self.assertEqual(out["selection"]["mode"], "autonomous")
        self.assertEqual(out["selection"]["tool"], "ci-ship")
        self.assertGreaterEqual(out["selection"]["score"], 2)
        self.assertEqual(out["workbook"]["agrees_with_selection"], True)
        self.assertTrue(out["workbook"]["workbook"])
        self.assertTrue(out["workbook"]["done_check"])

    def test_parked_tie_exits_1_with_hitl(self) -> None:
        proc = self.run_cli(PARKED_PROMPT)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        out = self.payload(proc)
        self.assertEqual(out["selection"]["mode"], "parked")
        self.assertEqual(out["selection"]["dispatch_exit"], 3)
        self.assertEqual(out["selection"]["hitl"]["needs"], "human-decision")
        self.assertGreaterEqual(len(out["selection"]["candidates"]), 2)
        self.assertTrue(any("parks for HITL" in p for p in out["problems"]))
        self.assertEqual(out["would_write"], [])

    def test_unknown_first_token_falls_to_autonomous(self) -> None:
        proc = self.run_cli("ci-ships land the pr")
        out = self.payload(proc)
        self.assertEqual(out["selection"]["mode"], "autonomous")
        self.assertEqual(out["selection"]["tool"], "ci-ship")
        self.assertEqual(out["selection"]["effective_prompt"], "ci-ships land the pr")

    def test_unrouted_prompt_falls_back_to_workbook_select(self) -> None:
        out = self.payload(self.run_cli("frobnicate the widget"))
        self.assertEqual(out["selection"]["mode"], "fallback")
        self.assertEqual(out["selection"]["tool"], "workbook-select")
        self.assertEqual(out["workbook"]["mode"], "fallback")


class TestLifecycle(ExplainCase):
    @unittest.skipIf(LIFECYCLE.exists(), "lifecycle_next.py present")
    def test_unavailable_is_null_with_note(self) -> None:
        proc = self.run_cli("ci-ship land the pr")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = self.payload(proc)
        self.assertIsNone(out["lifecycle"])
        self.assertIn("lifecycle-next unavailable", out["notes"])

    @unittest.skipIf(LIFECYCLE.exists(), "lifecycle_next.py present")
    def test_require_lifecycle_exits_3_when_unavailable(self) -> None:
        proc = self.run_cli("--require-lifecycle", "ci-ship land the pr")
        self.assertEqual(proc.returncode, 3, proc.stderr)
        out = self.payload(proc)
        self.assertIsNone(out["lifecycle"])
        self.assertIn("lifecycle-next unavailable", out["notes"])

    @unittest.skipUnless(LIFECYCLE.exists(), "lifecycle_next.py absent")
    def test_lifecycle_decision_included_when_available(self) -> None:
        proc = self.run_cli("--phase", "1", "ci-ship land the pr")
        out = self.payload(proc)
        self.assertEqual(out["phase"], "1")
        self.assertIsInstance(out["lifecycle"], dict)
        self.assertEqual(out["notes"], [])

    @unittest.skipUnless(LIFECYCLE.exists(), "lifecycle_next.py absent")
    def test_phase_argument_yields_real_lifecycle_decision(self) -> None:
        # Regression (Muse F-1, PR #71): --phase must reach
        # lifecycle_next.select as an int, not a string. A valid phase
        # yields a next-step decision, never an UnknownPhase error object.
        proc = self.run_cli("--phase", "1", "ci-ship land the pr")
        out = self.payload(proc)
        lc = out["lifecycle"]
        self.assertIsInstance(lc, dict)
        self.assertNotEqual(lc.get("action"), "error")
        self.assertNotIn("error", lc)
        self.assertEqual(lc.get("phase"), 1)
        self.assertEqual(lc.get("state"), "discussing")
        self.assertEqual(lc.get("action"), "run")

    @unittest.skipUnless(LIFECYCLE.exists(), "lifecycle_next.py absent")
    def test_decimal_subphase_focuses_roadmap_parent(self) -> None:
        # "1.1" focuses ROADMAP phase 1 (the integer parent), still a real
        # decision rather than an UnknownPhase error.
        proc = self.run_cli("--phase", "1.1", "ci-ship land the pr")
        out = self.payload(proc)
        lc = out["lifecycle"]
        self.assertNotEqual(lc.get("action"), "error")
        self.assertEqual(lc.get("phase"), 1)
        self.assertEqual(out["phase"], "1.1")


class TestUsage(ExplainCase):
    def test_empty_prompt_exits_2(self) -> None:
        for args in ([], [""], ["   "]):
            proc = self.run_cli(*args)
            self.assertEqual(proc.returncode, 2, args)
            self.assertEqual(proc.stdout, "")
            self.assertIn("PROMPT", proc.stderr)

    def test_missing_root_exits_2(self) -> None:
        proc = self.run_cli("ci-ship go", root=False)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--root", proc.stderr)

    def test_nonexistent_root_exits_2(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(self.root / "nope"), "ci-ship go"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)

    def test_malicious_phase_rejected(self) -> None:
        for bad in ("../x", "1;rm -rf /", "1/2", "-1", "", "one", "1.2.3", "9999", "1\n2"):
            proc = self.run_cli("--phase", bad, "ci-ship go")
            self.assertEqual(proc.returncode, 2, repr(bad))
            self.assertEqual(proc.stdout, "", repr(bad))

    def test_malicious_tool_rejected(self) -> None:
        for bad in ("../x", ";rm", "CI-SHIP", "/etc/passwd", "", "a" * 60, "ci ship", "ci-ship\x00"):
            try:
                proc = self.run_cli("--tool", bad, "go")
            except ValueError:  # NUL cannot cross exec; the shape is covered above
                continue
            self.assertEqual(proc.returncode, 2, repr(bad))
            self.assertEqual(proc.stdout, "", repr(bad))

    def test_unknown_tool_exits_2(self) -> None:
        proc = self.run_cli("--tool", "no-such-tool", "go")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("unknown tool", proc.stderr)

    def test_unknown_flag_exits_2(self) -> None:
        proc = self.run_cli("--bogus", "ci-ship go")
        self.assertEqual(proc.returncode, 2)

    def test_dashed_prompt_via_double_dash(self) -> None:
        proc = self.run_cli("--", "-x ci-ship land the pr")
        self.assertIn(proc.returncode, (0, 1))
        out = self.payload(proc)
        self.assertEqual(out["selection"]["tool"], "ci-ship")


class TestReadOnly(ExplainCase):
    def test_zero_mutation(self) -> None:
        prompts = (
            ["ci-ship land this pull request"],
            ["please run ci-ship now"],
            [PARKED_PROMPT],
            ["frobnicate the widget"],
            ["--tool", "ci-ship", "go"],
            ["--phase", "1", "ci-ship land the pr"],
        )
        for prompt in prompts:
            before = tree_hash(self.root)
            self.run_cli(*prompt)
            self.assertEqual(tree_hash(self.root), before, prompt)
            self.assertFalse((self.root / ".gsd").exists(), prompt)

    def test_zero_mutation_on_empty_root(self) -> None:
        bare = Path(self._tmp.name) / "bare"
        bare.mkdir()
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(bare), "ci-ship land the pr"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertIn(proc.returncode, (0, 1, 3))
        self.assertEqual(list(bare.rglob("*")), [])

    def test_existing_run_records_untouched(self) -> None:
        self.write(
            ".gsd/ci-ship/runs/run-1.json",
            json.dumps({"run_id": "run-1", "tool": "ci-ship", "status": "running", "transitions": []}),
        )
        before = tree_hash(self.root)
        out = self.payload(self.run_cli("ci-ship land the pr"))
        self.assertEqual(tree_hash(self.root), before)
        self.assertEqual(len(out["selection"]["lock_holders"]), 1)
        self.assertEqual(out["would_write"], [])


class TestDeterminism(ExplainCase):
    def test_two_runs_are_byte_identical(self) -> None:
        for prompt in (["ci-ship land this pull request"], [PARKED_PROMPT], ["frobnicate the widget"]):
            first = self.run_cli(*prompt)
            second = self.run_cli(*prompt)
            self.assertEqual(first.returncode, second.returncode)
            self.assertEqual(first.stdout, second.stdout)
            self.assertTrue(first.stdout)

    def test_output_is_sorted_json(self) -> None:
        proc = self.run_cli("ci-ship land the pr")
        out = json.loads(proc.stdout)
        self.assertEqual(proc.stdout.strip(), json.dumps(out, indent=2, sort_keys=True))


class TestSelfTest(ExplainCase):
    def test_self_test_exits_0(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--self-test"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)
        self.assertNotIn("FAIL", proc.stdout)


if __name__ == "__main__":
    unittest.main()
