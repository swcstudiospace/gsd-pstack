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
        m.rr.create_run(
            self.runs,
            "run-1",
            "fixture_tool",
            selection={"mode": "explicit", "rationale": "t"},
        )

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

    def test_self_test(self) -> None:
        self.assertEqual(m._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
