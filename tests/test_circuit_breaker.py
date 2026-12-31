"""Stdlib unittest suite for Core 40 F17 (circuit breakers).

Covers omp-plugin/scripts/circuit_breaker.py. Import is by path via importlib,
mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "circuit_breaker.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("circuit_breaker_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


m = _load()


class TestFaultInjection(unittest.TestCase):
    def test_cycle_and_recovery(self) -> None:
        report = m.fault_inject()
        self.assertEqual(report["final_state"], "closed")
        self.assertEqual(report["calls"], {"reached": 6, "refused": 1})
        transitions = [(e["from"], e["to"]) for e in report["cycle_log"]]
        self.assertEqual(transitions[0], ("closed", "open"))
        self.assertEqual(transitions[-1], ("half-open", "closed"))
        self.assertEqual(len(transitions), 5)

    def test_deterministic(self) -> None:
        self.assertEqual(m.fault_inject(), m.fault_inject())

    def test_open_breaker_never_reaches_tool(self) -> None:
        now = [0.0]
        breaker = m.CircuitBreaker("t", failure_threshold=1, reset_seconds=60.0, clock=lambda: now[0])
        reached = []

        def fail() -> None:
            reached.append(1)
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            breaker.call(fail)
        with self.assertRaises(m.BreakerOpen):
            breaker.call(fail)
        self.assertEqual(len(reached), 1)

    def test_validation(self) -> None:
        with self.assertRaises(ValueError):
            m.CircuitBreaker("x", failure_threshold=0)
        with self.assertRaises(ValueError):
            m.CircuitBreaker("x", reset_seconds=-0.1)


class TestReviewRound1(unittest.TestCase):
    def test_non_finite_and_non_integer_rejected(self) -> None:
        import math

        with self.assertRaises(ValueError):
            m.CircuitBreaker("x", reset_seconds=math.nan)
        with self.assertRaises(ValueError):
            m.CircuitBreaker("x", failure_threshold=1.5)

    def test_single_half_open_trial(self) -> None:
        now = [0.0]
        breaker = m.CircuitBreaker("t", failure_threshold=1, reset_seconds=5.0, clock=lambda: now[0])

        def fail() -> None:
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            breaker.call(fail)
        now[0] += 5.0
        nested: list[str] = []

        def trial() -> str:
            try:
                breaker.call(lambda: "nested")
                nested.append("admitted")
            except m.BreakerOpen:
                nested.append("refused")
            return "ok"

        self.assertEqual(breaker.call(trial), "ok")
        self.assertEqual(nested, ["refused"])
        self.assertEqual(breaker.state, "closed")


class TestReviewRound2(unittest.TestCase):
    def test_trial_reservation_cleared_on_base_exception(self) -> None:
        now = [0.0]
        breaker = m.CircuitBreaker("t", failure_threshold=1, reset_seconds=5.0, clock=lambda: now[0])

        def fail() -> None:
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            breaker.call(fail)
        now[0] += 5.0

        def interrupt() -> None:
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            breaker.call(interrupt)
        self.assertEqual(breaker.state, "open")
        snap = breaker.snapshot()
        self.assertEqual(snap["state"], "open")
        self.assertIsNot(snap["cycle_log"], breaker.cycle_log)


if __name__ == "__main__":
    unittest.main()
