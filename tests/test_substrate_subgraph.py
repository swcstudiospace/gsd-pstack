"""Stdlib unittest suite for the Core subgraph compose consumer (Substrate 40 Phase 6, C3).

Covers omp-plugin/scripts/substrate_subgraph.py: the flag, the name and graph bindings, the composed / exists / unavailable outcomes, and the repository argument shape. A fake client answers subgraph_instantiate; no socket is opened.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from typing import TYPE_CHECKING

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"
spec = importlib.util.spec_from_file_location("substrate_subgraph", SCRIPTS / "substrate_subgraph.py")
assert spec is not None and spec.loader is not None
sg = importlib.util.module_from_spec(spec)
sys.modules["substrate_subgraph"] = sg
spec.loader.exec_module(sg)
if TYPE_CHECKING:
    import substrate_client as sc
else:
    sc = sg.substrate_client

ON = {"GSD_SUBSTRATE_SUBGRAPH": "on", "GSD_SUBSTRATE_SUBGRAPH_NAME": "ship-flow", "GSD_SUBSTRATE_GRAPH_ID": "ut-9"}


class FakeClient:
    def __init__(self, answer: "sc.Answer") -> None:
        self.answer = answer
        self.calls: list[tuple[str, object]] = []

    def degrade(self, tool: str, arguments: object = None) -> "sc.Answer":
        self.calls.append((tool, arguments))
        return self.answer


def ok(reply: object) -> "sc.Answer":
    return sc.Answer(True, reply, False, None)


class Compose(unittest.TestCase):
    def test_flag_off_makes_no_call(self) -> None:
        client = FakeClient(ok({}))
        self.assertIsNone(sg.check_seam("pre-discuss", environ={}, client=client))
        self.assertEqual(client.calls, [])

    def test_unbound_without_name_or_graph(self) -> None:
        client = FakeClient(ok({}))
        self.assertEqual(
            sg.check_seam("pre-discuss", environ={"GSD_SUBSTRATE_SUBGRAPH": "on"}, client=client)["status"], "unbound"
        )
        self.assertEqual(client.calls, [])

    def test_a_compose_carries_its_shape_and_the_repo(self) -> None:
        client = FakeClient(ok({"nodes": 2, "edges": 1}))
        verdict = sg.check_seam("pre-discuss", environ={**ON, "GSD_SUBSTRATE_REPO": "owner/a"}, client=client)
        self.assertEqual(
            (verdict["status"], verdict["name"], verdict["nodes"], verdict["edges"]), ("composed", "ship-flow", 2, 1)
        )
        self.assertEqual(
            client.calls, [("subgraph_instantiate", {"name": "ship-flow", "graph_id": "ut-9", "repo": "owner/a"})]
        )

    def test_an_existing_target_is_idempotent(self) -> None:
        client = FakeClient(sc.Answer(False, None, True, "subgraph.exists: graph_id already exists"))
        self.assertEqual(sg.check_seam("pre-discuss", environ=dict(ON), client=client)["status"], "exists")

    def test_a_degraded_answer_is_unavailable(self) -> None:
        client = FakeClient(sc.Answer(False, None, True, "transport error"))
        self.assertEqual(sg.check_seam("pre-discuss", environ=dict(ON), client=client)["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
