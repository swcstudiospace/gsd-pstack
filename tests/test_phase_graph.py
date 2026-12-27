"""Persisted phase-graph kernel: transitions, holds, evidence, restart."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING, Any

SCRIPT = Path(__file__).resolve().parents[1] / "omp-plugin" / "scripts" / "phase_graph.py"
if TYPE_CHECKING:
    import phase_graph as pg
else:
    spec = importlib.util.spec_from_file_location("phase_graph_ut", SCRIPT)
    pg = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = pg
    spec.loader.exec_module(pg)


class PhaseGraphTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.graph = pg.PhaseGraph(self._tmp.name)

    def test_resume_returns_only_to_the_hold_origin(self) -> None:
        self.graph.send("n", "ACTIVATE")
        self.graph.send("n", "GATE", note="which?")
        self.graph.send("n", "BLOCK", note="waiting")
        self.assertEqual(self.graph.send("n", "RESUME").state, "gated")

    def test_refused_events_append_nothing_and_landed_is_terminal(self) -> None:
        self.graph.send("n", "ACTIVATE")
        refused: tuple[tuple[str, dict[str, Any]], ...] = (
            ("LAND", {}),
            ("LAND", {"evidence_ref": " "}),
            ("RESUME", {}),
        )
        for event, kwargs in refused:
            with self.assertRaises(pg.Refused):
                self.graph.send("n", event, **kwargs)
        self.assertEqual(len(self.graph.node("n").history), 1)
        self.graph.send("n", "LAND", evidence_ref="test:1")
        with self.assertRaises(pg.Refused):
            self.graph.send("n", "HOLD")

    def test_only_an_explicit_approval_or_landing_opens_a_gate(self) -> None:
        self.graph.send("n", "ACTIVATE")
        self.graph.send("n", "GATE", note="which?")
        with self.assertRaises(pg.Refused):
            self.graph.activate("n")
        held = self.graph.hold("n", "waiting")
        self.assertEqual((held.state, held.hold_origin), ("held", "gated"))
        with self.assertRaises(pg.Refused):
            self.graph.activate("n")
        for blank in (" ", None):
            with self.assertRaises(pg.Refused):
                self.graph.land("n", blank)  # type: ignore[arg-type]  # None is refused at runtime too
        events = [row["event"] for row in self.graph.node("n").history]
        self.assertNotIn("GATE_APPROVE", events)
        self.assertEqual(self.graph.land("n", "test:1").state, "landed")

    def test_stale_writer_is_refused(self) -> None:
        self.graph.send("n", "ACTIVATE")
        with self.assertRaises(pg.Refused):
            self.graph.send("n", "HOLD", expect_seq=0)

    def test_torn_tail_is_dropped_but_a_forged_line_fails_closed(self) -> None:
        self.graph.send("n", "ACTIVATE")
        with open(self.graph.path, "a", encoding="utf-8") as handle:
            handle.write('{"node": "n"')
        self.assertEqual(self.graph.send("n", "HOLD", note="x").state, "held")
        with open(self.graph.path, "a", encoding="utf-8") as handle:
            handle.write('{"node": "n", "seq": 2, "from": "held", "to": "landed", "event": "LAND"}\n')
        with self.assertRaises(pg.GraphError):
            self.graph.fold()


if __name__ == "__main__":
    unittest.main()
