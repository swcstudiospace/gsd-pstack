#!/usr/bin/env python3
"""Cross-tool contract registry for Core (Core 40 F27, stdlib only).

A *contract* is the promise one tool surface makes to the runs that call
it: the tool exists on its surface, its entry point resolves, and the
inputs a caller must supply are the inputs the surface declares. Until
now those promises lived implicitly in ``omp-plugin/registry/tools.json``
(for the Core surface) and in each external server's own tool catalogue
(Swarm, Realm, Substrate, Ultrathink). This module makes them one
registry that can be validated *before* a run is composed over them
(F29 workbook composition refuses to build a run over a broken
contract).

Data shape (named first)
------------------------
Contract::

    {"tool": str, "surface": "core"|"swarm"|"realm"|"substrate"|"ultrathink",
     "entry_point": str|None,        # core surface only
     "state_dir": str|None,          # core surface only
     "playbooks": [str],             # core surface only
     "required_inputs": [str]}       # caller-supplied contract terms

Verdict per contract::

    {"tool", "surface", "verdict": "ok"|"broken"|"unverifiable",
     "defects": [str]}

* ``ok``           -- the surface confirms the tool and every required
                      input is declared by the surface.
* ``broken``       -- the surface was checked and the contract fails:
                      the tool is absent, its entry point does not
                      resolve, or a required input is not declared.
                      The defect is named; a gated run must refuse.
* ``unverifiable`` -- no surface snapshot was supplied for an external
                      surface, so nothing is claimed either way.

Surfaces snapshot (``--surfaces FILE``) is a JSON object captured from
the live servers, e.g. an MCP ``tools/list`` result normalised to::

    {"substrate": {"tools": [{"name": ..., "inputSchema":
        {"properties": {...}}}]}, "swarm": {"tools": [...]}}

Standing dispositions (review rounds 1-6): registration fails
closed -- a core verdict of ok requires the caller to supply the
registered set (``registered=None`` is broken, not skipped); path
fields (entry_point, playbooks, state_dir) are confinement-checked
on EVERY surface whenever a contract carries them, state_dir by
resolved path so symlink components cannot carry it outside; a
snapshot entry with no input schema is never a bare ok (broken
when inputs are required, otherwise unverifiable, and broken --
not unverifiable -- when the contract is also path-broken).

The Core surface needs no snapshot: it is validated against the live
registry file and the working tree itself. A surfaces snapshot is
operator-supplied evidence (captured from the live servers, e.g. an
MCP ``tools/list`` response): this module checks contracts against
what the snapshot declares, it cannot authenticate the snapshot --
capture it from the live surface at validation time, as the F27 live
exercise does. Text read from registries, snapshots and contract
files is data only; it is never executed.

Usage:
    contract_registry.py validate [--repo DIR] [--surfaces FILE]
        [--contracts FILE] [--tool NAME]...
    contract_registry.py --self-test

Exit codes: 0 no broken contract, 1 a broken contract (or a failing
--self-test), 2 usage.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import tool_registry  # noqa: E402

SURFACES = ("core", "swarm", "realm", "substrate", "ultrathink")
# Registry ``kind`` -> contract surface. Core kinds are validated live;
# swarm tools are validated against a surfaces snapshot when supplied.
_KIND_SURFACE = {"gsd": "core", "task": "core", "swarm": "swarm"}


class ContractError(ValueError):
    """A registry, snapshot or contracts file is malformed."""


def contracts_from_registry(registry: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Derive one contract per registered tool from the tool registry."""
    contracts: list[dict[str, Any]] = []
    for tool in registry.get("tools", []):
        if not isinstance(tool, dict) or not tool.get("name"):
            raise ContractError("registry tool without a name")
        verification = tool.get("verification") or {}
        entry = tool.get("entry_point") or {}
        if not isinstance(verification, dict) or not isinstance(entry, dict):
            raise ContractError(f"tool {tool['name']!r}: entry_point/verification must be objects")
        kind = str(tool.get("kind"))
        if kind not in _KIND_SURFACE:
            raise ContractError(f"tool {tool['name']!r} has unknown kind {kind!r}")
        playbooks = verification.get("playbooks") or []
        if not isinstance(playbooks, list) or not all(isinstance(x, str) for x in playbooks):
            raise ContractError(f"tool {tool['name']!r}: playbooks must be a list of strings")
        if entry.get("ref") is not None and not isinstance(entry.get("ref"), str):
            raise ContractError(f"tool {tool['name']!r}: entry_point.ref must be a string")
        if tool.get("state_dir") is not None and not isinstance(tool.get("state_dir"), str):
            raise ContractError(f"tool {tool['name']!r}: state_dir must be a string")
        contracts.append(
            {
                "tool": str(tool["name"]),
                "surface": _KIND_SURFACE[kind],
                "entry_point": entry.get("ref"),
                "state_dir": tool.get("state_dir"),
                "playbooks": list(playbooks),
                "required_inputs": [],
            }
        )
    return contracts


