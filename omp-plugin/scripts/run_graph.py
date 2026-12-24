#!/usr/bin/env python3
"""Graph-native run model for Core runs (Core 40 F21).

Builds a queryable graph over the runner's run records in a repo's
Core state tree, so a run can be asked for as a graph -- its phase
path through the lifecycle and the provenance of its verdict --
instead of as one flat JSON file.

Graph shape
    Nodes (id, kind, attrs)::

        run:<run_id>        the run (tool, status, selection mode)
        tool:<name>         the tool the run executes
        state:<status>      a lifecycle state the run has occupied
        workbook:<leg>      the verification leg a verdict cites
        evidence:<n>:<ref>  one verdict check's evidence: a command
                            (ref = the command line) or an artefact
                            (ref = the repo-relative path)

    Edges (from, to, kind, attrs)::

        EXECUTES     run -> tool
        TRAVERSED    run -> state   (seq, from_state, at)
        VERIFIED_BY  run -> workbook (verdict result)
        EVIDENCED_BY run -> evidence (check name)

Query
    query_run() returns one run's subgraph plus the two first-class
    answers the matrix asks for: phase_path (the ordered states from
    the record's own transition list) and verdict_provenance (result,
    leg, and per-check evidence; artefact evidence is resolved
    against the repo and digested with sha256 when the file exists).

Reading is all this module does: it never writes run state. Records
that cannot be read or parsed (permissions, corruption, unknown
shape) are reported under "skipped" with the reason and left alone;
one bad record never blocks the graph.

Standard library only, like the rest of the Core tooling. Exit codes:
0 ok, 1 query/build failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lifecycle_fsm  # noqa: E402
import runner  # noqa: E402


def _validate_record(record: dict[str, Any]) -> None:
    """Raise ValueError unless ``record`` has the runner shape the graph assumes."""
    transitions = record.get("transitions")
    if transitions is not None:
        if not isinstance(transitions, list) or not all(
            isinstance(item, dict) and "to" in item for item in transitions
        ):
            raise ValueError("malformed transitions (expected list of {to, ...})")
    selection = record.get("selection")
    if selection is not None and not isinstance(selection, dict):
        raise ValueError("malformed selection (expected object or null)")
    verdict = record.get("verdict")
    if verdict is not None:
        if not isinstance(verdict, dict):
            raise ValueError("malformed verdict (expected object or null)")
        checks = verdict.get("checks")
        if checks is not None and (
            not isinstance(checks, list) or not all(isinstance(c, dict) for c in checks)
        ):
            raise ValueError("malformed verdict checks (expected list of objects)")
        if isinstance(checks, list):
            for check in checks:
                evidence = check.get("evidence")
                if evidence is not None and not isinstance(evidence, dict):
                    raise ValueError("malformed check evidence (expected object)")


def _records(repo: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """All parseable runner run records + the skipped-file report."""
    base = runner.assert_state_path(repo, Path(".gsd"))
    records: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    if not base.is_dir():
        return records, skipped
    for path in sorted(base.glob("*/runs/*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(record, dict) or "run_id" not in record or "status" not in record:
                raise ValueError("not a runner run record (missing run_id/status)")
            _validate_record(record)
            record["_path"] = str(path)
            records.append(record)
        except (OSError, ValueError) as exc:
            skipped.append({"path": str(path), "error": str(exc)})
    return records, skipped


def _evidence_node(repo: Path, run_id: str, index: int, check: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """(node, provenance entry) for one verdict check's evidence."""
    evidence = check.get("evidence") or {}
    if "command" in evidence:
        ref = str(evidence["command"])
        node = {
            "id": f"evidence:{run_id}:{index}:{ref}",
            "kind": "evidence",
            "evidence_kind": "command",
            "ref": ref,
            "exit_code": evidence.get("exit_code"),
        }
        provenance = {
            "check": check.get("name"),
            "kind": "command",
            "ref": ref,
            "exit_code": evidence.get("exit_code"),
        }
        return node, provenance
    artefact = evidence.get("artefact")
    if not isinstance(artefact, str) or not artefact:
        node = {
            "id": f"evidence:{run_id}:{index}:missing",
            "kind": "evidence",
            "evidence_kind": "missing",
            "ref": None,
            "exists": False,
            "digest": None,
        }
        provenance = {
            "check": check.get("name"),
            "kind": "missing",
            "ref": None,
            "exists": False,
            "digest": None,
        }
        return node, provenance
    ref = artefact
    exists = False
    digest = None
    try:
        repo_root = repo.resolve()
        target = (repo_root / ref).resolve()
        inside_repo = target == repo_root or repo_root in target.parents
        exists = inside_repo and target.is_file()
        if exists:
            h = hashlib.sha256()
            with target.open("rb") as fh:
                for chunk in iter(lambda: fh.read(65536), b""):
                    h.update(chunk)
            digest = h.hexdigest()
    except (OSError, RuntimeError, ValueError):
        exists = False
        digest = None
    node = {
        "id": f"evidence:{run_id}:{index}:{ref}",
        "kind": "evidence",
        "evidence_kind": "artefact",
        "ref": ref,
        "exists": exists,
        "digest": digest,
    }
    provenance = {
        "check": check.get("name"),
        "kind": "artefact",
        "ref": ref,
        "exists": exists,
        "digest": digest,
    }
    return node, provenance


