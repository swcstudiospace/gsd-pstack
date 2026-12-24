"""Stdlib unittest suite for omp-plugin/scripts/verification_map_check.py.

Subprocess pattern (mirrors tests/test_planning_stats.py): every test
runs the script via ``[sys.executable, script, ...]`` against tempfile
fixtures, pinning exact exit codes (0/1/2) and key JSON fields.
No network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_verification_map_check
  or: python3 -m unittest discover -s tests -p 'test_verification_map_check.py'
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "verification_map_check.py"


def skill_text(name: str, trigger: bool=True, evidence: bool=True, done: bool=True) -> str:
    parts = []
    if trigger:
        parts.append(
            "---\n"
            f"name: {name}\n"
            f"description: \"Verify {name}. Use when driving {name}.\"\n"
            "---\n\n"
        )
    parts.append(f"# Verify {name}\n\nDrive the app like a user.\n\n")
    if evidence:
        parts.append(
            "## Evidence\n\nCapture evidence: the action and the "
            "resulting state, saved as proof artifacts.\n\n"
        )
    if done:
        parts.append(
            "## Done check\n\nReopen the saved item and confirm the "
            "observable end state proves it works.\n"
        )
    return "".join(parts)


class VerificationMapCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "skills"
        self.root.mkdir()

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(proc.stdout)
        return data


class TestCleanTree(VerificationMapCase):
    def test_complete_tree_exits_0(self) -> None:
        self.write("verify-app/SKILL.md", skill_text("verify-app"))
        # Lowercase filename must also be discovered (same-case match).
        self.write("verify-cli/skill.md", skill_text("verify-cli"))
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(set(result), {"entries", "gaps"})
        self.assertEqual(result["gaps"], [])
        self.assertEqual(
            result["entries"],
            [
                {
                    "has_done_check": True,
                    "has_evidence_rule": True,
                    "has_trigger": True,
                    "skill": "verify-app",
                },
                {
                    "has_done_check": True,
                    "has_evidence_rule": True,
                    "has_trigger": True,
                    "skill": "verify-cli",
                },
            ],
        )

    def test_output_is_sorted_and_deterministic(self) -> None:
        self.write("verify-app/SKILL.md", skill_text("verify-app"))
        first = self.run_cli("--root", str(self.root))
        second = self.run_cli("--root", str(self.root))
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout)
        self.assertEqual(
            first.stdout,
            json.dumps(self.payload(first), indent=2, sort_keys=True) + "\n",
        )

    def test_single_skill_at_root(self) -> None:
        self.write("SKILL.md", skill_text("lone"))
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            self.payload(proc)["entries"][0]["skill"], self.root.name
        )


class TestGaps(VerificationMapCase):
    def test_missing_evidence_and_done_check_exit_1(self) -> None:
        self.write("verify-app/SKILL.md", skill_text("verify-app"))
        self.write(
            "verify-broken/SKILL.md",
            skill_text("verify-broken", evidence=False, done=False),
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(
            result["gaps"],
            [
                {
                    "missing": ["evidence_rule", "done_check"],
                    "skill": "verify-broken",
                }
            ],
        )
        broken = result["entries"][1]
        self.assertEqual(broken["skill"], "verify-broken")
        self.assertTrue(broken["has_trigger"])
        self.assertFalse(broken["has_evidence_rule"])
        self.assertFalse(broken["has_done_check"])

    def test_missing_trigger_exit_1(self) -> None:
        self.write(
            "verify-quiet/SKILL.md", skill_text("verify-quiet", trigger=False)
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(
            result["gaps"],
            [{"missing": ["trigger"], "skill": "verify-quiet"}],
        )
        entry = result["entries"][0]
        self.assertFalse(entry["has_trigger"])
        self.assertTrue(entry["has_evidence_rule"])
        self.assertTrue(entry["has_done_check"])


class TestUsage(VerificationMapCase):
    def test_missing_root_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.tmp / "nope"))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("error", json.loads(proc.stderr))

    def test_no_root_flag_exits_2(self) -> None:
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--root", proc.stderr)

    def test_empty_root_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("no SKILL.md entries", proc.stderr)


class TestSelfTest(VerificationMapCase):
    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)
        self.assertNotIn("FAIL", proc.stdout)


if __name__ == "__main__":
    unittest.main()