def load_contracts_file(path: Path) -> list[dict[str, Any]]:
    """Load caller-supplied contracts (external surfaces, input terms)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ContractError(f"cannot read contracts file {path}: {exc}") from exc
    rows = data.get("contracts") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise ContractError('contracts file must be a list or {"contracts": [...]}')
    contracts: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("tool") or row.get("surface") not in SURFACES:
            raise ContractError(f"malformed contract row: {row!r}")
        for field in ("playbooks", "required_inputs"):
            value = row.get(field) or []
            if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                raise ContractError(f"contract {row['tool']!r}: {field} must be a list of strings")
        for field in ("entry_point", "state_dir"):
            if row.get(field) is not None and not isinstance(row.get(field), str):
                raise ContractError(f"contract {row['tool']!r}: {field} must be a string or null")
        contracts.append(
            {
                "tool": str(row["tool"]),
                "surface": str(row["surface"]),
                "entry_point": row.get("entry_point"),
                "state_dir": row.get("state_dir"),
                "playbooks": list(row.get("playbooks") or []),
                "required_inputs": [str(x) for x in row.get("required_inputs") or []],
            }
        )
    return contracts


def load_surfaces(path: Path) -> dict[str, Any]:
    """Load a surfaces snapshot: {surface: {"tools": [{name, inputSchema}]}}."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ContractError(f"cannot read surfaces file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ContractError("surfaces file must be a JSON object keyed by surface")
    for surface, block in data.items():
        if not isinstance(block, dict) or not isinstance(block.get("tools"), list):
            raise ContractError(f"surfaces file: surface {surface!r} must be an object with a tools list")
        for tool in block["tools"]:
            if not isinstance(tool, dict) or not tool.get("name"):
                raise ContractError(f"surfaces file: surface {surface!r} has a tool entry without a name")
    return data


def _confined_file(repo: Path, rel: str) -> bool:
    """True only when ``rel`` names a plain file inside ``repo``.

    Absolute paths, ``..`` traversal and symlinks escaping the repo are
    refused: a registry or contract entry is data, and data does not get
    to point the gate at files outside the tree it describes.
    """
    candidate = Path(rel.split("#")[0])
    if candidate.is_absolute():
        return False
    base = repo.resolve()
    try:
        resolved = (base / candidate).resolve()
    except OSError:
        return False
    return resolved.is_relative_to(base) and resolved.is_file()


def _confined_dir(repo: Path, rel: str) -> bool:
    """True only when ``rel`` resolves (symlinks followed) inside ``repo``.

    Used for ``state_dir``: the directory need not exist yet, but no
    component of its resolved path may carry it outside the repo -- a
    syntactic '..' check alone would wave through an in-repo symlink
    whose target is outside (F-27/F-36).
    """
    candidate = Path(rel.split("#")[0])
    if candidate.is_absolute() or str(candidate) in ("", "."):
        return False
    base = repo.resolve()
    try:
        resolved = (base / candidate).resolve()
    except OSError:
        return False
    return resolved != base and resolved.is_relative_to(base)


