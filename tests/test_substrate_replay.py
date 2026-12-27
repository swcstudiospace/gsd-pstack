"""Stdlib unittest suite for the Core replay digest consumer (Substrate 40 Phase 6, C2c).

Covers omp-plugin/scripts/substrate_replay.py: the flag and graph binding, the pure compare rules (baseline, match, advanced, drift at the same step count, drift on shrink), the seam behaviour over a temporary baseline store, and degraded answers. A fake client answers loop_replay; no socket is opened.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"
spec = importlib.util.spec_from_file_location("substrate_replay", SCRIPTS / "substrate_replay.py")
assert spec is not None and spec.loader is not None
sr = importlib.util.module_from_spec(spec)
sys.modules["substrate_replay"] = sr
spec.loader.exec_module(sr)
sc = sr.substrate_client

ON = {"GSD_SUBSTRATE_REPLAY": "on", "GSD_SUBSTRATE_GRAPH_ID": "ut-1"}


class FakeClient:
    def __init__(self, reply: object = None, ok: bool = True) -> None:
        self.reply = reply
        self.ok = ok
        self.calls: list[tuple[str, Any]] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append((tool, arguments))
        if self.ok:
            return sc.Answer(True, self.reply, False, None)
        return sc.Answer(False, None, True, "transport error")


def reply(digest: str = "d1", total: int = 5, clean: bool = True, findings: int = 0) -> dict[str, Any]:
    return {
        "digest": digest,
        "total_steps": total,
        "clean": clean,
        "findings": [{}] * findings,
        "steps": [],
        "next_seq": None,
    }


class Compare(unittest.TestCase):
    def test_rules(self) -> None:
        self.assertEqual(sr.compare(None, "d1", 5), ("baseline", {"digest": "d1", "total_steps": 5}))
        self.assertEqual(sr.compare({"digest": "d1", "total_steps": 5}, "d1", 5)[0], "match")
        self.assertEqual(
            sr.compare({"digest": "d1", "total_steps": 5}, "d2", 9), ("advanced", {"digest": "d2", "total_steps": 9})
        )
        self.assertEqual(
            sr.compare({"digest": "d1", "total_steps": 5}, "d2", 5), ("drift", {"digest": "d1", "total_steps": 5})
        )
        self.assertEqual(sr.compare({"digest": "d1", "total_steps": 5}, "d2", 3)[0], "drift")


class Seam(unittest.TestCase):
    def test_flag_off_makes_no_call_and_touches_no_store(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = FakeClient(reply())
            self.assertIsNone(sr.audit_seam("phase-audit", Path(tmp), environ={}, client=client))
            self.assertEqual(client.calls, [])
            self.assertFalse((Path(tmp) / ".gsd" / "substrate-replay.json").exists())

    def test_unbound_makes_no_call(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = FakeClient(reply())
            verdict = sr.audit_seam("phase-audit", Path(tmp), environ={"GSD_SUBSTRATE_REPLAY": "on"}, client=client)
            self.assertEqual(verdict["status"], "unbound")
            self.assertEqual(client.calls, [])

    def test_baseline_then_match_then_advanced_then_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = sr.audit_seam("phase-audit", root, environ=dict(ON), client=FakeClient(reply("d1", 5)))
            self.assertEqual(first["status"], "baseline")
            again = sr.audit_seam("phase-audit", root, environ=dict(ON), client=FakeClient(reply("d1", 5)))
            self.assertEqual(again["status"], "match")
            moved = sr.audit_seam("phase-audit", root, environ=dict(ON), client=FakeClient(reply("d2", 9)))
            self.assertEqual(moved["status"], "advanced")
            drifted = sr.audit_seam("phase-audit", root, environ=dict(ON), client=FakeClient(reply("d3", 9)))
            self.assertEqual(drifted["status"], "drift")
            stored = json.loads((root / ".gsd" / "substrate-replay.json").read_text(encoding="utf-8"))
            self.assertEqual(stored, {"ut-1": {"digest": "d2", "total_steps": 9}})

    def test_cleanliness_and_findings_are_carried(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            verdict = sr.audit_seam(
                "phase-audit", Path(tmp), environ=dict(ON), client=FakeClient(reply("d1", 5, clean=False, findings=2))
            )
            self.assertEqual((verdict["clean"], verdict["findings"]), (False, 2))

    def test_a_degraded_answer_is_unavailable_and_stores_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            verdict = sr.audit_seam("phase-audit", root, environ=dict(ON), client=FakeClient(ok=False))
            self.assertEqual(verdict["status"], "unavailable")
            self.assertFalse((root / ".gsd" / "substrate-replay.json").exists())

    def test_a_reply_without_a_digest_is_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            verdict = sr.audit_seam("phase-audit", Path(tmp), environ=dict(ON), client=FakeClient({"total_steps": 3}))
            self.assertEqual(verdict["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
