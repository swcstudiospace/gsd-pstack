"""Stdlib unittest suite for Core 40 F33 (budget-aware scheduling).

Covers omp-plugin/scripts/budget_schedule.py: an under-budget run is
scheduled, an over-budget run defers with its reason recorded in the
deferral log, and scheduled runs never touch the deferral log. Import
is by path via importlib, mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "budget_schedule.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "budget_schedule_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


bs = _load()
COEFFICIENTS = [0.0, 10.0, 0.0, 0.0]  # 10 seconds per node
SMALL = {"run": "run-small", "shape": {"nodes": 2, "edges": 1,
                                       "depth": 2, "tools": 1},
         "budget_seconds": 100.0}
BIG = {"run": "run-big", "shape": {"nodes": 50, "edges": 49,
                                   "depth": 4, "tools": 1},
       "budget_seconds": 100.0}


class TestDecide(unittest.TestCase):
    def test_under_budget_schedules(self) -> None:
        decision = bs.decide(SMALL, COEFFICIENTS)
        self.assertEqual(decision["decision"], "scheduled")
        self.assertEqual(decision["forecast_seconds"], 20.0)

    def test_over_budget_defers_with_reason(self) -> None:
        decision = bs.decide(BIG, COEFFICIENTS)
        self.assertEqual(decision["decision"], "deferred")
        self.assertEqual(decision["forecast_seconds"], 500.0)
        self.assertIn("exceeds budget", decision["reason"])
        self.assertIn("500.000", decision["reason"])
        self.assertIn("100.000", decision["reason"])


class TestDeferralLog(unittest.TestCase):
    def test_deferral_recorded_and_scheduled_runs_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "deferrals.jsonl"
            recorded = bs.schedule(BIG, COEFFICIENTS, log)
            self.assertEqual(recorded["decision"], "deferred")
            self.assertIn("deferred_at", recorded)
            bs.schedule(SMALL, COEFFICIENTS, log)
            lines = log.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])["run"], "run-big")
            self.assertEqual(json.loads(lines[0])["decision"], "deferred")


if __name__ == "__main__":
    unittest.main()
