#!/usr/bin/env python3
"""Build a deterministic import graph over a Python tree (graphify-lite).

Graph design
------------
``build`` walks a Python tree with the stdlib ``ast`` parser and writes
one JSON graph (default ``<root>/.planning/graphs/graph.json``)::

    {"nodes": [{"id": ..., "kind": "module", "path": ...}, ...],
     "edges": [{"from": ..., "to": ..., "kind": "imports"}, ...],
     "generated_from": {"root": ..., "file_count": ...}}

* One ``module`` node per ``.py`` file.  The node ``id`` is the dotted
  module name derived from the root-relative path (``pkg/b.py`` ->
  ``pkg.b``; ``pkg/__init__.py`` -> ``pkg``) and ``path`` is that
  root-relative POSIX path.
* Imports that do not resolve to a file inside the tree -- stdlib and
  third-party alike -- become ``external`` nodes
  (``{"id": ..., "kind": "module", "path": null, "external": true}``).
  They are never resolved to filesystem paths.  An external resolution
  whose id happens to name a module in the tree (a beyond-top-level
  relative import such as ``from .. import d`` in ``pkg/c.py`` when a
  top-level ``d`` exists) is *not* recorded as an internal edge to that
  module: node ids are unique, so it cannot share the internal node's
  id, and no edge is emitted for it (see ``build_graph``).
* Edges are ``imports`` only.  Call edges are the stretch goal and are
  omitted rather than faked in v4, so no ``symbol`` nodes are emitted
  either; the ``kind`` field reserves ``symbol`` for that future leg.
* ``from X import Y`` edges point at module ``X`` unless ``X.Y`` is
  itself a module in the tree (a submodule import), in which case they
  point at ``X.Y``.  Relative imports resolve against the importing
  file's package.  The longest resolvable dotted prefix wins, so
  ``import pkg.sub`` still edges to ``pkg`` if ``sub`` is only an
  attribute of the package.  Duplicate edges collapse to one.

Determinism: files are visited in sorted order, nodes are sorted by
``id``, edges by ``(from, to, kind)``, duplicate module ids keep the
first file in sorted order, and there are no timestamps.  Hidden
directories/files and ``__pycache__`` are skipped.  A file that fails
to parse still contributes its module node (counted in ``file_count``)
but no edges.

Subcommands print JSON to stdout; errors print a JSON object to stderr
and exit 2.  ``build`` prints the graph it wrote.  ``query`` reads a
graph file back (whole graph, or one node plus its touching edges with
``--id``; alias ``status``).  ``diff OLD NEW`` compares node id sets
and edge ``(from, to, kind)`` sets, printing sorted
``added_*``/``removed_*`` lists and exiting 0 when identical, 1 when
the graphs differ.  ``--self-test`` runs the tempfile-fixture check.
No network, stdlib only.
"""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_OUT_REL = ".planning/graphs/graph.json"
SKIP_DIR_NAMES = {"__pycache__"}


def module_id_for(rel_posix: str) -> str:
    """Dotted module id for a root-relative ``.py`` path."""
    stem = rel_posix[: -len(".py")] if rel_posix.endswith(".py") else rel_posix
    parts = stem.split("/")
    if parts[-1] == "__init__" and len(parts) > 1:
        parts = parts[:-1]
    return ".".join(parts)


def _package_parts(rel_posix: str) -> list[str]:
    """Package (anchor) parts for relative-import resolution."""
    directory = rel_posix.rsplit("/", 1)[0] if "/" in rel_posix else ""
    parts = directory.split("/") if directory else []
    if rel_posix.rsplit("/", 1)[-1] == "__init__.py":
        # An __init__ module *is* its package.
        parts = module_id_for(rel_posix).split(".")
    return parts


def _discover(root: Path) -> list[tuple[str, Path]]:
    """All ``.py`` files under root as (relative POSIX path, path), sorted."""
    found: list[tuple[str, Path]] = []
    for path in root.rglob("*.py"):
        if not path.is_file():
            continue
        try:
            rel = path.relative_to(root)
        except ValueError:
            continue
        if any(part in SKIP_DIR_NAMES or part.startswith(".") for part in rel.parts):
            continue
        found.append((rel.as_posix(), path))
    found.sort(key=lambda item: item[0])
    return found


def _longest_internal(dotted: str, modules: dict[str, str]) -> str | None:
    parts = dotted.split(".")
    for end in range(len(parts), 0, -1):
        candidate = ".".join(parts[:end])
        if candidate in modules:
            return candidate
    return None


