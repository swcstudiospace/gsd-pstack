"""Stdlib unittest suite for the Core programme frontier consumer (Substrate 40 Phase 6, C3).

Covers omp-plugin/scripts/substrate_programme.py: the flag, the programme binding, the estate summary mapping, and degraded answers. A fake client answers programme_frontier; no socket is opened.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"
spec = importlib.util.spec_from_file_location("substrate_programme", SCRIPTS / "substrate_programme.py")
assert spec is not None and spec.loader is not None
sp = importlib.util.module_from_spec(spec)
sys.modules["substrate_programme"] = sp
spec.loader.exec_module(sp)
sc = sp.substrate_client

REPLY = {
    "counts": {"members": 3, "landed": 1, "frontier_nodes": 2, "blocked_nodes": 1},
    "landed_members": ["g2"],
    "waiting": [{"graph_id": "g1", "waiting_on": ["g3"]}],
    "hidden": 2,
}
ON = {"GSD_SUBSTRATE_PROGRAMME": "on", "GSD_SUBSTRATE_PROGRAMME_ID": "p1"}


class FakeClient:
    def __init__(self, ok: bool = True, reply: object = None) -> None:
        self.ok = ok
        self.reply = reply
        self.calls: list[tuple[str, Any]] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append((tool, arguments))
        return sc.Answer(self.ok, self.reply if self.ok else None, not self.ok, None if self.ok else "transport error")


class Programme(unittest.TestCase):
    def test_flag_off_makes_no_call(self) -> None:
        client = FakeClient(reply=REPLY)
        self.assertIsNone(sp.check_seam("pre-discuss", environ={}, client=client))
        self.assertEqual(client.calls, [])

    def test_unbound_without_a_programme(self) -> None:
        client = FakeClient(reply=REPLY)
        self.assertEqual(
            sp.check_seam("pre-discuss", environ={"GSD_SUBSTRATE_PROGRAMME": "on"}, client=client)["status"], "unbound"
        )
        self.assertEqual(client.calls, [])

    def test_the_summary_is_carried(self) -> None:
        verdict = sp.check_seam("pre-discuss", environ=dict(ON), client=FakeClient(reply=REPLY))
        self.assertEqual(
            (
                verdict["status"],
                verdict["members"],
                verdict["landed"],
                verdict["frontier_nodes"],
                verdict["blocked_nodes"],
                verdict["hidden"],
            ),
            ("ok", 3, 1, 2, 1, 2),
        )
        self.assertEqual(verdict["waiting"], [{"graph_id": "g1", "waiting_on": ["g3"]}])

    def test_a_degraded_answer_is_unavailable(self) -> None:
        self.assertEqual(
            sp.check_seam("pre-discuss", environ=dict(ON), client=FakeClient(ok=False))["status"], "unavailable"
        )


if __name__ == "__main__":
    unittest.main()