def _path_defects(contract: Mapping[str, Any], repo: Path, *, entry_required: bool) -> list[str]:
    """Confined-path defects for entry_point / state_dir / playbooks.

    Applied on EVERY surface whenever the contract carries the field
    (F-12/F-25/F-28/F-32/F-34): an external contract that names a repo
    path gets the same confinement check as a core contract; external
    contracts that carry no paths are unaffected.
    """
    defects: list[str] = []
    entry = contract.get("entry_point")
    if not entry:
        if entry_required:
            defects.append(f"core contract for {contract['tool']} declares no entry_point")
    elif not _confined_file(repo, str(entry)):
        defects.append(f"entry_point does not resolve inside the repo: {entry}")
    state_dir = contract.get("state_dir")
    if state_dir and not _confined_dir(repo, str(state_dir)):
        defects.append(f"state_dir does not resolve inside the repo: {state_dir}")
    for playbook in contract.get("playbooks") or []:
        if not _confined_file(repo, str(playbook)):
            defects.append(f"playbook does not resolve inside the repo: {playbook}")
    return defects


def _surface_tools(surfaces: Mapping[str, Any], surface: str) -> dict[str, Any] | None:
    """{tool_name: declared input names} for one surface, or None if absent."""
    block = surfaces.get(surface)
    if not isinstance(block, dict) or not isinstance(block.get("tools"), list):
        return None
    tools: dict[str, Any] = {}
    for tool in block["tools"]:
        if isinstance(tool, dict) and tool.get("name"):
            schema = tool.get("inputSchema") or tool.get("input_schema") or {}
            props = schema.get("properties") if isinstance(schema, dict) else None
            # None = the snapshot declares no input schema for this tool:
            # presence is confirmed, declared inputs are not.
            tools[str(tool["name"])] = sorted(props) if isinstance(props, dict) else None
    return tools


def validate_contract(
    repo: Path,
    contract: Mapping[str, Any],
    surfaces: Mapping[str, Any],
    registered: set[str] | None = None,
) -> dict[str, Any]:
    """Validate one contract against its surface; returns the verdict row."""
    defects: list[str] = []
    surface = str(contract["surface"])
    tool = str(contract["tool"])
    if surface == "core":
        # Fail closed on registration (F-1/F-31): a core verdict of ok
        # requires the caller to supply the registered set; registered=None
        # means "not checked", and an unchecked registration is not ok.
        if registered is None:
            defects.append(f"registration not verified for {tool}: no registered set supplied")
        elif tool not in registered:
            defects.append(f"tool not registered on the core surface: {tool}")
        defects += _path_defects(contract, repo, entry_required=True)
        for name in contract.get("required_inputs") or []:
            defects.append(
                f"required input cannot be confirmed for a core tool (the registry declares no input schema): {name}"
            )
        verdict = "broken" if defects else "ok"
        return {"tool": tool, "surface": surface, "verdict": verdict, "defects": defects}
    tools = _surface_tools(surfaces, surface)
    if tools is None:
        # No snapshot: the surface itself is unverifiable, but a
        # contract whose own paths are broken is broken in its own
        # right (F-43/F-50) -- confinement does not need a snapshot.
        early = _path_defects(contract, repo, entry_required=False)
        if early:
            return {"tool": tool, "surface": surface, "verdict": "broken", "defects": early}
        return {"tool": tool, "surface": surface, "verdict": "unverifiable", "defects": []}
    if tool not in tools:
        defects.append(f"tool not served by {surface}: {tool}")
        return {"tool": tool, "surface": surface, "verdict": "broken", "defects": defects}
    declared = tools[tool]
    path_defects = _path_defects(contract, repo, entry_required=False)
    defects += path_defects
    if declared is None:
        # The snapshot names the tool but declares no input schema at
        # all: presence is confirmed, the input contract is not
        # (F-37). With caller-required inputs that is broken; without
        # them it is unverifiable -- never a bare ok on a schema-less
        # snapshot entry.
        if contract.get("required_inputs"):
            for name in contract.get("required_inputs") or []:
                defects.append(f"snapshot declares no input schema for {tool} on {surface}: cannot confirm {name}")
            return {"tool": tool, "surface": surface, "verdict": "broken", "defects": defects}
        defects.append(f"snapshot declares no input schema for {tool} on {surface}: inputs unverifiable")
        # A contract that is ALSO path-broken is broken, not merely
        # unverifiable (F-38): unverifiable means "nothing checked
        # failed", and a non-resolving path is a checked failure.
        verdict = "broken" if path_defects else "unverifiable"
        return {"tool": tool, "surface": surface, "verdict": verdict, "defects": defects}
    for name in contract.get("required_inputs") or []:
        if name not in declared:
            defects.append(f"required input not declared by {surface}: {name}")
    return {
        "tool": tool,
        "surface": surface,
        "verdict": "broken" if defects else "ok",
        "defects": defects,
    }