def _run_subgraph(repo: Path, record: dict[str, Any]) -> dict[str, Any]:
    """Nodes/edges for one record + its phase path and provenance."""
    run_id = record["run_id"]
    run_node = f"run:{run_id}"
    nodes: dict[str, dict[str, Any]] = {
        run_node: {
            "id": run_node,
            "kind": "run",
            "tool": record.get("tool"),
            "status": record.get("status"),
            "selection_mode": (record.get("selection") or {}).get("mode"),
        }
    }
    edges: list[dict[str, Any]] = []

    def add_node(node: dict[str, Any]) -> str:
        nodes.setdefault(node["id"], node)
        node_id: str = node["id"]
        return node_id

    tool_id = add_node({"id": f"tool:{record.get('tool')}", "kind": "tool", "name": record.get("tool")})
    edges.append({"from": run_node, "to": tool_id, "kind": "EXECUTES"})

    phase_path: list[str] = []
    for transition in record.get("transitions") or []:
        state_id = add_node(
            {"id": f"state:{transition['to']}", "kind": "state", "name": transition["to"]}
        )
        edges.append(
            {
                "from": run_node,
                "to": state_id,
                "kind": "TRAVERSED",
                "seq": transition.get("seq"),
                "from_state": transition.get("from"),
                "at": transition.get("at"),
            }
        )
        phase_path.append(transition["to"])

    provenance = None
    verdict = record.get("verdict")
    if isinstance(verdict, dict):
        leg = verdict.get("leg")
        workbook_id = add_node({"id": f"workbook:{leg}", "kind": "workbook", "leg": leg})
        edges.append(
            {"from": run_node, "to": workbook_id, "kind": "VERIFIED_BY", "result": verdict.get("result")}
        )
        checks = []
        for index, check in enumerate(verdict.get("checks") or []):
            node, entry = _evidence_node(repo, run_id, index, check)
            add_node(node)
            edges.append(
                {"from": run_node, "to": node["id"], "kind": "EVIDENCED_BY", "check": check.get("name")}
            )
            checks.append(entry)
        provenance = {"result": verdict.get("result"), "leg": leg, "checks": checks}

    return {
        "run_id": run_id,
        "tool": record.get("tool"),
        "status": record.get("status"),
        "phase_path": phase_path,
        "selection": record.get("selection"),
        "verdict_provenance": provenance,
        "nodes": [nodes[key] for key in sorted(nodes)],
        "edges": edges,
    }


def build_graph(repo: Path) -> dict[str, Any]:
    """The whole-store graph: merged nodes/edges + per-run subgraphs."""
    records, skipped = _records(repo)
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    runs: list[dict[str, Any]] = []
    for record in records:
        subgraph = _run_subgraph(repo, record)
        runs.append(subgraph)
        for node in subgraph["nodes"]:
            nodes.setdefault(node["id"], node)
        edges.extend(subgraph["edges"])
    return {
        "runs_queried": len(runs),
        "nodes": [nodes[key] for key in sorted(nodes)],
        "edges": edges,
        "runs": runs,
        "skipped": skipped,
    }


def query_run(repo: Path, run_id: str) -> dict[str, Any]:
    """One run's subgraph, phase path and verdict provenance."""
    records, skipped = _records(repo)
    for record in records:
        if record["run_id"] == run_id:
            result = _run_subgraph(repo, record)
            result["skipped_records_in_store"] = skipped
            return result
    raise runner.RunnerError(f"no readable run record for {run_id!r}")


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    registry = runner._fixture_registry()
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        playbooks = repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        code, out = runner.dispatch(repo, registry, prompt="alpha fix graph probe")
        run_id = out["work_order"]["run_id"]
        runner.transition(repo, registry, run_id, "running")
        runner.transition(repo, registry, run_id, "verifying")
        verdict = {
            "leg": lifecycle_fsm.FIXTURE_LEG,
            "result": "pass",
            "checks": [
                {"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 0}},
                {"name": "playbook", "evidence": {"artefact": lifecycle_fsm.FIXTURE_LEG}},
            ],
        }
        runner.transition(repo, registry, run_id, "done", verdict=verdict)
        result = query_run(repo, run_id)
        expect(
            result["phase_path"] == ["selected", "running", "verifying", "done"],
            "phase path returns the recorded state sequence",
        )
        provenance = result["verdict_provenance"]
        expect(
            provenance is not None
            and provenance["result"] == "pass"
            and provenance["leg"] == lifecycle_fsm.FIXTURE_LEG,
            "verdict provenance returns result + leg",
        )
        artefact_check = [c for c in provenance["checks"] if c["kind"] == "artefact"][0]
        expect(
            artefact_check["exists"] and artefact_check["digest"],
            "artefact evidence resolves with a sha256 digest",
        )
        kinds = {node["kind"] for node in result["nodes"]}
        expect(
            {"run", "tool", "state", "workbook", "evidence"} <= kinds,
            "subgraph carries run/tool/state/workbook/evidence nodes",
        )
        graph = build_graph(repo)
        expect(graph["runs_queried"] == 1 and not graph["skipped"], "whole-store build reads the run")
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_query = sub.add_parser("query", help="query one run's graph")
    p_query.add_argument("run_id")
    sub.add_parser("build", help="print the whole-store graph summary")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if args.command == "query":
        try:
            result = query_run(args.repo, args.run_id)
        except runner.RunnerError as exc:
            print(f"query failed: {exc}")
            return 1
        print(json.dumps(result, indent=2))
        return 0
    if args.command == "build":
        graph = build_graph(args.repo)
        summary = {
            "runs_queried": graph["runs_queried"],
            "nodes": len(graph["nodes"]),
            "edges": len(graph["edges"]),
            "skipped": graph["skipped"],
        }
        print(json.dumps(summary, indent=2))
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
