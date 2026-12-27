"""Stdlib unittest suite for omp-plugin/scripts/handoff_packet.py.

Mirrors tests/test_planning_health.py style: subprocess
([sys.executable, script, ...]) over tempfile trees, pinning exact
exit codes (0 complete / 1 incomplete packet emitted / 2 usage) and
key JSON fields.  Deterministic and isolated.
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "handoff_packet.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("handoff_packet_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import handoff_packet
else:
    handoff_packet = _load()

COMPLETE_STATE = (
    "# State\n\n"
    "## Goal\n\nShip the complete fixture handoff packet.\n\n"
    "## Completed\n\n"
    "- Built the fixture STATE.md\n"
    "- [x] Wrote the phase summary\n\n"
    "## Remaining\n\n"
    "- Wire the packet into CI\n"
    "1. Run the self-test\n\n"
    "## Decisions\n\n"
    "- Fixtures live in tempfile directories\n\n"
    "## Blockers\n\n"
    "- None known\n"
)


class HandoffPacketCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = self.tmp / "repo"
        (self.repo / ".planning").mkdir(parents=True)

    def write(self, rel: str, text: str) -> Path:
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def packet_cli(self, *extra: str) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
        proc = self.cli("--root", str(self.repo), *extra)
        payload = json.loads(proc.stdout) if proc.stdout else {}
        return proc, payload

    def write_complete(self) -> None:
        self.write(".planning/STATE.md", COMPLETE_STATE)
        self.write(".planning/phases/01-alpha/01-01-PLAN.md", "# Plan\n")
        self.write(
            ".planning/phases/01-alpha/01-SUMMARY.md",
            "# Phase 1 summary\n\n## Completed\n\n- Extra completed item from summary\n\n"
            "## Remaining\n\n- Extra remaining item from summary\n",
        )
        self.write(
            ".planning/phases/02-beta/02-01-PLAN.md",
            "# Beta plan\n\n## Completed\n\n- Beta-only item\n",
        )


class TestCompletePacket(HandoffPacketCase):
    def test_complete_state_only_exits_0(self) -> None:
        self.write(".planning/STATE.md", COMPLETE_STATE)
        proc, payload = self.packet_cli()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(payload["goal"], "Ship the complete fixture handoff packet.")
        self.assertEqual(payload["completed"], ["Built the fixture STATE.md", "Wrote the phase summary"])
        self.assertEqual(payload["remaining"], ["Wire the packet into CI", "Run the self-test"])
        self.assertEqual(payload["decisions"], ["Fixtures live in tempfile directories"])
        self.assertEqual(payload["artifacts"], [".planning/STATE.md"])
        # Extracted blocker items are content, not missing sections.
        self.assertEqual(payload["blockers"], ["None known"])

    def test_phase_flag_scopes_artifacts(self) -> None:
        self.write_complete()
        proc, payload = self.packet_cli("--phase", "1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            payload["completed"],
            ["Built the fixture STATE.md", "Wrote the phase summary", "Extra completed item from summary"],
        )
        self.assertNotIn("Beta-only item", payload["completed"])
        self.assertEqual(
            payload["artifacts"],
            [
                ".planning/STATE.md",
                ".planning/phases/01-alpha/01-01-PLAN.md",
                ".planning/phases/01-alpha/01-SUMMARY.md",
            ],
        )

    def test_no_phase_scans_all_phases(self) -> None:
        self.write_complete()
        proc, payload = self.packet_cli()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Beta-only item", payload["completed"])
        self.assertIn(".planning/phases/02-beta/02-01-PLAN.md", payload["artifacts"])

    def test_packet_keys_exact_and_deterministic(self) -> None:
        self.write_complete()
        first = self.cli("--root", str(self.repo), "--phase", "1")
        second = self.cli("--root", str(self.repo), "--phase", "1")
        self.assertEqual(first.returncode, 0)
        self.assertEqual(first.stdout, second.stdout)
        payload = json.loads(first.stdout)
        self.assertEqual(
            sorted(payload.keys()),
            ["artifacts", "blockers", "completed", "decisions", "goal", "remaining"],
        )

    def test_duplicate_items_deduped_preserving_order(self) -> None:
        self.write(".planning/STATE.md", COMPLETE_STATE)
        self.write(
            ".planning/phases/01-alpha/01-SUMMARY.md",
            "# Summary\n\n## Completed\n\n- Built the fixture STATE.md\n- Summary-only item\n",
        )
        proc, payload = self.packet_cli("--phase", "1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            payload["completed"],
            ["Built the fixture STATE.md", "Wrote the phase summary", "Summary-only item"],
        )

    def test_prose_paragraph_lines_extracted_verbatim(self) -> None:
        self.write(
            ".planning/STATE.md",
            "# State\n\n## Goal\n\nFirst goal line\nsecond goal line\n\n"
            "## Completed\n\nA plain completed sentence.\n\n"
            "## Remaining\n\nA plain remaining sentence.\n\n"
            "## Decisions\n\nDecided plainly.\n",
        )
        proc, payload = self.packet_cli()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(payload["goal"], "First goal line second goal line")
        self.assertEqual(payload["completed"], ["A plain completed sentence."])
        self.assertEqual(payload["decisions"], ["Decided plainly."])


class TestIncompletePacket(HandoffPacketCase):
    def test_missing_decisions_section_exits_1_packet_emitted(self) -> None:
        self.write(
            ".planning/STATE.md",
            "# State\n\n## Goal\n\nOnly a goal is recorded.\n\n"
            "## Completed\n\n- One completed item\n\n"
            "## Remaining\n\n- One remaining item\n",
        )
        proc, payload = self.packet_cli()
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(payload["goal"], "Only a goal is recorded.")
        self.assertEqual(payload["decisions"], [])
        self.assertEqual(payload["blockers"], ["missing section: decisions"])

    def test_missing_goal_exits_1(self) -> None:
        self.write(
            ".planning/STATE.md",
            "# State\n\n## Completed\n\n- Done thing\n\n## Remaining\n\n- Left thing\n\n## Decisions\n\n- Chose X\n",
        )
        proc, payload = self.packet_cli()
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(payload["goal"], "")
        self.assertEqual(payload["blockers"], ["missing section: goal"])

    def test_missing_state_and_phases_all_sections_missing(self) -> None:
        proc, payload = self.packet_cli()
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(payload["goal"], "")
        self.assertEqual(payload["completed"], [])
        self.assertEqual(payload["remaining"], [])
        self.assertEqual(payload["decisions"], [])
        self.assertEqual(payload["artifacts"], [])
        self.assertEqual(
            payload["blockers"],
            [
                "missing section: goal",
                "missing section: completed",
                "missing section: remaining",
                "missing section: decisions",
                "missing section: artifacts",
            ],
        )

    def test_missing_phase_directory_blocker(self) -> None:
        self.write(".planning/STATE.md", COMPLETE_STATE)
        proc, payload = self.packet_cli("--phase", "9")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("missing phase directory: phase 9", payload["blockers"])
        self.assertEqual(payload["goal"], "Ship the complete fixture handoff packet.")

    def test_nothing_invented_for_absent_sections(self) -> None:
        self.write(".planning/STATE.md", "# State\n\n## Goal\n\nJust a goal.\n")
        proc, payload = self.packet_cli()
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(payload["completed"], [])
        self.assertEqual(payload["remaining"], [])
        self.assertEqual(payload["decisions"], [])


class TestUsageAndParsers(HandoffPacketCase):
    def test_missing_root_exits_2(self) -> None:
        proc = self.cli("--root", str(self.tmp / "absent"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_conflicting_roots_are_an_error(self) -> None:
        repo = str(self.repo)
        for args in ((repo, "--root", repo), (repo, "--repo", repo), ("--root", repo, "--repo", repo)):
            with self.subTest(args=args[::2]):
                proc = self.cli(*args)
                self.assertEqual(proc.returncode, 2, proc.stdout)
                self.assertIn("not allowed with", proc.stderr)

    def test_phase_zero_exits_2(self) -> None:
        self.write(".planning/STATE.md", COMPLETE_STATE)
        proc = self.cli("--root", str(self.repo), "--phase", "0")
        self.assertEqual(proc.returncode, 2)

    def test_phase_non_integer_exits_2(self) -> None:
        proc = self.cli("--root", str(self.repo), "--phase", "alpha")
        self.assertEqual(proc.returncode, 2)

    def test_help_exits_0(self) -> None:
        proc = self.cli("--help")
        self.assertEqual(proc.returncode, 0)

    def test_extract_sections_classifies_headings(self) -> None:
        sections = handoff_packet.extract_sections(
            "## Current Goal\n\nDo it.\n\n## Decisions made\n\n- Chose A\n\n"
            "## Blocked on\n\n- Waiting\n\n## Random\n\n- Ignored\n"
        )
        self.assertEqual(sections["goal"], ["Do it."])
        self.assertEqual(sections["decisions"], ["Chose A"])
        self.assertEqual(sections["blockers"], ["Waiting"])
        self.assertEqual(sections["completed"], [])

    def test_self_test_exits_0(self) -> None:
        self.assertEqual(handoff_packet._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
