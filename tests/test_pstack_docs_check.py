"""Stdlib unittest suite for omp-plugin/scripts/pstack_docs_check.py.

Subprocess pattern (mirrors tests/test_planning_stats.py): every test
runs the script via ``[sys.executable, script, ...]`` against
tempfile fixtures, pinning exact exit codes (0/1/2), finding ids and
key JSON fields. No network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_pstack_docs_check
  or: python3 -m unittest discover -s tests -p 'test_pstack_docs_check.py'
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "pstack_docs_check.py"

CLEAN_README = (
    "# Pstack\n\n"
    "The 4 skills ship here, with the model `claude-opus-4-1`.\n\n"
    "- [alpha](./skills/alpha/SKILL.md)\n"
    "- [principle-one](./skills/principle-one/SKILL.md)\n"
    "- [poteto-mode](./skills/poteto-mode/SKILL.md)\n"
    "- [setup-pstack](./skills/setup-pstack/SKILL.md)\n"
    "- [playbook](./skills/poteto-mode/playbooks/one.md)\n"
    "- [bot](./agents/bot.md)\n\n"
    "See the [guide](docs/guide/guide.md#start-here) "
    "and run /alpha or /loop.\n"
)
CLEAN_GUIDE = (
    "# Guide\n\n"
    "## Start here\n\n"
    "Run /alpha and /team-skill, then call "
    "subagent_type: \"bot\".\n\n"
    "All 1 agents ship.\n"
)


class PstackDocsCheckCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "plugins"

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def append(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.write_text(
            path.read_text(encoding="utf-8") + text, encoding="utf-8"
        )

    def write_clean_tree(self) -> None:
        base = "pstack/"
        self.write(base + "README.md", CLEAN_README)
        self.write(base + "docs/guide/guide.md", CLEAN_GUIDE)
        self.write(base + "skills/alpha/SKILL.md", "# Alpha\n")
        self.write(base + "skills/principle-one/SKILL.md", "# Principle\n")
        self.write(base + "skills/poteto-mode/SKILL.md", "# Poteto\n")
        self.write(
            base + "skills/poteto-mode/playbooks/one.md", "# Playbook\n"
        )
        self.write(
            base + "skills/setup-pstack/SKILL.md",
            "# Setup\n\nDefault model: claude-opus-4-1.\n",
        )
        self.write(base + "agents/bot.md", "# Bot\n")
        self.write(
            "cursor-team-kit/skills/team-skill/SKILL.md", "# Team\n"
        )

    def run_cli(self, *args: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False, **kwargs,
        )

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(proc.stdout)
        return data

    def assert_finding_shape(self, result: dict[str, Any]) -> None:
        self.assertEqual(set(result), {"counts", "findings"})
        recount: dict[str, int] = {}
        for finding in result["findings"]:
            self.assertEqual(set(finding), {"detail", "id", "path"})
            recount[finding["id"]] = recount.get(finding["id"], 0) + 1
        self.assertEqual(result["counts"], {"by_id": recount})

    def ids(self, proc: subprocess.CompletedProcess[str]) -> set[str]:
        self.assertEqual(proc.returncode, 1, proc.stderr)
        result = self.payload(proc)
        self.assert_finding_shape(result)
        return {f["id"] for f in result["findings"]}

    def joined(self, proc: subprocess.CompletedProcess[str]) -> str:
        return json.dumps(self.payload(proc)["findings"])

class TestCleanTree(PstackDocsCheckCase):
    def test_clean_plugins_root_has_no_findings(self) -> None:
        self.write_clean_tree()
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["counts"], {"by_id": {}})

    def test_clean_pstack_dir_itself_accepted_as_root(self) -> None:
        self.write_clean_tree()
        proc = self.run_cli("--root", str(self.root / "pstack"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.payload(proc)["findings"], [])

    def test_output_is_deterministic_across_runs(self) -> None:
        self.write_clean_tree()
        first = self.run_cli("--root", str(self.root))
        second = self.run_cli("--root", str(self.root))
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout)


class TestFindings(PstackDocsCheckCase):
    def test_dangling_link_is_named(self) -> None:
        self.write_clean_tree()
        self.append(
            "pstack/docs/guide/guide.md",
            "\n[ghost](./skills/ghost/SKILL.md)\n",
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertIn("dangling_link", self.ids(proc))
        self.assertIn("./skills/ghost/SKILL.md", self.joined(proc))

    def test_dangling_anchor_is_named(self) -> None:
        self.write_clean_tree()
        self.append(
            "pstack/README.md",
            "\n[x](docs/guide/guide.md#no-such-heading)\n",
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertIn("dangling_anchor", self.ids(proc))
        self.assertIn("no-such-heading", self.joined(proc))

    def test_unknown_slash_command(self) -> None:
        self.write_clean_tree()
        self.append(
            "pstack/docs/guide/guide.md", "\nRun /ghost-command now.\n"
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertIn("unknown_slash_command", self.ids(proc))
        self.assertIn("ghost-command", self.joined(proc))

    def test_renamed_slash_command(self) -> None:
        self.write_clean_tree()
        self.append("pstack/docs/guide/guide.md", "\nRun /babysit.\n")
        proc = self.run_cli("--root", str(self.root))
        self.assertIn("renamed_slash_command", self.ids(proc))
        self.assertIn("autopilot", self.joined(proc))

    def test_count_claim_mismatch(self) -> None:
        self.write_clean_tree()
        self.append(
            "pstack/README.md", "\nThe 99 skills are claimed.\n"
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertIn("count_claim_mismatch", self.ids(proc))
        self.assertIn("99 skills", self.joined(proc))

    def test_unknown_agent_and_model(self) -> None:
        self.write_clean_tree()
        self.append(
            "pstack/docs/guide/guide.md",
            "\nCall subagent_type: \"ghost\".\n",
        )
        self.append("pstack/README.md", "\nUses `claude-grok-9`.\n")
        proc = self.run_cli("--root", str(self.root))
        found = self.ids(proc)
        self.assertIn("unknown_agent", found)
        self.assertIn("unknown_model", found)

class TestInventory(PstackDocsCheckCase):
    def test_unlisted_skill_is_a_finding(self) -> None:
        self.write_clean_tree()
        self.write("pstack/skills/gamma/SKILL.md", "# Gamma\n")
        proc = self.run_cli("--root", str(self.root))
        self.assertIn("skill_not_in_readme", self.ids(proc))
        self.assertIn("gamma", self.joined(proc))

    def test_unlisted_playbook_is_a_finding(self) -> None:
        self.write_clean_tree()
        self.write(
            "pstack/skills/poteto-mode/playbooks/two.md", "# Two\n"
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertIn("playbook_not_in_readme", self.ids(proc))
        self.assertIn("two", self.joined(proc))

    def test_unlinked_agent_is_a_finding(self) -> None:
        self.write_clean_tree()
        self.write("pstack/agents/extra.md", "# Extra\n")
        proc = self.run_cli("--root", str(self.root))
        self.assertIn("agent_not_in_readme", self.ids(proc))
        self.assertIn("extra", self.joined(proc))

    def test_missing_setup_skill_is_a_finding(self) -> None:
        self.write_clean_tree()
        (self.root / "pstack/skills/setup-pstack/SKILL.md").unlink()
        proc = self.run_cli("--root", str(self.root))
        self.assertIn("missing_setup_skill", self.ids(proc))

    def test_uppercase_md_suffix_counts_as_doc(self) -> None:
        # Same-case suffix handling: name.lower() against ".md", so a
        # guide page named extra.MD is scanned like extra.md.
        self.write_clean_tree()
        self.write(
            "pstack/docs/guide/extra.MD", "Run /ghost-command.\n"
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertIn("unknown_slash_command", self.ids(proc))
        self.assertIn("docs/guide/extra.MD", self.joined(proc))


class TestUsage(PstackDocsCheckCase):
    def test_no_root_argument_exits_2(self) -> None:
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_missing_root_dir_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.tmp / "nope"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_root_that_is_a_file_exits_2(self) -> None:
        self.write_clean_tree()
        proc = self.run_cli(
            "--root", str(self.root / "pstack" / "README.md")
        )
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")


class TestSelfTest(PstackDocsCheckCase):
    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)
        self.assertNotIn("FAIL ", proc.stdout)


if __name__ == "__main__":
    unittest.main()
