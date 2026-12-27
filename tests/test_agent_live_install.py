"""Stdlib unittest suite for the agent hook installer (omp-plugin/scripts/agent_live_install.py).

Every run uses a temporary HOME, so no real agent settings are read or written.

Run: python3 -m unittest discover -s tests
"""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts" / "agent_live_install.py"


class AgentLiveInstallTest(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home)
        self.claude = self.home / ".claude" / "settings.json"
        self.claude.parent.mkdir()
        self.existing = {
            "env": {"KEEP": "private-value"},
            "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "other stop"}]}]},
        }
        self.claude.write_text(json.dumps(self.existing))
        self.claude.chmod(0o640)

    def run_install(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            env={"HOME": str(self.home), "PATH": os.environ["PATH"]},
            capture_output=True,
            text=True,
            timeout=60,
        )

    def commands(self, path: Path) -> dict[str, list[str]]:
        hooks = json.loads(path.read_text())["hooks"]
        return {
            name: [hook["command"] for group in groups for hook in group["hooks"]] for name, groups in hooks.items()
        }

    def test_without_write_nothing_changes(self) -> None:
        before = self.claude.read_text()

        done = self.run_install("claude-code", "codex", "omp")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("would add hooks", done.stdout)
        self.assertEqual(self.claude.read_text(), before)
        self.assertFalse((self.home / ".codex").exists())
        self.assertFalse((self.home / ".omp").exists())

    def test_write_adds_hooks_keeps_the_rest_and_is_idempotent(self) -> None:
        self.assertEqual(self.run_install("--write").returncode, 0)
        first = self.claude.read_text()

        again = self.run_install("--write")

        self.assertEqual(self.claude.read_text(), first)
        self.assertIn("claude-code: already set up", again.stdout)
        self.assertNotIn("private-value", again.stdout)
        settings = json.loads(first)
        self.assertEqual(settings["env"], self.existing["env"])
        commands = self.commands(self.claude)
        self.assertEqual(commands["Stop"][0], "other stop")
        self.assertTrue(commands["Stop"][1].endswith("agent_live.py claude-code stop"), commands)
        codex = self.commands(self.home / ".codex" / "hooks.json")
        self.assertTrue(codex["Stop"][0].endswith("agent_live.py codex stop"), codex)
        self.assertEqual(sorted(commands), ["PostToolUse", "SessionEnd", "SessionStart", "Stop", "UserPromptSubmit"])
        self.assertTrue(commands["SessionStart"][0].endswith("agent_live.py claude-code start"), commands)
        self.assertNotIn("SessionEnd", self.commands(self.home / ".codex" / "hooks.json"))
        self.assertEqual(stat.S_IMODE(self.claude.stat().st_mode), 0o640)
        self.assertEqual(
            json.loads((self.claude.parent / "settings.json.substrate-live-backup").read_text()), self.existing
        )
        extension = (self.home / ".omp" / "agent" / "extensions" / "substrate-live.ts").read_text()
        self.assertNotIn("__AGENT_LIVE_SCRIPT__", extension)
        self.assertIn(str(SCRIPT.parent / "agent_live.py"), extension)

    def test_a_moved_checkout_replaces_the_old_hook(self) -> None:
        stale = {"type": "command", "command": "python3 /old/agent_live.py claude-code turn"}
        self.claude.write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [stale]}]}}))

        self.assertEqual(self.run_install("--write", "claude-code").returncode, 0)

        turns = self.commands(self.claude)["UserPromptSubmit"]
        self.assertEqual(len(turns), 1)
        self.assertNotIn("/old/", turns[0])

    def test_remove_takes_out_only_what_was_added(self) -> None:
        self.run_install("--write")

        done = self.run_install("--remove")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(self.claude.read_text()), self.existing)
        self.assertFalse((self.home / ".omp" / "agent" / "extensions" / "substrate-live.ts").exists())

    def test_files_it_cannot_safely_edit_are_left_alone(self) -> None:
        self.claude.write_text("{not json")
        foreign = self.home / ".omp" / "agent" / "extensions" / "substrate-live.ts"
        foreign.parent.mkdir(parents=True)
        foreign.write_text("// someone else's extension\n")
        real = self.home / "real-hooks.json"
        real.write_text("{}")
        (self.home / ".codex").mkdir()
        (self.home / ".codex" / "hooks.json").symlink_to(real)

        done = self.run_install("--write")

        self.assertEqual(done.returncode, 1)
        self.assertEqual(self.claude.read_text(), "{not json")
        self.assertEqual(foreign.read_text(), "// someone else's extension\n")
        self.assertEqual(real.read_text(), "{}")

    def test_an_unknown_surface_or_flag_is_a_usage_error(self) -> None:
        for args in (["muse"], ["--force"], ["--write", "--remove"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_install(*args).returncode, 2)


if __name__ == "__main__":
    unittest.main()