def _resolve_import(
    dotted: str, modules: dict[str, str]
) -> tuple[str, bool]:
    """Resolve ``import dotted`` to (target id, is_external)."""
    internal = _longest_internal(dotted, modules)
    if internal is not None:
        return internal, False
    return dotted, True


def _resolve_from(
    node: ast.ImportFrom,
    alias_name: str,
    package_parts: list[str],
    modules: dict[str, str],
) -> tuple[str, bool] | None:
    """Resolve one ``from ... import alias_name`` to (target, is_external)."""
    level = node.level or 0
    base = node.module or ""
    underflow = False
    if level:
        depth = level - 1
        if depth >= len(package_parts):
            underflow = True
        else:
            anchor = package_parts[: len(package_parts) - depth]
            base = ".".join([*anchor, *base.split(".")]) if base else ".".join(anchor)
    if alias_name == "*":
        candidate = base
    else:
        candidate = f"{base}.{alias_name}" if base else alias_name
    if underflow:
        return (candidate or alias_name, True) if candidate else None
    if candidate and candidate in modules:
        return candidate, False
    if base and base in modules:
        return base, False
    internal = _longest_internal(candidate, modules) if candidate else None
    if internal is not None:
        return internal, False
    # External: depend on the module named in the ``from`` clause, not
    # on the imported attribute (``from pathlib import Path`` -> pathlib).
    target = base or candidate
    return (target, True) if target else None


