"""Stdlib unittest suite for the Core cross-loop dependency consumer (Substrate 40 Phase 6, C3).

Covers omp-plugin/scripts/substrate_dependencies.py: target parsing, declaration outcomes, the hold verdict (held only from a substrate answer), the HITL question's validity, and degraded answers. A fake client answers the degrade() calls; no socket is opened.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sd = _load("substrate_dependencies")
if TYPE_CHECKING:
    import substrate_client as sc
else:
    sc = sd.substrate_client
hq = _load("hitl_queue")

ON = {
    "GSD_SUBSTRATE_DEPENDENCIES": "on",
    "GSD_SUBSTRATE_GRAPH_ID": "ut-1",
    "GSD_SUBSTRATE_NODE_ID": "ut-1/execute",
    "GSD_SUBSTRATE_DEPENDS_ON": "g2,g3@g3/a",
}


class FakeClient:
    def __init__(self, ok: bool = True, reply: object = None) -> None:
        self.ok = ok
        self.reply = reply
        self.calls: list[tuple[str, object]] = []

    def degrade(self, tool: str, arguments: object = None) -> "sc.Answer":
        self.calls.append((tool, arguments))
        return sc.Answer(self.ok, self.reply if self.ok else None, not self.ok, None if self.ok else "transport error")


class Targets(unittest.TestCase):
    def test_parse_skips_malformed(self) -> None:
        self.assertEqual(
            sd.parse_targets(" g2 , g3@g3/a, bad id, g4@, @x,"),
            [{"graph_id": "g2", "node_id": None}, {"graph_id": "g3", "node_id": "g3/a"}],
        )
        self.assertEqual(sd.parse_targets(""), [])
        self.assertEqual(sd.parse_targets(None), [])


class Declare(unittest.TestCase):
    def test_flag_off_makes_no_call(self) -> None:
        client = FakeClient()
        self.assertIsNone(sd.declare_seam(environ={}, client=client))
        self.assertEqual(client.calls, [])

    def test_unbound_without_graph_or_targets(self) -> None:
        client = FakeClient()
        self.assertEqual(
            sd.declare_seam(environ={"GSD_SUBSTRATE_DEPENDENCIES": "on"}, client=client)["status"], "unbound"
        )
        self.assertEqual(client.calls, [])

    def test_each_target_is_declared_with_its_outcome(self) -> None:
        client = FakeClient()
        verdict = sd.declare_seam(environ=dict(ON), client=client)
        self.assertEqual([row["status"] for row in verdict["declarations"]], ["declared", "declared"])
        self.assertEqual(
            client.calls[1], ("loop_dependency_declare", {"graph_id": "ut-1", "on_graph": "g3", "node_id": "g3/a"})
        )

    def test_a_degraded_declaration_is_reported_per_target(self) -> None:
        verdict = sd.declare_seam(environ=dict(ON), client=FakeClient(ok=False))
        self.assertEqual([row["status"] for row in verdict["declarations"]], ["unavailable", "unavailable"])


class Hold(unittest.TestCase):
    HELD = {
        "held": True,
        "hidden": 1,
        "dependencies": [
            {"on_graph": "g2", "on_node": "g2/a", "status": "unmet"},
            {"on_graph": "g3", "on_node": None, "status": "met"},
        ],
    }

    def test_flag_off_makes_no_call(self) -> None:
        client = FakeClient(reply=self.HELD)
        self.assertIsNone(sd.check_seam("post-plan", environ={}, client=client))
        self.assertEqual(client.calls, [])

    def test_held_reports_only_unmet_waits(self) -> None:
        verdict = sd.check_seam("post-plan", environ=dict(ON), client=FakeClient(reply=self.HELD))
        self.assertEqual(verdict["status"], "held")
        self.assertEqual(verdict["waiting_on"], [{"on_graph": "g2", "on_node": "g2/a", "status": "unmet"}])
        self.assertEqual(sd.hold_reasons(verdict), ["waiting on g2/g2/a (unmet)"])

    def test_not_held_is_ok(self) -> None:
        verdict = sd.check_seam(
            "post-plan", environ=dict(ON), client=FakeClient(reply={"held": False, "dependencies": [], "hidden": 0})
        )
        self.assertEqual(verdict["status"], "ok")

    def test_a_degraded_answer_never_holds(self) -> None:
        self.assertEqual(
            sd.check_seam("post-plan", environ=dict(ON), client=FakeClient(ok=False))["status"], "unavailable"
        )

    def test_the_hold_question_is_valid_for_the_queue(self) -> None:
        verdict = sd.check_seam("post-plan", environ=dict(ON), client=FakeClient(reply=self.HELD))
        question = sd.dep_question("83", verdict)
        self.assertEqual(hq.validate_question(question), [])


if __name__ == "__main__":
    unittest.main()
