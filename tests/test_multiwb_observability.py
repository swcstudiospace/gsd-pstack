"""Multi-workbook observability (phase 45): events -> run-tree -> trace.

Drives the REAL fanout_dispatch against fixture registries (tests/
multiwb_support.py), then reads what it left behind through the real event
reducer, run-tree builder and trace invariants.
Run: python3 -m unittest tests.test_multiwb_observability
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from collections.abc import Iterable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import multiwb_support as sup  # noqa: E402

SCRIPTS = sup.REPO_ROOT / "omp-plugin" / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"{name}_obs_mw", SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


fd = sup.load_fanout("fanout_dispatch_obs_mw")
de = _load("dispatch_events")
rt = _load("dispatch_runtree")
tr = _load("dispatch_trace")


def walk(nodes: Iterable[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for node in nodes:
        yield node
        yield from walk(node["children"])


class Case(unittest.TestCase):
    spec: dict[str, int]

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo, self.registry = sup.make_repo(tmp.name, self.spec)
        units = [{"id": f"u{n}", "task": f"do u{n}", "tool": tool, "verify": None}
                 for n, tool in enumerate(self.spec, 1)]
        code, self.out = fd.dispatch(self.repo, self.registry,
                                     {"goal": "g", "units": units})
        self.assertEqual(code, 0, self.out)
        self.fid = self.out["fanout_id"]
        self.model = de.load_model(self.repo, self.fid)
        self.trace = tr.collect(self.repo)["fanouts"][0]

    def nodes(self) -> dict[str, Any]:
        return {n["id"]: n for n in walk(rt.build_tree(self.model))}


class TestMixed(Case):
    spec = {"tool-1": 1, "tool-2": 3}

    def test_reducer_keeps_ordered_workbook_lists(self) -> None:
        by_id = {u["unit_id"]: u for u in self.model["units"]}
        self.assertEqual(by_id["u1"]["workbooks"],
                         [f"{sup.PLAYBOOK_DIR}tool-1-1.md"])
        self.assertEqual(by_id["u2"]["workbooks"],
                         [f"{sup.PLAYBOOK_DIR}tool-2-{i}.md" for i in (1, 2, 3)])
        self.assertIsNone(by_id["u2"]["workbook"])

    def test_tree_has_one_node_per_workbook_in_order(self) -> None:
        nodes = self.nodes()
        self.assertEqual(nodes["unit:u1/workbook"]["label"],
                         f"{sup.PLAYBOOK_DIR}tool-1-1.md")
        self.assertNotIn("unit:u1/workbook/1", nodes)
        sub = nodes["unit:u2/subcommand"]
        self.assertEqual([c["id"] for c in sub["children"]],
                         [f"unit:u2/workbook/{i}" for i in (1, 2, 3)])
        self.assertEqual([c["label"] for c in sub["children"]],
                         [f"{sup.PLAYBOOK_DIR}tool-2-{i}.md" for i in (1, 2, 3)])
        self.assertNotIn("unit:u2/workbook", nodes)

    def test_trace_passes_every_invariant_and_counts_workbooks(self) -> None:
        self.assertTrue(all(self.trace["invariants"].values()), self.trace)
        self.assertEqual(self.trace["problems"], [])
        totals = tr.collect(self.repo)["totals"]
        self.assertEqual((totals["subcommands"], totals["workbooks"]), (2, 4))
        multi = next(u for u in self.trace["units"] if u["id"] == "u2")
        self.assertEqual(len(multi["workbooks"]), 3)
        self.assertTrue(multi["workbook_in_brief"])

    def test_sibling_workbook_in_a_brief_is_flagged(self) -> None:
        briefs = [self.repo / rel for rel in
                  next(u for u in self.out["units"] if u["id"] == "u2")["assignments"]]
        briefs[1].write_text(briefs[1].read_text("utf-8")
                             + "\n" + briefs[0].read_text("utf-8"), encoding="utf-8")
        trace = tr.collect(self.repo)["fanouts"][0]
        self.assertFalse(trace["invariants"]["workbook_verbatim"])
        self.assertTrue(any("brief 2/3 also carries workbook of unit u2" in p
                            for p in trace["problems"]), trace["problems"])

    def test_missing_brief_for_one_workbook_is_flagged(self) -> None:
        rel = next(u for u in self.out["units"] if u["id"] == "u2")["assignments"][2]
        (self.repo / rel).unlink()
        trace = tr.collect(self.repo)["fanouts"][0]
        self.assertFalse(trace["invariants"]["workbook_verbatim"])
        unit = next(u for u in trace["units"] if u["id"] == "u2")
        self.assertFalse(unit["workbook_in_brief"])

    def test_workbook_shared_across_units_is_flagged(self) -> None:
        path = self.repo / ".gsd" / "fanout-dispatch" / self.fid / "manifest.json"
        manifest = json.loads(path.read_text("utf-8"))
        shared = manifest["units"][0]["workbooks"][0]
        manifest["units"][1]["workbooks"][2] = shared
        path.write_text(json.dumps(manifest), encoding="utf-8")
        trace = tr.collect(self.repo)["fanouts"][0]
        self.assertFalse(trace["invariants"]["distinct_workbooks"])

    def test_singular_and_plural_disagreement_is_flagged(self) -> None:
        path = self.repo / ".gsd" / "fanout-dispatch" / self.fid / "manifest.json"
        manifest = json.loads(path.read_text("utf-8"))
        manifest["units"][0]["workbook"] = manifest["units"][1]["workbooks"][0]
        path.write_text(json.dumps(manifest), encoding="utf-8")
        trace = tr.collect(self.repo)["fanouts"][0]
        self.assertTrue(any("workbook and workbooks disagree" in p
                            for p in trace["problems"]), trace["problems"])


class TestEventSafety(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)

    def test_unsafe_workbook_in_a_list_drops_the_event(self) -> None:
        for bad in (["ok/a.md", "../escape.md"], ["/abs.md"], ["ok/a.md", ""],
                    "not-a-list", [f"w{i}.md" for i in range(de.MAX_WORKBOOKS + 1)]):
            with self.subTest(workbooks=bad):
                self.assertFalse(de.emit(self.repo, "r1", "unit.bound",
                                         unit_id="u1", subcommand="t", workbooks=bad))
        self.assertEqual(de.load_model(self.repo, "r1")["units"], [])

    def test_historical_singular_events_reduce_to_a_one_item_list(self) -> None:
        self.assertTrue(de.emit(self.repo, "r1", "run.started"))
        self.assertTrue(de.emit(self.repo, "r1", "unit.bound", unit_id="u1",
                                subcommand="t", workbook="docs/a.md"))
        unit = de.load_model(self.repo, "r1")["units"][0]
        self.assertEqual(unit["workbooks"], ["docs/a.md"])
        self.assertEqual(unit["workbook"], "docs/a.md")


class TestFiveByFive(Case):
    spec = {f"tool-{n}": 5 for n in range(1, 6)}

    def test_five_subcommands_each_with_five_workbooks_are_observable(self) -> None:
        nodes = self.nodes()
        workbook_nodes = [n for n in nodes.values() if n["kind"] == "workbook"]
        self.assertEqual(len(workbook_nodes), 25)
        self.assertEqual(len({n["label"] for n in workbook_nodes}), 25)
        for n in range(1, 6):
            sub = nodes[f"unit:u{n}/subcommand"]
            self.assertEqual([c["label"] for c in sub["children"]],
                             [f"{sup.PLAYBOOK_DIR}tool-{n}-{i}.md" for i in range(1, 6)])
        self.assertTrue(all(self.trace["invariants"].values()), self.trace)
        totals = tr.collect(self.repo)["totals"]
        self.assertEqual((totals["subcommands"], totals["workbooks"]), (5, 25))
        html = rt.render_html(self.model)
        for n in range(1, 6):
            self.assertIn(f"{sup.PLAYBOOK_DIR}tool-{n}-5.md", html)


class TestJoinSteps(unittest.TestCase):
    spec = {"tool-1": 1, "tool-2": 3}

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo, self.registry = sup.make_repo(tmp.name, self.spec)
        units = [
            {"id": "u1", "task": "do u1", "tool": "tool-1",
             "verify": "exit 0"},
            {"id": "u2", "task": "do u2", "tool": "tool-2",
             "verify": ["exit 0", "exit 7", "exit 0"]},
        ]
        code, self.out = fd.dispatch(self.repo, self.registry,
                                     {"goal": "g", "units": units})
        self.assertEqual(code, 0, self.out)
        self.fid = self.out["fanout_id"]
        results = sup.results_for(self.fid, self.out["units"], self.registry)
        self.join_code, self.join_out = fd.join(
            self.repo, self.registry, self.fid, results)
        self.assertEqual(self.join_code, 1, self.join_out)

    def _events(self) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = de.read_log(self.repo, self.fid)["events"]
        return events

    def test_join_events_carry_workbooks_and_steps_for_k_multi(self) -> None:
        wbs = [f"{sup.PLAYBOOK_DIR}tool-2-{i}.md" for i in (1, 2, 3)]
        events = [e for e in self._events() if e.get("unit_id") == "u2"]
        failed = [e for e in events if e["type"] == "unit.failed"][-1]
        self.assertEqual(failed["workbooks"], wbs)
        self.assertEqual(failed["steps"], [
            {"workbook": wbs[0], "ok": True},
            {"workbook": wbs[1], "ok": False},
            {"workbook": wbs[2], "ok": True},
        ])
        started = [e for e in events if e["type"] == "unit.started"][-1]
        self.assertEqual(started["workbooks"], wbs)
        self.assertNotIn("steps", started)

    def test_k1_join_events_have_no_steps_key(self) -> None:
        events = [e for e in self._events() if e.get("unit_id") == "u1"]
        succeeded = [e for e in events if e["type"] == "unit.succeeded"][-1]
        self.assertNotIn("steps", succeeded)
        self.assertIsNone(succeeded["workbooks"])
        unit = de.load_model(self.repo, self.fid)["units"]
        by_id = {u["unit_id"]: u for u in unit}
        self.assertIsNone(by_id["u1"]["steps"])

    def test_reducer_and_runtree_show_per_workbook_status(self) -> None:
        model = de.load_model(self.repo, self.fid)
        by_id = {u["unit_id"]: u for u in model["units"]}
        self.assertEqual(by_id["u2"]["status"], "failed")
        self.assertEqual([s["ok"] for s in by_id["u2"]["steps"]],
                         [True, False, True])
        nodes = {n["id"]: n for n in walk(rt.build_tree(model))}
        self.assertEqual(nodes["unit:u2"]["status"], "failed")
        self.assertEqual(nodes["unit:u2/subcommand"]["status"], "failed")
        self.assertEqual(
            [nodes[f"unit:u2/workbook/{i}"]["status"] for i in (1, 2, 3)],
            ["succeeded", "failed", "succeeded"])
        self.assertEqual(nodes["unit:u1/workbook"]["status"], "succeeded")

    def test_trace_steps_invariant_passes_on_real_join(self) -> None:
        trace = tr.collect(self.repo)["fanouts"][0]
        self.assertTrue(trace["invariants"]["steps_consistent"], trace)


if __name__ == "__main__":
    unittest.main()
