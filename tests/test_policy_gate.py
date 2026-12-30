"""Tests for policy_gate (Core 40 F13)."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "policy_gate.py"
spec = importlib.util.spec_from_file_location("policy_gate_ut", SCRIPT)
assert spec is not None and spec.loader is not None
m = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = m
spec.loader.exec_module(m)


class PolicyGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = m.load_policy()

    def test_low_risk_allowed(self) -> None:
        v = m.evaluate({"tool": "core_validate", "risk_score": 0.1}, self.policy)
        self.assertTrue(v["allowed"])

    def test_strictness_varies_by_risk(self) -> None:
        order = {"tool": "core_dispatch", "risk_score": 0.5, "approvals": 0}
        self.assertFalse(m.evaluate(order, self.policy)["allowed"])
        order["risk_score"] = 0.1
        self.assertTrue(m.evaluate(order, self.policy)["allowed"])

    def test_forbidden_tool_refused_with_record(self) -> None:
        order = {"tool": "credential_export", "risk_score": 0.0, "approvals": 9}
        v = m.evaluate(order, self.policy)
        self.assertFalse(v["allowed"])
        with tempfile.TemporaryDirectory() as td:
            path = m.refuse(order, v, td)
            record = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(record["kind"], "policy_refusal")
            self.assertTrue(record["violations"])

    def test_high_risk_needs_dry_run(self) -> None:
        order = {"tool": "core_dispatch", "risk_score": 0.95, "approvals": 2}
        self.assertFalse(m.evaluate(order, self.policy)["allowed"])
        order["dry_run_attested"] = True
        self.assertTrue(m.evaluate(order, self.policy)["allowed"])

    def test_self_test(self) -> None:
        self.assertEqual(m._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
