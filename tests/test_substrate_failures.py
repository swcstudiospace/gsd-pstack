"""Stdlib unittest suite for the Core failure-mode consumer (Substrate 40 Phase 6, C2e).

Covers omp-plugin/scripts/substrate_failures.py: the flag, the keyword classification, pre-flight summary and degrade, recording (payload shape, bindings, message bound), and the unconfigured client. No socket is opened: a fake client answers the degrade() calls.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"
spec = importlib.util.spec_from_file_location("substrate_failures", SCRIPTS / "substrate_failures.py")
assert spec is not None and spec.loader is not None
sf = importlib.util.module_from_spec(spec)
sys.modules["substrate_failures"] = sf
spec.loader.exec_module(sf)
sc = sf.substrate_client

ON = {"GSD_SUBSTRATE_FAILURES": "on", "GSD_SUBSTRATE_GRAPH_ID": "ut-1", "GSD_SUBSTRATE_NODE_ID": "ut-1/execute"}


class FakeClient:
    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, Any]] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append((tool, arguments))
        return self.answers[tool]


def ok(reply: object) -> Any:
    return sc.Answer(True, reply, False, None)


def down(reason: str = "tool-disabled") -> Any:
    return sc.Answer(False, None, True, reason)


class Classification(unittest.TestCase):
    def test_keyword_rules(self) -> None:
        self.assertEqual(sf.failure_class("loop budget exceeded"), "budget")
        self.assertEqual(sf.failure_class("convergence: churning"), "churn")
        self.assertEqual(sf.failure_class("no progress in 3 iterations"), "stall")
        self.assertEqual(sf.failure_class("post-plan attachment failed"), "gate-fail")
        self.assertEqual(sf.failure_class("transport error"), "infra")
        self.assertEqual(sf.failure_class("something odd"), "other")


class Preflight(unittest.TestCase):
    def test_flag_off_makes_no_call(self) -> None:
        client = FakeClient({"failure_preflight": ok({})})
        self.assertIsNone(sf.check_seam("pre-discuss", environ={}, client=client))
        self.assertEqual(client.calls, [])

    def test_summary_carries_risk_and_hits(self) -> None:
        client = FakeClient(
            {
                "failure_preflight": ok(
                    {"risk": "high", "hits": [{"pattern": "p1", "class": "stall", "count": 4, "remedies": ["x"]}]}
                )
            }
        )
        verdict = sf.check_seam("pre-discuss", environ=ON, client=client)
        self.assertEqual((verdict["status"], verdict["risk"]), ("ok", "high"))
        self.assertEqual(verdict["hits"], [{"pattern": "p1", "class": "stall", "count": 4, "remedies": ["x"]}])
        self.assertEqual(client.calls, [("failure_preflight", {"phase": "pre-discuss"})])

    def test_a_degraded_answer_is_unavailable(self) -> None:
        verdict = sf.check_seam("pre-discuss", environ=ON, client=FakeClient({"failure_preflight": down()}))
        self.assertEqual(verdict["status"], "unavailable")

    def test_unconfigured_client_degrades_without_network(self) -> None:
        self.assertEqual(sf.check_seam("pre-discuss", environ=dict(ON))["status"], "unavailable")


class Recording(unittest.TestCase):
    def test_flag_off_records_nothing(self) -> None:
        client = FakeClient({"failure_record": ok({"pattern": "p"})})
        self.assertEqual(sf.record_failure("loop budget exceeded", environ={}, client=client), {"status": "off"})
        self.assertEqual(client.calls, [])

    def test_the_payload_carries_class_phase_and_bindings(self) -> None:
        client = FakeClient({"failure_record": ok({"pattern": "abc"})})
        result = sf.record_failure("loop budget exceeded", phase="post-plan", environ=ON, client=client)
        self.assertEqual((result["status"], result["class"], result["pattern"]), ("recorded", "budget", "abc"))
        self.assertEqual(
            client.calls[0][1],
            {
                "class": "budget",
                "message": "loop budget exceeded",
                "phase": "post-plan",
                "graph_id": "ut-1",
                "node_id": "ut-1/execute",
            },
        )

    def test_the_message_is_bounded_and_collapsed(self) -> None:
        client = FakeClient({"failure_record": ok({"pattern": "p"})})
        sf.record_failure("word  " * 200, environ=ON, client=client)
        message = client.calls[0][1]["message"]
        self.assertLessEqual(len(message), 240)
        self.assertNotIn("  ", message)

    def test_a_refused_recording_is_reported_not_raised(self) -> None:
        result = sf.record_failure(
            "loop budget exceeded", environ=ON, client=FakeClient({"failure_record": down("not-found")})
        )
        self.assertEqual((result["status"], result["reason"]), ("unavailable", "not-found"))

    def test_empty_text_records_nothing(self) -> None:
        client = FakeClient({"failure_record": ok({"pattern": "p"})})
        self.assertEqual(sf.record_failure("   ", environ=ON, client=client), {"status": "empty"})
        self.assertEqual(client.calls, [])


if __name__ == "__main__":
    unittest.main()
