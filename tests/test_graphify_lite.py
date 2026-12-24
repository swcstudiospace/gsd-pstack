"""Stdlib unittest suite for omp-plugin/scripts/graphify_lite.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
no network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_graphify_lite
"""

import ast
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from collections.abc import Iterable, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "graphify_lite.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("graphify_lite_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


graphify_lite = _load()


class GraphifyLiteCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_ab_tree(self) -> None:
        """a imports b; b imports stdlib only (acceptance fixture)."""
        self.write("a.py", "import b\nfrom b import helper\n")
        self.write("b.py", "import json\nfrom pathlib import Path\n")

    def run_main(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = graphify_lite.main(argv)
        return code, out.getvalue(), err.getvalue()


class TestAcceptanceTree(GraphifyLiteCase):
    def test_exact_node_and_edge_sets_with_external_marking(self) -> None:
        self.write_ab_tree()
        graph = graphify_lite.build_graph(self.root)
        self.assertEqual(
            graph["nodes"],
            [
                {"id": "a", "kind": "module", "path": "a.py"},
                {"id": "b", "kind": "module", "path": "b.py"},
                {"id": "json", "kind": "module", "path": None, "external": True},
                {"id": "pathlib", "kind": "module", "path": None, "external": True},
            ],
        )
        self.assertEqual(
            graph["edges"],
            [
                {"from": "a", "to": "b", "kind": "imports"},
                {"from": "b", "to": "json", "kind": "imports"},
                {"from": "b", "to": "pathlib", "kind": "imports"},
            ],
        )
        self.assertEqual(
            graph["generated_from"],
            {"root": str(self.root), "file_count": 2},
        )

    def test_stdlib_and_third_party_external_never_resolved_to_paths(self) -> None:
        self.write("m.py", "import os\nimport requests\nimport pkg.sub\n")
        self.write("pkg/__init__.py", "")
        self.write("pkg/sub.py", "")
        graph = graphify_lite.build_graph(self.root)
        by_id = {node["id"]: node for node in graph["nodes"]}
        for external_id in ("os", "requests"):
            self.assertIsNone(by_id[external_id]["path"])
            self.assertTrue(by_id[external_id]["external"])
        self.assertEqual(by_id["pkg.sub"]["path"], "pkg/sub.py")
        self.assertNotIn("external", by_id["pkg.sub"])
        self.assertEqual(
            {(e["from"], e["to"]) for e in graph["edges"]},
            {("m", "os"), ("m", "requests"), ("m", "pkg.sub")},
        )


class TestResolution(GraphifyLiteCase):
    def test_relative_and_from_submodule_imports(self) -> None:
        self.write("pkg/__init__.py", "")
        self.write("pkg/c.py", "from . import d\nfrom .d import thing\n")
        self.write("pkg/d.py", "thing = 1\n")
        graph = graphify_lite.build_graph(self.root)
        self.assertEqual(
            [node["id"] for node in graph["nodes"]], ["pkg", "pkg.c", "pkg.d"]
        )
        self.assertEqual(
            graph["edges"],
            [{"from": "pkg.c", "to": "pkg.d", "kind": "imports"}],
        )

    def test_beyond_top_level_from_import_is_external_not_internal(self) -> None:
        # F-6: 'from .. import d' in pkg/c.py (depth == len(package_parts))
        # is beyond-top-level underflow, not absolute 'd'.
        beyond = ast.ImportFrom(
            module=None, names=[ast.alias(name="d", asname=None)], level=2)
        modules = {"d": "d.py", "pkg": "pkg/__init__.py", "pkg.c": "pkg/c.py"}
        self.assertEqual(
            graphify_lite._resolve_from(beyond, "d", ["pkg"], modules),
            ("d", True),
        )
        # Sanity: 'from . import x' in pkg/c.py still resolves internal pkg.x.
        relative = ast.ImportFrom(
            module=None, names=[ast.alias(name="x", asname=None)], level=1)
        self.assertEqual(
            graphify_lite._resolve_from(
                relative, "x", ["pkg"], {"pkg.x": "pkg/x.py"}),
            ("pkg.x", False),
        )
        # Graph-level underflow outcome shape: external node, no internal
        # resolution; the '.' import stays an internal pkg.x edge.
        self.write("pkg/__init__.py", "")
        self.write("pkg/c.py", "from .. import d\nfrom . import x\n")
        self.write("pkg/x.py", "")
        graph = graphify_lite.build_graph(self.root)
        by_id = {node["id"]: node for node in graph["nodes"]}
        self.assertTrue(by_id["d"]["external"])
        self.assertIsNone(by_id["d"]["path"])
        self.assertEqual(by_id["pkg.x"]["path"], "pkg/x.py")
        self.assertIn(
            {"from": "pkg.c", "to": "pkg.x", "kind": "imports"},
            graph["edges"],
        )

    def test_beyond_top_level_import_colliding_with_module_is_not_internal_edge(self) -> None:
        # F-23 chosen semantics: when _resolve_from flags a resolution
        # external but its id collides with a real module in the tree
        # (beyond-top-level 'from .. import d' in pkg/c.py while a
        # top-level 'd' module exists), build_graph omits the edge
        # entirely -- it must not record a plain internal pkg.c -> d
        # edge, and the internal 'd' node is not re-marked external
        # (node ids are unique). Non-colliding externals keep the
        # external-node representation (see the F-6 test above).
        self.write("d.py", "thing = 1\n")
        self.write("pkg/__init__.py", "")
        self.write("pkg/c.py", "from .. import d\nfrom . import e\n")
        self.write("pkg/e.py", "")
        graph = graphify_lite.build_graph(self.root)
        by_id = {node["id"]: node for node in graph["nodes"]}
        self.assertEqual([node["id"] for node in graph["nodes"]],
                         ["d", "pkg", "pkg.c", "pkg.e"])
        self.assertEqual(by_id["d"]["path"], "d.py")
        self.assertNotIn("external", by_id["d"])
        # Sane relative import still resolves internally; the erroneous
        # beyond-top-level import contributes no edge at all.
        self.assertEqual(
            graph["edges"],
            [{"from": "pkg.c", "to": "pkg.e", "kind": "imports"}],
        )
        self.assertEqual(by_id["pkg.e"]["path"], "pkg/e.py")

    def test_import_of_attribute_falls_back_to_package(self) -> None:
        self.write("pkg/__init__.py", "sub = 1\n")
        self.write("m.py", "import pkg.sub\n")
        graph = graphify_lite.build_graph(self.root)
        self.assertEqual(
            graph["edges"], [{"from": "m", "to": "pkg", "kind": "imports"}]
        )

    def test_nested_function_imports_count(self) -> None:
        self.write("a.py", "def f():\n    import b\n")
        self.write("b.py", "")
        graph = graphify_lite.build_graph(self.root)
        self.assertEqual(
            graph["edges"], [{"from": "a", "to": "b", "kind": "imports"}]
        )

    def test_unparsable_file_is_node_without_edges(self) -> None:
        self.write("broken.py", "def broken(:\n")
        self.write("ok.py", "import broken\n")
        graph = graphify_lite.build_graph(self.root)
        self.assertEqual(
            [node["id"] for node in graph["nodes"]], ["broken", "ok"]
        )
        self.assertEqual(
            graph["edges"], [{"from": "ok", "to": "broken", "kind": "imports"}]
        )
        self.assertEqual(graph["generated_from"]["file_count"], 2)

    def test_hidden_and_pycache_files_skipped(self) -> None:
        self.write("a.py", "")
        self.write(".hidden/b.py", "import a\n")
        self.write("__pycache__/c.py", "import a\n")
        graph = graphify_lite.build_graph(self.root)
        self.assertEqual([node["id"] for node in graph["nodes"]], ["a"])
        self.assertEqual(graph["generated_from"]["file_count"], 1)

    def test_missing_root_raises(self) -> None:
        with self.assertRaises(NotADirectoryError):
            graphify_lite.build_graph(Path(self._tmp.name) / "nope")


class TestDeterminism(GraphifyLiteCase):
    def test_byte_identical_rebuild_and_sorted_output(self) -> None:
        self.write_ab_tree()
        first = graphify_lite.build_graph(self.root)
        second = graphify_lite.build_graph(self.root)
        self.assertEqual(json.dumps(first, indent=2), json.dumps(second, indent=2))
        node_ids = [node["id"] for node in first["nodes"]]
        edge_keys = [(e["from"], e["to"], e["kind"]) for e in first["edges"]]
        self.assertEqual(node_ids, sorted(node_ids))
        self.assertEqual(edge_keys, sorted(edge_keys))


class TestQuery(GraphifyLiteCase):
    def test_query_whole_graph_canonicalizes_order(self) -> None:
        self.write_ab_tree()
        graph = graphify_lite.build_graph(self.root)
        shuffled = {
            "nodes": list(reversed(graph["nodes"])),
            "edges": list(reversed(graph["edges"]))
            + [graph["edges"][0]],  # duplicate collapses
            "generated_from": graph["generated_from"],
        }
        self.assertEqual(graphify_lite.query_graph(shuffled), graph)

    def test_query_by_id_touching_edges(self) -> None:
        self.write_ab_tree()
        viewed = graphify_lite.query_graph(
            graphify_lite.build_graph(self.root), "b"
        )
        self.assertEqual(
            viewed["node"], {"id": "b", "kind": "module", "path": "b.py"}
        )
        self.assertEqual(
            viewed["incoming"], [{"from": "a", "to": "b", "kind": "imports"}]
        )
        self.assertEqual(
            viewed["outgoing"],
            [
                {"from": "b", "to": "json", "kind": "imports"},
                {"from": "b", "to": "pathlib", "kind": "imports"},
            ],
        )

    def test_query_unknown_id_raises(self) -> None:
        self.write_ab_tree()
        with self.assertRaises(KeyError):
            graphify_lite.query_graph(graphify_lite.build_graph(self.root), "nope")


class TestCanonicalValidation(GraphifyLiteCase):
    def test_non_string_edge_kind_raises_value_error(self) -> None:
        graph = {
            "nodes": [{"id": "a"}],
            "edges": [{"from": "a", "to": "b", "kind": []}],
            "generated_from": {"root": "", "file_count": 0},
        }
        with self.assertRaises(ValueError):
            graphify_lite._canonical(graph)


class TestDiff(GraphifyLiteCase):
    def _graph(self, nodes: Sequence[str], edges: Iterable[tuple[str, str]]) -> dict[str, Any]:
        return {
            "nodes": [{"id": n, "kind": "module", "path": f"{n}.py"} for n in nodes],
            "edges": [
                {"from": f, "to": t, "kind": "imports"} for f, t in edges
            ],
            "generated_from": {"root": "r", "file_count": len(nodes)},
        }

    def test_diff_added_and_removed_by_id_sets(self) -> None:
        old = self._graph(["a", "b"], [("a", "b")])
        new = self._graph(["a", "c"], [("a", "c")])
        self.assertEqual(
            graphify_lite.diff_graphs(old, new),
            {
                "added_nodes": ["c"],
                "removed_nodes": ["b"],
                "added_edges": [{"from": "a", "to": "c", "kind": "imports"}],
                "removed_edges": [{"from": "a", "to": "b", "kind": "imports"}],
            },
        )

    def test_diff_identical_is_empty(self) -> None:
        graph = self._graph(["a"], [])
        self.assertEqual(
            graphify_lite.diff_graphs(graph, graph),
            {
                "added_nodes": [],
                "removed_nodes": [],
                "added_edges": [],
                "removed_edges": [],
            },
        )

    def test_cli_diff_exit_codes(self) -> None:
        old_path = self.write("old.json", json.dumps(self._graph(["a", "b"], [("a", "b")])))
        new_path = self.write("new.json", json.dumps(self._graph(["a"], [])))
        code, out, _err = self.run_main(["diff", str(old_path), str(new_path)])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["removed_nodes"], ["b"])
        code, out, _err = self.run_main(["diff", str(old_path), str(old_path)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["added_nodes"], [])


class TestCli(GraphifyLiteCase):
    def test_build_default_out_under_root_planning_graphs(self) -> None:
        self.write_ab_tree()
        code, out, _err = self.run_main(["build", str(self.root)])
        self.assertEqual(code, 0)
        written = self.root / ".planning" / "graphs" / "graph.json"
        self.assertTrue(written.is_file())
        self.assertEqual(json.loads(written.read_text(encoding="utf-8")), json.loads(out))
        self.assertEqual(json.loads(out), graphify_lite.build_graph(self.root))

    def test_build_explicit_out(self) -> None:
        self.write_ab_tree()
        out_path = Path(self._tmp.name) / "g.json"
        code, _out, _err = self.run_main(
            ["build", str(self.root), "--out", str(out_path)]
        )
        self.assertEqual(code, 0)
        self.assertTrue(out_path.is_file())

    def test_query_cli_and_status_alias(self) -> None:
        self.write_ab_tree()
        graph_path = Path(self._tmp.name) / "g.json"
        code, _out, _err = self.run_main(
            ["build", str(self.root), "--out", str(graph_path)]
        )
        self.assertEqual(code, 0)
        for verb in ("query", "status"):
            code, out, _err = self.run_main([verb, str(graph_path), "--id", "json"])
            self.assertEqual(code, 0)
            viewed = json.loads(out)
            self.assertEqual(viewed["node"]["id"], "json")
            self.assertTrue(viewed["node"]["external"])
            self.assertEqual(
                viewed["incoming"],
                [{"from": "b", "to": "json", "kind": "imports"}],
            )
            self.assertEqual(viewed["outgoing"], [])

    def test_query_unknown_id_exit_2(self) -> None:
        self.write_ab_tree()
        graph_path = Path(self._tmp.name) / "g.json"
        self.run_main(["build", str(self.root), "--out", str(graph_path)])
        code, out, err = self.run_main(["query", str(graph_path), "--id", "nope"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("nope", json.loads(err)["error"])

    def test_malformed_graph_exit_2(self) -> None:
        bad = self.write("bad.json", '{"nodes": [{"kind": "module"}], "edges": []}')
        code, out, err = self.run_main(["query", str(bad)])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("error", json.loads(err))

    def test_no_subcommand_exit_2(self) -> None:
        code, _out, _err = self.run_main([])
        self.assertEqual(code, 2)

    def test_self_test_passes(self) -> None:
        self.assertEqual(graphify_lite._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
