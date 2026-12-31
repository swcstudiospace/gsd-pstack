"""Tests for policy_gate (Core 40 F13)."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "policy_gate.py"
spec = importlib.util.spec_from_file_location("policy_gate_ut", SCRIPT)
assert spec is not None and spec.loader is not None
m = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = m
spec.loader.exec_module(m)


def order(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"tool": "core_validate", "risk_score": 0.1, "approvals": [], "forecast_cost": 5.0}
    base.update(over)
    return base


class PolicyGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = m.load_policy()

    def test_low_risk_allowed(self) -> None:
        self.assertTrue(m.evaluate(order(), self.policy)["allowed"])

    def test_strictness_varies_by_risk(self) -> None:
        o = order(tool="core_dispatch", risk_score=0.5)
        self.assertFalse(m.evaluate(o, self.policy)["allowed"])
        o["risk_score"] = 0.1
        self.assertTrue(m.evaluate(o, self.policy)["allowed"])

    def test_forbidden_tool_refused_with_record(self) -> None:
        o = order(tool="credential_export", approvals=["a", "b", "c"])
        v = m.evaluate(o, self.policy)
        self.assertFalse(v["allowed"])
        with tempfile.TemporaryDirectory() as td:
            path = m.refuse(o, v, td)
            record = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(record["kind"], "policy_refusal")
            self.assertTrue(record["violations"])

    def test_high_risk_needs_dry_run(self) -> None:
        o = order(tool="core_dispatch", risk_score=0.95, approvals=["a", "b"])
        self.assertFalse(m.evaluate(o, self.policy)["allowed"])
        o["dry_run_attested"] = True
        self.assertTrue(m.evaluate(o, self.policy)["allowed"])
        o["dry_run_attested"] = "false"
        self.assertFalse(m.evaluate(o, self.policy)["allowed"])

    def test_shape_bypasses_refused(self) -> None:
        self.assertFalse(m.evaluate(order(flags="--admin-bypass"), self.policy)["allowed"])
        self.assertFalse(m.evaluate(order(tool="core_dispatch", risk_score=0.5, approvals=1), self.policy)["allowed"])
        self.assertFalse(
            m.evaluate(order(tool="core_dispatch", risk_score=0.5, approvals=True), self.policy)["allowed"]
        )
        self.assertFalse(m.evaluate(order(forecast_cost=float("nan")), self.policy)["allowed"])
        bare = order()
        del bare["forecast_cost"]
        self.assertFalse(m.evaluate(bare, self.policy)["allowed"])

    def test_malformed_policy_rejected(self) -> None:
        with self.assertRaises(m.PolicyError):
            m.validate_policy({"risk_tiers": {"low": {}}})

    def test_huge_integers_refused_not_crash(self) -> None:
        self.assertFalse(m.evaluate(order(risk_score=10**400), self.policy)["allowed"])
        self.assertFalse(m.evaluate(order(forecast_cost=10**400), self.policy)["allowed"])
        bad = m.load_policy()
        bad["risk_tiers"]["low"]["max_score"] = 10**400
        with self.assertRaises(m.PolicyError):
            m.validate_policy(bad)

    def test_approver_variants_count_once(self) -> None:
        o = order(tool="core_dispatch", risk_score=0.9, approvals=["ove", " OVE "], dry_run_attested=True)
        self.assertFalse(m.evaluate(o, self.policy)["allowed"])
        o["approvals"] = ["ove", "sam"]
        self.assertTrue(m.evaluate(o, self.policy)["allowed"])
        self.assertFalse(m.evaluate(order(approvals=["  "]), self.policy)["allowed"])

    def test_allow_record_written(self) -> None:
        o = order()
        v = m.evaluate(o, self.policy)
        self.assertTrue(v["allowed"])
        with tempfile.TemporaryDirectory() as td:
            path = m.record_allow(o, v, td)
            record = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(record["kind"], "policy_allow")
            self.assertEqual(record["order"], o)

    def test_refusal_never_through_symlink(self) -> None:
        o = order(tool="credential_export")
        v = m.evaluate(o, self.policy)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "target"
            target.mkdir()
            link = root / "link"
            link.symlink_to(target, target_is_directory=True)
            with self.assertRaises(m.PolicyError):
                m.refuse(o, v, link / "refusals")
            self.assertFalse((target / "refusals").exists())
            with self.assertRaises(m.PolicyError):
                m.refuse(o, v, link)

    def test_self_test(self) -> None:
        self.assertEqual(m._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