def validate_all(
    repo: Path,
    contracts: list[dict[str, Any]],
    surfaces: Mapping[str, Any],
    only: set[str] | None = None,
    registered: set[str] | None = None,
) -> dict[str, Any]:
    """Validate contracts (optionally only the named tools); summary counts."""
    rows = [
        validate_contract(repo, c, surfaces, registered) for c in contracts if only is None or str(c["tool"]) in only
    ]
    summary = {v: sum(1 for r in rows if r["verdict"] == v) for v in ("ok", "broken", "unverifiable")}
    return {"contracts": rows, "summary": summary}


def _fixture_registry() -> dict[str, Any]:
    return {
        "tools": [
            {
                "name": "alpha",
                "kind": "gsd",
                "entry_point": {"ref": "omp-plugin/scripts/alpha.py", "type": "code"},
                "state_dir": ".gsd/alpha",
                "verification": {"playbooks": ["playbooks/alpha.md"]},
            },
            {
                "name": "beta",
                "kind": "gsd",
                "entry_point": {"ref": "omp-plugin/scripts/missing.py", "type": "code"},
                "state_dir": ".gsd/beta",
                "verification": {"playbooks": []},
            },
            {
                "name": "gamma",
                "kind": "swarm",
                "entry_point": {"ref": "omp-plugin/scripts/alpha.py", "type": "code"},
                "state_dir": ".gsd/gamma",
                "verification": {"playbooks": []},
            },
        ]
    }


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / "omp-plugin/scripts").mkdir(parents=True)
        (repo / "omp-plugin/scripts/alpha.py").write_text("# alpha\n", encoding="utf-8")
        (repo / "playbooks").mkdir()
        (repo / "playbooks/alpha.md").write_text("# alpha\n", encoding="utf-8")
        contracts = contracts_from_registry(_fixture_registry())
        surfaces = {
            "swarm": {"tools": [{"name": "gamma", "inputSchema": {"properties": {"task": {}, "repo": {}}}}]},
            "substrate": {"tools": [{"name": "steering_list", "inputSchema": {"properties": {}}}]},
        }
        result = validate_all(repo, contracts, surfaces, registered={"alpha", "beta", "gamma"})
        by_tool = {r["tool"]: r for r in result["contracts"]}
        expect(by_tool["alpha"]["verdict"] == "ok", "core contract with resolving entry point is ok")
        expect(
            by_tool["beta"]["verdict"] == "broken" and "missing.py" in by_tool["beta"]["defects"][0],
            "core contract with a missing entry point is broken and names it",
        )
        expect(by_tool["gamma"]["verdict"] == "ok", "swarm contract validated against the snapshot")
        no_snap = validate_all(repo, contracts, {}, registered={"alpha", "beta", "gamma"})
        gamma = {r["tool"]: r for r in no_snap["contracts"]}["gamma"]
        expect(gamma["verdict"] == "unverifiable", "external surface without a snapshot is unverifiable")
        ext: list[dict[str, Any]] = [
            {
                "tool": "steering_list",
                "surface": "substrate",
                "entry_point": None,
                "state_dir": None,
                "playbooks": [],
                "required_inputs": ["session_id"],
            },
            {
                "tool": "not_served",
                "surface": "substrate",
                "entry_point": None,
                "state_dir": None,
                "playbooks": [],
                "required_inputs": [],
            },
        ]
        ext_rows = {r["tool"]: r for r in validate_all(repo, ext, surfaces)["contracts"]}
        expect(
            ext_rows["steering_list"]["verdict"] == "broken"
            and "session_id" in ext_rows["steering_list"]["defects"][0],
            "undeclared required input is broken and named",
        )
        expect(ext_rows["not_served"]["verdict"] == "broken", "absent tool on a served surface is broken")
        ghost = validate_all(repo, [_contract_row("ghost", "core")], {}, registered={"alpha"})["contracts"][0]
        expect(ghost["verdict"] == "broken", "a core contract for an unregistered tool is broken")
        escape = validate_all(
            repo,
            [_contract_row("alpha", "core", entry_point="../outside.py")],
            {},
            registered={"alpha"},
        )["contracts"][0]
        expect(escape["verdict"] == "broken", "an entry point escaping the repo is broken")
        unchecked = validate_all(repo, [_contract_row("alpha", "core", entry_point="omp-plugin/scripts/alpha.py")], {})[
            "contracts"
        ][0]
        expect(
            unchecked["verdict"] == "broken" and "registration not verified" in unchecked["defects"][0],
            "a core contract validated without a registered set fails closed",
        )
        ext_bad_path = validate_all(
            repo,
            [
                {
                    "tool": "gamma",
                    "surface": "swarm",
                    "entry_point": "omp-plugin/scripts/gone.py",
                    "state_dir": None,
                    "playbooks": [],
                    "required_inputs": [],
                }
            ],
            surfaces,
        )["contracts"][0]
        expect(ext_bad_path["verdict"] == "broken", "a non-core contract's missing entry_point is broken when present")
        schemaless = validate_all(
            repo,
            [
                {
                    "tool": "bare",
                    "surface": "swarm",
                    "entry_point": None,
                    "state_dir": None,
                    "playbooks": [],
                    "required_inputs": [],
                }
            ],
            {"swarm": {"tools": [{"name": "bare"}]}},
        )["contracts"][0]
        expect(schemaless["verdict"] == "unverifiable", "a schema-less snapshot entry is unverifiable, never a bare ok")
        try:
            contracts_from_registry(
                {"tools": [{"name": "x", "kind": "gsd", "verification": {"playbooks": "playbooks/a.md"}}]}
            )
            expect(False, "a string playbooks value in the registry is refused")
        except ContractError:
            expect(True, "a string playbooks value in the registry is refused")
        try:
            contracts_from_registry({"tools": [{"name": "x", "kind": "mcp"}]})
            expect(False, "an unknown registry kind is refused, not defaulted to core")
        except ContractError:
            expect(True, "an unknown registry kind is refused, not defaulted to core")
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def _contract_row(tool: str, surface: str, entry_point: str | None = None) -> dict[str, Any]:
    return {
        "tool": tool,
        "surface": surface,
        "entry_point": entry_point,
        "state_dir": None,
        "playbooks": [],
        "required_inputs": [],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_val = sub.add_parser("validate", help="validate contracts against their surfaces")
    p_val.add_argument("--repo", type=Path, default=Path("."))
    p_val.add_argument("--surfaces", type=Path, default=None)
    p_val.add_argument("--contracts", type=Path, default=None)
    p_val.add_argument("--tool", action="append", default=[])
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if args.command == "validate":
        try:
            registry = tool_registry.load_registry(tool_registry.default_registry_path(args.repo))
            contracts = contracts_from_registry(registry)
            if args.contracts is not None:
                contracts += load_contracts_file(args.contracts)
            surfaces = load_surfaces(args.surfaces) if args.surfaces is not None else {}
        except (ContractError, OSError, ValueError) as exc:
            print(f"validate failed: {exc}")
            return 2
        registered = {str(t["name"]) for t in registry.get("tools", [])}
        result = validate_all(args.repo, contracts, surfaces, set(args.tool) or None, registered)
        if args.tool and not result["contracts"]:
            print(f"validate failed: no contracts matched --tool {args.tool}")
            return 2
        print(json.dumps(result, indent=2))
        # Fail closed: a gate that cannot verify a contract has not passed it.
        return 1 if result["summary"]["broken"] or result["summary"]["unverifiable"] else 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
