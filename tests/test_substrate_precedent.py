"""Stdlib unittest suite for the Core precedent consult (Substrate 40 Phase 6, C2f).

Covers omp-plugin/scripts/substrate_precedent.py: the mode flag, the query mapping, binding/advisory/none/unavailable decisions, the summary text, apply-blocked marking, and the consult record payload. A fake client answers the degrade() calls; no socket is opened.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"
spec = importlib.util.spec_from_file_location("substrate_precedent", SCRIPTS / "substrate_precedent.py")
sp = importlib.util.module_from_spec(spec)
sys.modules["substrate_precedent"] = sp
spec.loader.exec_module(sp)
sc = sp.substrate_client

QUESTION = {"scope": "phase:83", "statement": "Ship it?", "context": "ctx", "options": [{"key": "ship", "label": "Ship", "consequence": "go"}, {"key": "hold", "label": "Hold", "consequence": "wait"}]}
MATCH = {"kind": "exact", "confidence": "binding", "top_answer": "Ship", "count": 3, "agreement": 1, "latest_at": "2026-12-01T00:00:00Z", "rulings": [{"question_id": "q1", "answer": "Ship", "answered_by": "op", "answered_at": "2026-12-01T00:00:00Z"}]}
BINDING = {"recommendation": "answer-from-precedent", "matches": [MATCH], "best": MATCH}
ADVISORY_MATCH = {**MATCH, "kind": "similar", "confidence": "advisory", "count": 1}
ADVISORY = {"recommendation": "ask", "matches": [ADVISORY_MATCH], "best": None}
ON = {"GSD_SUBSTRATE_PRECEDENT": "advise", "GSD_SUBSTRATE_GRAPH_ID": "ut-1"}


class FakeClient:
    def __init__(self, precedence=None, ok=True):
        self.precedence = precedence
        self.ok = ok
        self.calls = []

    def degrade(self, tool, arguments=None):
        self.calls.append((tool, arguments))
        if not self.ok:
            return sc.Answer(False, None, True, "tool-disabled")
        return sc.Answer(True, self.precedence if tool == "gate_precedent" else {"ok": True}, False, None)


def ok(reply):
    return sc.Answer(True, reply, False, None)


class Mode(unittest.TestCase):
    def test_only_advise_or_apply_enable(self):
        self.assertEqual(sp.mode({"GSD_SUBSTRATE_PRECEDENT": " Advise "}), "advise")
        self.assertEqual(sp.mode({"GSD_SUBSTRATE_PRECEDENT": "apply"}), "apply")
        for value in ("on", "1", "", "off"):
            self.assertEqual(sp.mode({"GSD_SUBSTRATE_PRECEDENT": value}), "off")


class Consult(unittest.TestCase):
    def test_the_query_maps_scope_statement_and_labels(self):
        self.assertEqual(sp.query_for(QUESTION), {"question": "Ship it?", "header": "phase:83", "options": [{"label": "Ship"}, {"label": "Hold"}]})

    def test_off_makes_no_call(self):
        client = FakeClient(BINDING)
        self.assertIsNone(sp.precedent_context(QUESTION, environ={}, client=client))
        self.assertEqual(client.calls, [])

    def test_a_binding_precedent_summarises_and_records(self):
        client = FakeClient(BINDING)
        text = sp.precedent_context(QUESTION, environ=dict(ON), client=client)
        self.assertIn("binding", text)
        self.assertIn("'Ship'", text)
        self.assertEqual(client.calls[1], ("gate_precedent_record", {"graph_id": "ut-1", "from": ["q1"], "applied": False}))

    def test_an_advisory_precedent_summarises_as_advisory(self):
        text = sp.precedent_context(QUESTION, environ=dict(ON), client=FakeClient(ADVISORY))
        self.assertIn("advisory", text)

    def test_no_match_and_degraded_yield_no_context(self):
        self.assertIsNone(sp.precedent_context(QUESTION, environ=dict(ON), client=FakeClient({"recommendation": "ask", "matches": [], "best": None})))
        self.assertIsNone(sp.precedent_context(QUESTION, environ=dict(ON), client=FakeClient(ok=False)))

    def test_apply_on_binding_is_marked_blocked(self):
        text = sp.precedent_context(QUESTION, environ={"GSD_SUBSTRATE_PRECEDENT": "apply", "GSD_SUBSTRATE_GRAPH_ID": "ut-1"}, client=FakeClient(BINDING))
        self.assertIn("blocked", text)

    def test_no_graph_bound_records_nothing(self):
        client = FakeClient(BINDING)
        sp.precedent_context(QUESTION, environ={"GSD_SUBSTRATE_PRECEDENT": "advise"}, client=client)
        self.assertEqual([call[0] for call in client.calls], ["gate_precedent"])


if __name__ == "__main__":
    unittest.main()
