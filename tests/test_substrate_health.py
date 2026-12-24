"""Stdlib unittest suite for the Core phase-seam health consumer (Substrate 40 Phase 6, C1b).

Covers omp-plugin/scripts/substrate_health.py: the flag and the graph binding, the verdict rules (halt, unknown, ok, warn), halt wins over unknown, a degraded client never halts, and the HITL question the halt raises is valid for hitl_queue. No socket is opened: fake clients answer the degrade() calls.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"


def _load(name: str) -> ModuleType:
    path = SCRIPTS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sh = _load("substrate_health")
sc = sh.substrate_client
hq = _load("hitl_queue")


def answer(ok: bool, reply: object = None, reason: str | None = None) -> Any:
    return sc.Answer(ok, reply, not ok, reason)


class FakeClient:
    def __init__(self, health: object, budget: object) -> None:
        self.answers = {"loop_health": health, "loop_budget": budget}
        self.calls: list[tuple[str, Any]] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append((tool, arguments))
        return self.answers[tool]


HEALTHY = answer(True, {"convergence": "progressing", "halt": {"advised": False, "reason": None}})
WITHIN = answer(True, {"state": "ok", "budgets": []})
STALLED = answer(True, {"convergence": "stalled", "halt": {"advised": True, "reason": "no progress in 3 iterations"}})
EXCEEDED = answer(True, {"state": "exceeded", "budgets": [{"scope": "loop", "state": "exceeded"}]})
ON = {"GSD_SUBSTRATE_HEALTH": "on", "GSD_SUBSTRATE_GRAPH_ID": "ut-1"}


class Settings(unittest.TestCase):
    def test_only_on_enables(self) -> None:
        self.assertTrue(sh.enabled({"GSD_SUBSTRATE_HEALTH": " On "}))
        for value in ("1", "true", "", "off"):
            self.assertFalse(sh.enabled({"GSD_SUBSTRATE_HEALTH": value}))
        self.assertFalse(sh.enabled({}))

    def test_blank_graph_is_unbound(self) -> None:
        self.assertIsNone(sh.graph_id({"GSD_SUBSTRATE_GRAPH_ID": "   "}))
        self.assertEqual(sh.graph_id({"GSD_SUBSTRATE_GRAPH_ID": " ut-1 "}), "ut-1")


class Verdicts(unittest.TestCase):
    def test_flag_off_makes_no_call(self) -> None:
        client = FakeClient(STALLED, EXCEEDED)
        self.assertIsNone(sh.check_seam("pre-discuss", {"GSD_SUBSTRATE_GRAPH_ID": "ut-1"}, client))
        self.assertEqual(client.calls, [])

    def test_unbound_makes_no_call(self) -> None:
        client = FakeClient(STALLED, EXCEEDED)
        verdict = sh.check_seam("pre-discuss", {"GSD_SUBSTRATE_HEALTH": "on"}, client)
        self.assertEqual(verdict["status"], "unbound")
        self.assertEqual(client.calls, [])

    def test_halt_advised_halts_with_its_reason(self) -> None:
        verdict = sh.check_seam("post-plan", ON, FakeClient(STALLED, WITHIN))
        self.assertEqual((verdict["status"], verdict["reasons"]), ("halt", ["no progress in 3 iterations"]))

    def test_stalled_convergence_halts_without_advice(self) -> None:
        health = answer(True, {"convergence": "churning", "halt": {"advised": False, "reason": None}})
        verdict = sh.check_seam("post-plan", ON, FakeClient(health, WITHIN))
        self.assertEqual((verdict["status"], verdict["reasons"]), ("halt", ["convergence: churning"]))

    def test_exceeded_budget_halts(self) -> None:
        verdict = sh.check_seam("post-execute", ON, FakeClient(HEALTHY, EXCEEDED))
        self.assertEqual((verdict["status"], verdict["reasons"]), ("halt", ["loop budget exceeded"]))

    def test_warn_budget_is_ok_with_a_reason(self) -> None:
        warn = answer(True, {"state": "warn", "budgets": [{"scope": "loop", "state": "warn"}]})
        verdict = sh.check_seam("phase-audit", ON, FakeClient(HEALTHY, warn))
        self.assertEqual((verdict["status"], verdict["reasons"]), ("ok", ["loop budget at warn"]))

    def test_exceeded_node_budget_halts_with_its_scope(self) -> None:
        node = answer(True, {"state": "exceeded", "budgets": [{"scope": "phase:ut-1/execute", "state": "exceeded"}]})
        verdict = sh.check_seam("post-plan", ON, FakeClient(HEALTHY, node))
        self.assertEqual((verdict["status"], verdict["reasons"]), ("halt", ["phase:ut-1/execute budget exceeded"]))

    def test_warn_node_budget_is_ok_with_a_scoped_reason(self) -> None:
        node = answer(True, {"state": "warn", "budgets": [{"scope": "phase:ut-1/execute", "state": "warn"}]})
        verdict = sh.check_seam("post-plan", ON, FakeClient(HEALTHY, node))
        self.assertEqual((verdict["status"], verdict["reasons"]), ("ok", ["phase:ut-1/execute budget at warn"]))

    def test_degraded_health_is_unknown_and_never_halts(self) -> None:
        verdict = sh.check_seam("post-plan", ON, FakeClient(answer(False, None, "transport error"), WITHIN))
        self.assertEqual(verdict["status"], "unknown")

    def test_halt_beats_a_degraded_answer(self) -> None:
        verdict = sh.check_seam("post-plan", ON, FakeClient(answer(False, None, "disabled"), EXCEEDED))
        self.assertEqual(verdict["status"], "halt")

    def test_unconfigured_client_degrades_without_network(self) -> None:
        verdict = sh.check_seam("post-plan", dict(ON))
        self.assertEqual(verdict["status"], "unknown")

    def test_the_halt_question_is_valid_for_the_queue(self) -> None:
        question = sh.halt_question("83", {"point": "post-plan", "status": "halt", "reasons": ["convergence: stalled"]})
        self.assertEqual(hq.validate_question(question), [])
        self.assertEqual(question["scope"], "phase:83")


if __name__ == "__main__":
    unittest.main()
