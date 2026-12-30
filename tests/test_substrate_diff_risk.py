"""Stdlib unittest suite for the Core diff-risk consumer (Substrate 40 Phase 6, C2d).

Covers omp-plugin/scripts/substrate_diff_risk.py: the flag, changed-file discovery over a real temporary git repo (tracked edits and untracked files), the advice summary, recording payloads, and degraded answers. A fake client answers the degrade() calls; no socket is opened.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"
if TYPE_CHECKING:
    import substrate_client as sc
    import substrate_diff_risk as dr
else:
    spec = importlib.util.spec_from_file_location("substrate_diff_risk", SCRIPTS / "substrate_diff_risk.py")
    dr = importlib.util.module_from_spec(spec)
    sys.modules["substrate_diff_risk"] = dr
    spec.loader.exec_module(dr)
    sc = dr.substrate_client


def setUpModule() -> None:
    # The developer's global and system git config (signing, hooks, ignores) must not reach the fixtures.
    isolated = mock.patch.dict(
        os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "XDG_CONFIG_HOME": os.devnull}
    )
    isolated.start()
    unittest.addModuleCleanup(isolated.stop)


ON = {"GSD_SUBSTRATE_DIFF_RISK": "on"}
FILES = [{"path": "docs/a.md", "additions": 3, "deletions": 1}]


class FakeClient:
    def __init__(self, answers: dict[str, sc.Answer]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, dict[str, Any] | None]] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> sc.Answer:
        self.calls.append((tool, arguments))
        return self.answers[tool]


def ok(reply: object) -> sc.Answer:
    return sc.Answer(True, reply, False, None)


def down(reason: str = "tool-disabled") -> sc.Answer:
    return sc.Answer(False, None, True, reason)


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True)


class ChangedFiles(unittest.TestCase):
    def test_tracked_edits_and_untracked_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            git(root, "init", "-q")
            git(root, "config", "user.email", "t@example.test")
            git(root, "config", "user.name", "t")
            (root / "a.py").write_text("one\n")
            git(root, "add", "a.py")
            git(root, "commit", "-qm", "init")
            (root / "a.py").write_text("one\ntwo\nthree\n")
            (root / "b.py").write_text("x\ny\n")
            got = {row["path"]: row for row in dr.changed_files(root)}
            self.assertEqual(got["a.py"], {"path": "a.py", "additions": 2, "deletions": 0})
            self.assertEqual(got["b.py"], {"path": "b.py", "additions": 2, "deletions": 0})

    def test_non_ascii_spaced_and_renamed_paths_are_verbatim(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            git(root, "init", "-q")
            git(root, "config", "user.email", "t@example.test")
            git(root, "config", "user.name", "t")
            (root / "old name.py").write_text("one\ntwo\n")
            (root / "é.py").write_text("one\n")
            git(root, "add", "-A")
            git(root, "commit", "-qm", "init")
            git(root, "mv", "old name.py", "new name.py")
            (root / "é.py").write_text("one\ntwo\n")
            (root / "ü new.py").write_text("x\n")
            got = {row["path"]: row["additions"] for row in dr.changed_files(root)}
            self.assertEqual(got, {"new name.py": 0, "é.py": 1, "ü new.py": 1})

    def test_names_differing_only_in_undecodable_bytes_are_counted_separately(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            git(root, "init", "-q")
            (root / os.fsdecode(b"a\xfe.py")).write_text("x\n")
            (root / os.fsdecode(b"a\xff.py")).write_text("1\n2\n3\n")
            got = [(row["path"], row["additions"]) for row in dr.changed_files(root)]
            self.assertEqual(got, [("a\\xfe.py", 1), ("a\\xff.py", 3)])

    def test_a_clean_tree_has_no_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            git(root, "init", "-q")
            git(root, "config", "user.email", "t@example.test")
            git(root, "config", "user.name", "t")
            (root / "a.py").write_text("one\n")
            git(root, "add", "a.py")
            git(root, "commit", "-qm", "init")
            self.assertEqual(dr.changed_files(root), [])


class Advice(unittest.TestCase):
    def test_flag_off_makes_no_call(self) -> None:
        client = FakeClient({"diff_risk": ok({})})
        self.assertIsNone(dr.advice_seam("post-execute", Path("."), "core-phase-1", environ={}, client=client))
        self.assertEqual(client.calls, [])

    def test_the_advice_is_summarised(self) -> None:
        client = FakeClient(
            {
                "diff_risk": ok(
                    {
                        "strictness": "strict",
                        "basis": "exact",
                        "exact": {"samples": 10, "rate": 0.7},
                        "baseline": {"samples": 50, "rate": 0.18},
                    }
                )
            }
        )
        got = dr.advise(client, FILES)
        self.assertEqual((got["status"], got["strictness"], got["basis"]), ("ok", "strict", "exact"))
        self.assertEqual(client.calls, [("diff_risk", {"files": FILES, "gate": "phase-audit"})])

    def test_a_degraded_answer_is_unavailable(self) -> None:
        self.assertEqual(dr.advise(FakeClient({"diff_risk": down()}), FILES)["status"], "unavailable")

    def test_unconfigured_client_degrades_without_network(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            git(root, "init", "-q")
            git(root, "config", "user.email", "t@example.test")
            git(root, "config", "user.name", "t")
            (root / "a.md").write_text("x\n")
            git(root, "add", "a.md")
            git(root, "commit", "-qm", "init")
            (root / "a.md").write_text("x\ny\n")
            advice = dr.advice_seam("post-execute", root, "core-phase-1", environ=dict(ON))
            assert advice is not None
            self.assertEqual(advice["status"], "unavailable")


class Recording(unittest.TestCase):
    def test_flag_off_records_nothing(self) -> None:
        client = FakeClient({"diff_risk_record": ok({})})
        self.assertIsNone(dr.record_seam("phase-audit", "pass", Path("."), "core-phase-1", environ={}, client=client))
        self.assertEqual(client.calls, [])

    def test_the_payload_carries_ref_gate_outcome_and_files(self) -> None:
        client = FakeClient({"diff_risk_record": ok({"shape": "xs|1|docs-only", "deduplicated": False})})
        got = dr.record(client, FILES, "core-phase-7", "fail", {**ON, "GSD_SUBSTRATE_REPO": "owner/a"})
        self.assertEqual((got["status"], got["shape"]), ("recorded", "xs|1|docs-only"))
        self.assertEqual(
            client.calls[0][1],
            {"ref": "core-phase-7", "gate": "phase-audit", "outcome": "fail", "files": FILES, "repo": "owner/a"},
        )

    def test_a_refused_recording_is_reported_not_raised(self) -> None:
        got = dr.record(FakeClient({"diff_risk_record": down()}), FILES, "core-phase-7", "pass", ON)
        self.assertEqual((got["status"], got["reason"]), ("unavailable", "tool-disabled"))


if __name__ == "__main__":
    unittest.main()