def build_graph(root: Path) -> dict[str, Any]:
    """Import graph for the Python tree at ``root`` (deterministic)."""
    root_path = Path(root)
    if not root_path.is_dir():
        raise NotADirectoryError(f"root is not a directory: {root_path}")
    files = _discover(root_path)

    modules: dict[str, str] = {}
    for rel_posix, _path in files:
        modules.setdefault(module_id_for(rel_posix), rel_posix)

    edge_set: set[tuple[str, str, str]] = set()
    external_ids: set[str] = set()
    for rel_posix, path in files:
        source_id = module_id_for(rel_posix)
        package_parts = _package_parts(rel_posix)
        try:
            tree = ast.parse(path.read_bytes(), filename=rel_posix)
        except (OSError, SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            targets: list[tuple[str, bool]] = []
            if isinstance(node, ast.Import):
                targets = [_resolve_import(alias.name, modules) for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                resolved = [
                    _resolve_from(node, alias.name, package_parts, modules)
                    for alias in node.names
                ]
                targets = [item for item in resolved if item is not None]
            for target, is_external in targets:
                if not target:
                    continue
                if is_external and target in modules:
                    # F-23: external resolutions (e.g. beyond-top-level
                    # underflow from _resolve_from) whose id collides with
                    # a real module must not become a plain internal edge
                    # to that module. Node ids are unique, so the external
                    # target cannot be marked by reusing the internal
                    # node's id; omit the edge instead of fabricating a
                    # namespaced id. Non-colliding external targets keep
                    # the usual external-node representation below.
                    continue
                edge_set.add((source_id, target, "imports"))
                if is_external:
                    external_ids.add(target)

    nodes: list[dict[str, Any]] = [
        {"id": module_id, "kind": "module", "path": rel_posix}
        for module_id, rel_posix in modules.items()
    ]
    nodes.extend(
        {"id": module_id, "kind": "module", "path": None, "external": True}
        for module_id in external_ids
    )
    nodes.sort(key=lambda item: item["id"])
    edges = [
        {"from": source, "to": target, "kind": kind}
        for source, target, kind in sorted(edge_set)
    ]
    return {
        "nodes": nodes,
        "edges": edges,
        "generated_from": {"root": str(root_path), "file_count": len(files)},
    }


def _canonical(graph: dict[str, Any]) -> dict[str, Any]:
    """Re-emit a loaded graph with sorted, de-duplicated nodes/edges."""
    if not isinstance(graph, dict):
        raise ValueError("graph must be a JSON object")
    raw_nodes = graph.get("nodes", [])
    raw_edges = graph.get("edges", [])
    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        raise ValueError("graph nodes and edges must be arrays")
    nodes_by_id: dict[str, dict[str, Any]] = {}
    for raw in raw_nodes:
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
            raise ValueError("each node must be an object with a string id")
        node = {
            "id": raw["id"],
            "kind": raw.get("kind", "module"),
            "path": raw.get("path"),
        }
        if raw.get("external") is True:
            node["external"] = True
        nodes_by_id.setdefault(node["id"], node)
    edge_set: set[tuple[str, str, str]] = set()
    for raw in raw_edges:
        if (
            not isinstance(raw, dict)
            or not isinstance(raw.get("from"), str)
            or not isinstance(raw.get("to"), str)
            or not isinstance(raw.get("kind", "imports"), str)
        ):
            raise ValueError(
                "each edge must be an object with string from/to/kind"
            )
        edge_set.add((raw["from"], raw["to"], raw.get("kind", "imports")))
    generated = graph.get("generated_from")
    if not isinstance(generated, dict):
        generated = {"root": "", "file_count": 0}
    return {
        "nodes": [nodes_by_id[key] for key in sorted(nodes_by_id)],
        "edges": [
            {"from": source, "to": target, "kind": kind}
            for source, target, kind in sorted(edge_set)
        ],
        "generated_from": {
            "root": generated.get("root", ""),
            "file_count": generated.get("file_count", 0),
        },
    }


def load_graph(path: Path) -> dict[str, Any]:
    """Load and canonicalize a graph JSON file."""
    return _canonical(json.loads(Path(path).read_text(encoding="utf-8")))


def query_graph(graph: dict[str, Any], node_id: str | None = None) -> dict[str, Any]:
    """Whole canonical graph, or one node with its outgoing/incoming edges."""
    canonical = _canonical(graph)
    if node_id is None:
        return canonical
    for node in canonical["nodes"]:
        if node["id"] == node_id:
            break
    else:
        raise KeyError(node_id)
    return {
        "node": node,
        "outgoing": [e for e in canonical["edges"] if e["from"] == node_id],
        "incoming": [e for e in canonical["edges"] if e["to"] == node_id],
    }


def _edge_tuples(graph: dict[str, Any]) -> set[tuple[str, str, str]]:
    return {(e["from"], e["to"], e["kind"]) for e in _canonical(graph)["edges"]}


def _edge_dicts(tuples: set[tuple[str, str, str]]) -> list[dict[str, Any]]:
    return [
        {"from": source, "to": target, "kind": kind}
        for source, target, kind in sorted(tuples)
    ]


def diff_graphs(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Node/edge id-set difference from ``old`` to ``new``."""
    old_nodes = {n["id"] for n in _canonical(old)["nodes"]}
    new_nodes = {n["id"] for n in _canonical(new)["nodes"]}
    old_edges = _edge_tuples(old)
    new_edges = _edge_tuples(new)
    return {
        "added_nodes": sorted(new_nodes - old_nodes),
        "removed_nodes": sorted(old_nodes - new_nodes),
        "added_edges": _edge_dicts(new_edges - old_edges),
        "removed_edges": _edge_dicts(old_edges - new_edges),
    }


def _dump(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2) + "\n"


def _fail(message: str) -> int:
    print(json.dumps({"error": message}), file=sys.stderr)
    return 2


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        (root / "pkg").mkdir(parents=True)
        (root / "a.py").write_text("import b\nfrom b import helper\n", encoding="utf-8")
        (root / "b.py").write_text(
            "import json\nfrom pathlib import Path\n", encoding="utf-8"
        )
        (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
        (root / "pkg" / "c.py").write_text(
            "from . import d\nimport os\nimport requests\n", encoding="utf-8"
        )
        (root / "pkg" / "d.py").write_text("", encoding="utf-8")

        graph = build_graph(root)
        expect(
            [n["id"] for n in graph["nodes"]]
            == ["a", "b", "json", "os", "pathlib", "pkg", "pkg.c", "pkg.d", "requests"],
            "build: exact sorted node ids",
        )
        expect(
            {(e["from"], e["to"], e["kind"]) for e in graph["edges"]}
            == {
                ("a", "b", "imports"),
                ("b", "json", "imports"),
                ("b", "pathlib", "imports"),
                ("pkg.c", "pkg.d", "imports"),
                ("pkg.c", "os", "imports"),
                ("pkg.c", "requests", "imports"),
            },
            "build: exact edge set (relative + from-imports resolved)",
        )
        by_id = {n["id"]: n for n in graph["nodes"]}
        expect(
            by_id["json"]["path"] is None
            and by_id["json"].get("external") is True
            and by_id["requests"]["path"] is None
            and "external" not in by_id["a"],
            "build: stdlib/third-party marked external, never resolved",
        )
        expect(
            graph["generated_from"] == {"root": str(root), "file_count": 5}
            and _dump(build_graph(root)) == _dump(graph),
            "build: generated_from + byte-identical rebuild",
        )

        out_path = root / DEFAULT_OUT_REL
        proc = subprocess.run(
            [sys.executable, str(script), "build", str(root), "--out", str(out_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(
            proc.returncode == 0
            and json.loads(proc.stdout) == graph
            and json.loads(out_path.read_text(encoding="utf-8")) == graph,
            "cli-build: stdout and written file are the graph",
        )

        proc = subprocess.run(
            [sys.executable, str(script), "query", str(out_path), "--id", "b"],
            capture_output=True,
            text=True,
            check=False,
        )
        viewed = json.loads(proc.stdout) if proc.returncode == 0 else {}
        expect(
            proc.returncode == 0
            and viewed.get("node", {}).get("id") == "b"
            and viewed.get("incoming") == [{"from": "a", "to": "b", "kind": "imports"}]
            and [e["to"] for e in viewed.get("outgoing", [])] == ["json", "pathlib"],
            "cli-query: --id returns node with touching edges",
        )

        changed = json.loads(json.dumps(graph))
        changed["nodes"] = changed["nodes"][:-1]  # drop requests (sorted last)
        changed["edges"] = [e for e in changed["edges"] if e["to"] != "requests"]
        changed_path = Path(tmp) / "changed.json"
        changed_path.write_text(_dump(changed), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(script), "diff", str(out_path), str(changed_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        delta = json.loads(proc.stdout) if proc.stdout else {}
        expect(
            proc.returncode == 1
            and delta.get("removed_nodes") == ["requests"]
            and delta.get("removed_edges")
            == [{"from": "pkg.c", "to": "requests", "kind": "imports"}]
            and delta.get("added_nodes") == []
            and delta.get("added_edges") == [],
            "cli-diff: exit 1 with exact removed sets",
        )
        proc = subprocess.run(
            [sys.executable, str(script), "diff", str(out_path), str(out_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        delta = json.loads(proc.stdout) if proc.stdout else {}
        expect(
            proc.returncode == 0
            and delta.get("added_nodes") == []
            and delta.get("removed_nodes") == []
            and delta.get("added_edges") == []
            and delta.get("removed_edges") == [],
            "cli-diff: identical graphs exit 0, empty delta",
        )

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Deterministic ast import graph over a Python tree.",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    subparsers = parser.add_subparsers(dest="command")

    build_parser = subparsers.add_parser(
        "build", help="build the import graph for a Python tree and write JSON"
    )
    build_parser.add_argument(
        "root", nargs="?", default=".", help="Python tree root (default: cwd)"
    )
    build_parser.add_argument(
        "--out",
        default=None,
        help=f"output JSON path (default: <root>/{DEFAULT_OUT_REL})",
    )

    query_parser = subparsers.add_parser(
        "query", aliases=["status"], help="read a graph JSON file back"
    )
    query_parser.add_argument("graph", help="graph JSON file to read")
    query_parser.add_argument(
        "--id", default=None, help="show only this node and its touching edges"
    )

    diff_parser = subparsers.add_parser(
        "diff", help="compare two graph files by node/edge id sets"
    )
    diff_parser.add_argument("old", help="base graph JSON file")
    diff_parser.add_argument("new", help="new graph JSON file")

    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if args.command is None:
        parser.print_help(sys.stderr)
        return 2

    try:
        if args.command == "build":
            graph = build_graph(Path(args.root))
            out_path = (
                Path(args.out)
                if args.out
                else Path(args.root) / DEFAULT_OUT_REL
            )
            if out_path.parent != Path(""):
                out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(_dump(graph), encoding="utf-8", newline="\n")
            sys.stdout.write(_dump(graph))
            return 0
        if args.command in ("query", "status"):
            try:
                viewed = query_graph(load_graph(Path(args.graph)), args.id)
            except KeyError as exc:
                return _fail(f"unknown node id: {exc.args[0]}")
            sys.stdout.write(_dump(viewed))
            return 0
        # diff
        delta = diff_graphs(
            load_graph(Path(args.old)), load_graph(Path(args.new))
        )
        sys.stdout.write(_dump(delta))
        differing = any(delta[key] for key in delta)
        return 1 if differing else 0
    except (OSError, ValueError) as exc:
        return _fail(str(exc))


if __name__ == "__main__":
    sys.exit(main())
