"""Stdlib unittest suite for the Core phase-entry consumer (Substrate 40 Phase 6, C2b).

Covers omp-plugin/scripts/substrate_phase_entry.py: the flag, the graph and node binding, the brief summary (counts, median cost, top failure pattern), a degraded answer, and the unconfigured client. No socket is opened: a fake client answers phase_entry.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from collections.abc import Mapping
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"
spec = importlib.util.spec_from_file_location("substrate_phase_entry", SCRIPTS / "substrate_phase_entry.py")
assert spec is not None and spec.loader is not None
pe = importlib.util.module_from_spec(spec)
sys.modules["substrate_phase_entry"] = pe
spec.loader.exec_module(pe)
sc = pe.substrate_client

BRIEF = {
    "similar": [{}, {}],
    "worked": [{}],
    "failed": [{}],
    "cost": {"median_usd": 0.2},
    "failures": {"risk": "medium", "hits": [{"pattern": "abc", "count": 3, "remedies": ["raise the heartbeat"]}]},
}
ON = {"GSD_SUBSTRATE_PHASE_ENTRY": "on", "GSD_SUBSTRATE_GRAPH_ID": "ut-1", "GSD_SUBSTRATE_NODE_ID": "ut-1/execute"}


class FakeClient:
    def __init__(self, answer: object) -> None:
        self.answer = answer
        self.calls: list[tuple[str, object]] = []

    def degrade(self, tool: str, arguments: Mapping[str, object] | None = None) -> object:
        self.calls.append((tool, arguments))
        return self.answer


def ok(reply: object = BRIEF) -> object:
    return sc.Answer(True, reply, False, None)


class Settings(unittest.TestCase):
    def test_only_on_enables(self) -> None:
        self.assertTrue(pe.enabled({"GSD_SUBSTRATE_PHASE_ENTRY": " On "}))
        for value in ("1", "true", "", "off"):
            self.assertFalse(pe.enabled({"GSD_SUBSTRATE_PHASE_ENTRY": value}))

    def test_blank_bindings_are_none(self) -> None:
        self.assertIsNone(pe.graph_id({"GSD_SUBSTRATE_GRAPH_ID": "  "}))
        self.assertIsNone(pe.node_id({}))
        self.assertEqual(pe.node_id({"GSD_SUBSTRATE_NODE_ID": " ut-1/execute "}), "ut-1/execute")


class Briefs(unittest.TestCase):
    def test_flag_off_makes_no_call(self) -> None:
        client = FakeClient(ok())
        self.assertIsNone(
            pe.check_seam(
                "pre-discuss", {"GSD_SUBSTRATE_GRAPH_ID": "ut-1", "GSD_SUBSTRATE_NODE_ID": "ut-1/execute"}, client
            )
        )
        self.assertEqual(client.calls, [])

    def test_unbound_makes_no_call(self) -> None:
        client = FakeClient(ok())
        self.assertEqual(
            pe.check_seam("pre-discuss", {"GSD_SUBSTRATE_PHASE_ENTRY": "on", "GSD_SUBSTRATE_GRAPH_ID": "ut-1"}, client)[
                "status"
            ],
            "unbound",
        )
        self.assertEqual(client.calls, [])

    def test_the_brief_is_summarised(self) -> None:
        client = FakeClient(ok())
        verdict = pe.check_seam("pre-discuss", ON, client)
        self.assertEqual(
            (
                verdict["status"],
                verdict["similar"],
                verdict["worked"],
                verdict["failed"],
                verdict["median_usd"],
                verdict["risk"],
            ),
            ("ok", 2, 1, 1, 0.2, "medium"),
        )
        self.assertEqual(verdict["top_failure"], {"pattern": "abc", "count": 3, "remedies": ["raise the heartbeat"]})
        self.assertEqual(client.calls, [("phase_entry", {"graph_id": "ut-1", "node_id": "ut-1/execute"})])

    def test_no_failures_section_means_no_top_failure(self) -> None:
        reply: dict[str, object] = {"similar": [], "worked": [], "failed": [], "cost": None, "failures": None}
        verdict = pe.check_seam("post-plan", ON, FakeClient(ok(reply)))
        self.assertEqual(
            (verdict["status"], verdict["median_usd"], verdict["risk"], verdict["top_failure"]),
            ("ok", None, None, None),
        )

    def test_a_degraded_answer_is_unavailable(self) -> None:
        verdict = pe.check_seam("post-plan", ON, FakeClient(sc.Answer(False, None, True, "tool-disabled")))
        self.assertEqual((verdict["status"], verdict["reason"]), ("unavailable", "tool-disabled"))

    def test_unconfigured_client_degrades_without_network(self) -> None:
        self.assertEqual(pe.check_seam("post-plan", dict(ON))["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
