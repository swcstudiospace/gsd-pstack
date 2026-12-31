"""Tests for hitl_cards (Core 40 F7)."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "hitl_cards.py"
spec = importlib.util.spec_from_file_location("hitl_cards_ut", SCRIPT)
assert spec is not None and spec.loader is not None
m = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = m
spec.loader.exec_module(m)

QUESTION: dict[str, Any] = {
    "statement": "Proceed?",
    "context": "fixture",
    "recommended": "keep",
    "options": [
        {"key": "keep", "label": "Keep", "consequence": "no change"},
        {"key": "drop", "label": "Drop", "consequence": "data loss"},
    ],
}


class HitlCardsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.runs = self.root / ".gsd" / "runs"
        m.rr.create_run(self.runs, "run-1", "fixture_tool", selection={"mode": "explicit", "rationale": "t"})

    def test_card_round_trips_into_run_record(self) -> None:
        out = m.raise_card(self.root, self.runs, "run-1", QUESTION)
        rec = m.rr.load_run(self.runs, "run-1")
        self.assertEqual(len(rec["hitl_cards"]), 1)
        self.assertIsNone(rec["hitl_cards"][0]["decision"])
        m.answer_card(self.root, self.runs, "run-1", out["key"], "drop")
        rec = m.rr.load_run(self.runs, "run-1")
        self.assertEqual(rec["hitl_cards"][0]["decision"]["option"], "drop")
        self.assertEqual(m.verify_cards(self.root, self.runs, "run-1"), [])

    def test_raise_dedupes(self) -> None:
        m.raise_card(self.root, self.runs, "run-1", QUESTION)
        out = m.raise_card(self.root, self.runs, "run-1", QUESTION)
        self.assertTrue(out["deduped"])
        self.assertEqual(len(m.rr.load_run(self.runs, "run-1")["hitl_cards"]), 1)

    def test_conflicting_answer_refused(self) -> None:
        out = m.raise_card(self.root, self.runs, "run-1", QUESTION)
        m.answer_card(self.root, self.runs, "run-1", out["key"], "keep")
        with self.assertRaises(m.CardError):
            m.answer_card(self.root, self.runs, "run-1", out["key"], "drop")

    def test_wrong_run_answer_leaves_queue_open(self) -> None:
        out = m.raise_card(self.root, self.runs, "run-1", QUESTION)
        m.rr.create_run(self.runs, "run-2", "fixture_tool", selection={"mode": "explicit", "rationale": "t"})
        with self.assertRaises(m.CardError):
            m.answer_card(self.root, self.runs, "run-2", out["key"], "drop")
        code, listing = m.hq.list_questions(self.root, scope="run:run-1", status="open")
        self.assertEqual(code, 0)
        self.assertEqual(listing["count"], 1)

    def test_orphan_queue_question_flagged(self) -> None:
        m.hq.enqueue(self.root, dict(QUESTION, scope="run:run-1"))
        self.assertTrue(any("no card" in f for f in m.verify_cards(self.root, self.runs, "run-1")))

    def test_decision_without_queue_answer_flagged(self) -> None:
        out = m.raise_card(self.root, self.runs, "run-1", QUESTION)
        rec = m.rr.load_run(self.runs, "run-1")
        rec["hitl_cards"][0]["decision"] = {
            "option": "drop",
            "source": "human",
            "answered_at": "2026-01-01T00:00:00+00:00",
        }
        m.rr.save_run(rec, self.runs)
        self.assertTrue(any("no queue answer" in f for f in m.verify_cards(self.root, self.runs, "run-1")))
        self.assertEqual(out["key"], rec["hitl_cards"][0]["key"])

    def test_self_test(self) -> None:
        self.assertEqual(m._self_test(), 0)

    def test_answer_adopts_queued_answer_after_crash(self) -> None:
        out = m.raise_card(self.root, self.runs, "run-1", QUESTION)
        m.hq.answer_question(self.root, out["key"], "drop", source="human")
        ans = m.answer_card(self.root, self.runs, "run-1", out["key"], "drop")
        self.assertEqual(ans["decision"]["option"], "drop")
        self.assertEqual(m.verify_cards(self.root, self.runs, "run-1"), [])
        with self.assertRaises(m.CardError):
            m.answer_card(self.root, self.runs, "run-1", out["key"], "keep")

    def test_reraise_with_changed_blocking_refused(self) -> None:
        m.raise_card(self.root, self.runs, "run-1", QUESTION)
        changed = dict(QUESTION, blocking=False)
        with self.assertRaises(m.CardError):
            m.raise_card(self.root, self.runs, "run-1", changed)

    def test_reraise_detects_record_queue_divergence(self) -> None:
        m.raise_card(self.root, self.runs, "run-1", QUESTION)
        rec = m.rr.load_run(self.runs, "run-1")
        rec["hitl_cards"][0]["statement"] = "Tampered statement?"
        m.rr.save_run(rec, self.runs)
        with self.assertRaises(m.CardError):
            m.raise_card(self.root, self.runs, "run-1", QUESTION)

    def test_verify_blocking_defaults_align(self) -> None:
        out = m.raise_card(self.root, self.runs, "run-1", QUESTION)
        rec = m.rr.load_run(self.runs, "run-1")
        del rec["hitl_cards"][0]["blocking"]
        m.rr.save_run(rec, self.runs)
        findings = m.verify_cards(self.root, self.runs, "run-1")
        self.assertFalse(any("blocking" in f for f in findings))
        self.assertEqual(out["key"], rec["hitl_cards"][0]["key"])

    def _answered(self) -> str:
        out = m.raise_card(self.root, self.runs, "run-1", QUESTION)
        m.answer_card(self.root, self.runs, "run-1", out["key"], "drop")
        return str(out["key"])

    def _tamper(self, field: str, value: Any) -> None:
        rec = m.rr.load_run(self.runs, "run-1")
        rec["hitl_cards"][0][field] = value
        m.rr.save_run(rec, self.runs)

    def test_verify_flags_tampered_decision_source(self) -> None:
        self._answered()
        rec = m.rr.load_run(self.runs, "run-1")
        rec["hitl_cards"][0]["decision"]["source"] = "substrate-precedent"
        m.rr.save_run(rec, self.runs)
        self.assertTrue(any("decision.source" in f for f in m.verify_cards(self.root, self.runs, "run-1")))

    def test_verify_flags_tampered_decision_answered_at(self) -> None:
        self._answered()
        rec = m.rr.load_run(self.runs, "run-1")
        rec["hitl_cards"][0]["decision"]["answered_at"] = "1999-01-01T00:00:00+00:00"
        m.rr.save_run(rec, self.runs)
        self.assertTrue(any("decision.answered_at" in f for f in m.verify_cards(self.root, self.runs, "run-1")))

    def test_verify_flags_tampered_statement(self) -> None:
        self._answered()
        self._tamper("statement", "Proceed with something else?")
        self.assertTrue(any("statement/options" in f for f in m.verify_cards(self.root, self.runs, "run-1")))

    def test_verify_flags_blocking_mismatch(self) -> None:
        self._answered()
        self._tamper("blocking", False)
        self.assertTrue(any("blocking" in f for f in m.verify_cards(self.root, self.runs, "run-1")))

    def test_verify_flags_malformed_card(self) -> None:
        self._answered()
        rec = m.rr.load_run(self.runs, "run-1")
        rec["hitl_cards"].append({"statement": "no key here"})
        m.rr.save_run(rec, self.runs)
        self.assertTrue(any("malformed card" in f for f in m.verify_cards(self.root, self.runs, "run-1")))

    def test_idempotent_replay_of_same_answer(self) -> None:
        key = self._answered()
        out = m.answer_card(self.root, self.runs, "run-1", key, "drop")
        self.assertEqual(out["decision"]["option"], "drop")
        self.assertEqual(m.verify_cards(self.root, self.runs, "run-1"), [])


if __name__ == "__main__":
    unittest.main()
