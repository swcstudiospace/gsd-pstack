"""Tests for convergence_guard (Core 40 F26)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "convergence_guard.py"
spec = importlib.util.spec_from_file_location("convergence_guard_ut", SCRIPT)
assert spec is not None and spec.loader is not None
m = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = m
spec.loader.exec_module(m)


class ConvergenceGuardTests(unittest.TestCase):
    def test_oscillating_fixture_halts_with_packet(self) -> None:
        out = m.guard(m.oscillating_body, "A", budget=50)
        self.assertEqual(out["outcome"], "oscillation")
        self.assertEqual(out["packet"]["halt_reason"], "oscillation")
        self.assertEqual(out["packet"]["cycle"], ["A", "B", "A"])

    def test_converging_fixture_converges(self) -> None:
        out = m.guard(m.converging_body, 0, budget=50)
        self.assertEqual(out["outcome"], "converged")

    def test_budget_halt_with_packet(self) -> None:
        out = m.guard(m.divergent_body, 0, budget=5)
        self.assertEqual(out["outcome"], "budget")
        self.assertEqual(out["packet"]["budget"], 5)
        self.assertEqual(len(out["packet"]["history"]), 6)

    def test_period_three_cycle_detected(self) -> None:
        def body(state: Any, step: int) -> tuple[Any, bool]:
            return (int(state) + 1) % 3, False

        out = m.guard(body, 0, budget=50)
        self.assertEqual(out["outcome"], "oscillation")
        self.assertEqual(out["steps"], 3)

    def test_self_test(self) -> None:
        self.assertEqual(m._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
