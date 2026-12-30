"""Stdlib unittest suite for the Core precedent consult/apply/mirror module (Substrate 40 Phase 6, C2f).

Covers omp-plugin/scripts/substrate_precedent.py: the mode flag, the query mapping, decide() outcomes (off/binding/advisory/none/unavailable), the application record payloads, apply_option mapping, and the HTIL mirror payloads. Fake clients answer the degrade() calls; no socket is opened.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"
spec = importlib.util.spec_from_file_location("substrate_precedent", SCRIPTS / "substrate_precedent.py")
assert spec is not None and spec.loader is not None
sp = importlib.util.module_from_spec(spec)
sys.modules["substrate_precedent"] = sp
spec.loader.exec_module(sp)
if TYPE_CHECKING:
    import substrate_client as sc
else:
    sc = sp.substrate_client

QUESTION = {
    "scope": "phase:83",
    "statement": "Ship it?",
    "context": "because",
    "blocking": True,
    "options": [
        {"key": "ship", "label": "Ship", "consequence": "go"},
        {"key": "hold", "label": "Hold", "consequence": "wait"},
    ],
}
MATCH = {
    "kind": "exact",
    "confidence": "binding",
    "top_answer": "Ship",
    "count": 3,
    "agreement": 1,
    "latest_at": "2026-12-01T00:00:00Z",
    "rulings": [{"question_id": "q1", "answer": "Ship", "answered_by": "op", "answered_at": "2026-12-01T00:00:00Z"}],
}
BINDING = {"recommendation": "answer-from-precedent", "matches": [MATCH], "best": MATCH}
ADVISORY = {
    "recommendation": "ask",
    "matches": [{**MATCH, "kind": "similar", "confidence": "advisory", "count": 1}],
    "best": None,
}
ON = {"GSD_SUBSTRATE_PRECEDENT": "advise", "GSD_SUBSTRATE_GRAPH_ID": "ut-1"}


class FakeClient:
    def __init__(self, answers: Mapping[str, object] | None = None, ok: bool = True) -> None:
        self.answers = answers or {}
        self.ok = ok
        self.calls: list[tuple[str, Any]] = []

    def degrade(self, tool: str, arguments: object = None) -> "sc.Answer":
        self.calls.append((tool, arguments))
        if not self.ok:
            return sc.Answer(False, None, True, "tool-disabled")
        return sc.Answer(True, self.answers.get(tool, {"ok": True}), False, None)


class Mode(unittest.TestCase):
    def test_only_advise_or_apply_enable(self) -> None:
        self.assertEqual(sp.mode({"GSD_SUBSTRATE_PRECEDENT": " Advise "}), "advise")
        self.assertEqual(sp.mode({"GSD_SUBSTRATE_PRECEDENT": "apply"}), "apply")
        for value in ("on", "1", "", "off"):
            self.assertEqual(sp.mode({"GSD_SUBSTRATE_PRECEDENT": value}), "off")


class Decide(unittest.TestCase):
    def test_the_query_maps_scope_statement_and_labels(self) -> None:
        self.assertEqual(
            sp.query_for(QUESTION),
            {"question": "Ship it?", "header": "phase:83", "options": [{"label": "Ship"}, {"label": "Hold"}]},
        )

    def test_off_makes_no_call(self) -> None:
        client = FakeClient({"gate_precedent": BINDING})
        self.assertEqual(
            sp.decide(QUESTION, environ={}, client=client), {"mode": "off", "suffix": None, "decision": None}
        )
        self.assertEqual(client.calls, [])

    def test_a_binding_decision_carries_its_summary(self) -> None:
        got = sp.decide(QUESTION, environ=dict(ON), client=FakeClient({"gate_precedent": BINDING}))
        self.assertEqual(got["decision"]["status"], "binding")
        self.assertIn("binding", got["suffix"])
        self.assertIn("'Ship'", got["suffix"])

    def test_an_advisory_decision_summarises_as_advisory(self) -> None:
        got = sp.decide(QUESTION, environ=dict(ON), client=FakeClient({"gate_precedent": ADVISORY}))
        self.assertEqual(got["decision"]["status"], "advisory")
        self.assertIn("advisory", got["suffix"])

    def test_no_match_and_degraded_decide_nothing(self) -> None:
        self.assertIsNone(
            sp.decide(
                QUESTION,
                environ=dict(ON),
                client=FakeClient({"gate_precedent": {"recommendation": "ask", "matches": [], "best": None}}),
            )["decision"]
        )
        self.assertIsNone(sp.decide(QUESTION, environ=dict(ON), client=FakeClient(ok=False))["decision"])


class ApplyOption(unittest.TestCase):
    def test_binding_maps_the_top_answer_to_its_option_key(self) -> None:
        decision = sp.decide(QUESTION, environ=dict(ON), client=FakeClient({"gate_precedent": BINDING}))["decision"]
        self.assertEqual(sp.apply_option(QUESTION, decision), "ship")

    def test_advisory_and_unmatched_never_apply(self) -> None:
        advisory = sp.decide(QUESTION, environ=dict(ON), client=FakeClient({"gate_precedent": ADVISORY}))["decision"]
        self.assertIsNone(sp.apply_option(QUESTION, advisory))
        binding = sp.decide(QUESTION, environ=dict(ON), client=FakeClient({"gate_precedent": BINDING}))["decision"]
        self.assertIsNone(sp.apply_option({**QUESTION, "options": [{"key": "x", "label": "Other"}]}, binding))


class RecordConsult(unittest.TestCase):
    def test_applied_payload_carries_answer_set_aside_omits_it(self) -> None:
        decision = sp.decide(QUESTION, environ=dict(ON), client=FakeClient({"gate_precedent": BINDING}))["decision"]
        client = FakeClient()
        sp.record_consult(client, "ut-1", decision, True, "Ship", environ=dict(ON))
        self.assertEqual(
            client.calls[0],
            ("gate_precedent_record", {"graph_id": "ut-1", "from": ["q1"], "applied": True, "answer": "Ship"}),
        )
        client2 = FakeClient()
        sp.record_consult(client2, "ut-1", decision, False, environ=dict(ON))
        self.assertEqual(client2.calls[0][1], {"graph_id": "ut-1", "from": ["q1"], "applied": False})


class Mirror(unittest.TestCase):
    def test_ask_payload_and_off_unbound(self) -> None:
        client = FakeClient({"htil_ask": {"question_id": "b1", "deduped": False}})
        got = sp.mirror_ask(
            client, QUESTION, environ={"GSD_SUBSTRATE_PRECEDENT": "apply", "GSD_SUBSTRATE_GRAPH_ID": "ut-1"}
        )
        self.assertEqual(got["question_id"], "b1")
        tool, args = client.calls[0]
        self.assertEqual(tool, "htil_ask")
        self.assertEqual(
            (args["project"], args["graph_id"], args["header"], args["blocking"]),
            ("gsd-pstack", "ut-1", "phase:83", True),
        )
        self.assertEqual(
            args["options"], [{"label": "Ship", "description": "go"}, {"label": "Hold", "description": "wait"}]
        )
        self.assertEqual(sp.mirror_ask(FakeClient(), QUESTION, environ={})["status"], "off")
        self.assertEqual(
            sp.mirror_ask(FakeClient(), QUESTION, environ={"GSD_SUBSTRATE_PRECEDENT": "apply"})["status"], "unbound"
        )

    def test_answer_payload(self) -> None:
        client = FakeClient({"htil_answer": {"status": "answered"}})
        got = sp.mirror_answer(client, "b1", "Ship", "human", environ={"GSD_SUBSTRATE_PRECEDENT": "apply"})
        self.assertEqual(got["status"], "answered")
        self.assertEqual(
            client.calls[0], ("htil_answer", {"question_id": "b1", "answer": "Ship", "answered_by": "human"})
        )


if __name__ == "__main__":
    unittest.main()
