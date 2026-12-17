#!/usr/bin/env python3
"""Machine-readable registry for /gsd-poteto subcommand tools.

Phase 4 of the gsd-poteto Core upgrade programme (P-SPE-19, SPE-47135)
turns the Phase 3 catalogue of 28 named tools into data: one contract
record per tool in omp-plugin/registry/tools.json, validated here
against a JSON-Schema-shaped contract, and guarded against drift from
the suite documentation by catalog_lint.py (which reuses this module's
validator — there is exactly one registry checker, not two).

Each record carries the full Phase 3 contract: name, kind
(gsd | swarm | task), the suite-router entry it claims (or null for the
estate-derived tools the router does not know), its GSD workflow, its
declared subagent, the Cursor-plugin skills it composes, its selection
cues (used by the runner for tools the router cannot score), its
verification leg (pstack Workbook playbooks and/or declared artefacts,
plus the done-check text and, where no playbook exists, the named WW
task that covers the leg), its termination condition, its failure
behaviour, its coverage status, its entry point, and the Core-owned
state directory (.gsd/<name>) its run records live under.

Standard library only, like the rest of the Core tooling. Exit codes:
0 ok, 1 validation/selection failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

REGISTRY_REL = Path("omp-plugin/registry/tools.json")
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
KINDS = ("gsd", "swarm", "task")
COVERAGES = ("covered", "ww-task", "host-conditional", "refuse-when-absent")
ENTRY_TYPES = ("code", "contract")

# JSON-Schema-shaped contract for one tool record. The validator below
# is hand-rolled (stdlib only) but driven by this data so the schema is
# itself inspectable and testable.
TOOL_SCHEMA = {
    "type": "object",
    "required": [
        "name", "kind", "suite_entry", "workflow", "subagent", "skills",
        "cues", "verification", "termination", "failure", "coverage",
        "entry_point", "state_dir",
    ],
    "properties": {
        "name": {"type": "string", "pattern": NAME_RE.pattern},
        "kind": {"type": "string", "enum": list(KINDS)},
        "suite_entry": {"type": ["string", "null"]},
        "workflow": {"type": "string", "minLength": 1},
        "subagent": {"type": "string", "minLength": 1},
        "skills": {"type": "array", "items": {"type": "string"}},
        "cues": {
            "type": "array",
            "items": {
                "type": "array", "minItems": 2, "maxItems": 2,
                "items": [{"type": "string"}, {"type": "integer", "minimum": 1}],
            },
        },
        "verification": {
            "type": "object",
            "required": ["playbooks", "artefacts", "done_check", "ww_task"],
            "properties": {
                "playbooks": {"type": "array", "items": {"type": "string"}},
                "artefacts": {"type": "array", "items": {"type": "string"}},
                "done_check": {"type": "string", "minLength": 1},
                "ww_task": {"type": ["string", "null"]},
                "ww_note": {"type": "string"},
            },
        },
        "termination": {"type": "string", "minLength": 1},
        "failure": {"type": "string", "minLength": 1},
        "coverage": {"type": "string", "enum": list(COVERAGES)},
        "entry_point": {
            "type": "object",
            "required": ["type", "ref"],
            "properties": {
                "type": {"type": "string", "enum": list(ENTRY_TYPES)},
                "ref": {"type": "string", "minLength": 1},
            },
        },
        "state_dir": {"type": "string", "minLength": 1},
    },
}

REGISTRY_SCHEMA = {
    "type": "object",
    "required": ["registry_version", "tools"],
    "properties": {
        "registry_version": {"type": "integer", "minimum": 1},
        "programme": {"type": "string"},
        "tools": {"type": "array", "minItems": 1, "items": TOOL_SCHEMA},
    },
}


def _type_ok(value, types) -> bool:
    if isinstance(types, str):
        types = [types]
    for t in types:
        if t == "string" and isinstance(value, str):
            return True
        if t == "integer" and isinstance(value, int) and not isinstance(value, bool):
            return True
        if t == "array" and isinstance(value, list):
            return True
        if t == "object" and isinstance(value, dict):
            return True
        if t == "null" and value is None:
            return True
    return False


def _validate(value, schema, path: str, errors: list[str]) -> None:
    types = schema.get("type")
    if types is not None and not _type_ok(value, types):
        errors.append(f"{path}: expected type {types}, got {type(value).__name__}")
        return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} not in {schema['enum']}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: shorter than minLength {schema['minLength']}")
        if "pattern" in schema and not re.match(schema["pattern"], value):
            errors.append(f"{path}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, int) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: {value} below minimum {schema['minimum']}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: fewer than minItems {schema['minItems']}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: more than maxItems {schema['maxItems']}")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for i, item in enumerate(value):
                _validate(item, item_schema, f"{path}[{i}]", errors)
        elif isinstance(item_schema, list):
            for i, sub in enumerate(item_schema):
                if i < len(value):
                    _validate(value[i], sub, f"{path}[{i}]", errors)
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required field {key!r}")
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                _validate(value[key], sub, f"{path}.{key}", errors)


def validate_registry(data) -> list[str]:
    """All contract violations in a parsed registry ([] = valid)."""
    errors: list[str] = []
    _validate(data, REGISTRY_SCHEMA, "registry", errors)
    if errors or not isinstance(data, dict):
        return errors
    tools = data.get("tools") or []
    names: set[str] = set()
    suite_claims: dict[str, str] = {}
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        name = tool.get("name")
        label = f"tool {name!r}" if isinstance(name, str) else "tool"
        if isinstance(name, str):
            if name in names:
                errors.append(f"{label}: duplicate tool name")
            names.add(name)
        suite_entry = tool.get("suite_entry")
        if isinstance(suite_entry, str):
            if suite_entry in suite_claims:
                errors.append(
                    f"{label}: suite_entry {suite_entry!r} already claimed "
                    f"by {suite_claims[suite_entry]!r}"
                )
            suite_claims[suite_entry] = name
        verification = tool.get("verification") or {}
        playbooks = verification.get("playbooks") or []
        seen_playbooks: set[str] = set()
        for playbook in playbooks:
            if not isinstance(playbook, str):
                continue
            if playbook in seen_playbooks:
                errors.append(
                    f"{label}: verification.playbooks lists {playbook!r} more than once"
                )
            seen_playbooks.add(playbook)
        artefacts = verification.get("artefacts") or []
        ww_task = verification.get("ww_task")
        coverage = tool.get("coverage")
        if not playbooks and not artefacts and not ww_task:
            errors.append(
                f"{label}: verification has no leg (needs a playbook, "
                "an artefact, or a named WW task)"
            )
        if coverage == "ww-task" and not ww_task:
            errors.append(f"{label}: coverage 'ww-task' requires verification.ww_task")
        if ww_task and coverage not in ("ww-task", "host-conditional", "refuse-when-absent"):
            errors.append(
                f"{label}: verification.ww_task set but coverage is {coverage!r} "
                "(a WW-covered leg must declare coverage ww-task, host-conditional "
                "or refuse-when-absent)"
            )
        if isinstance(name, str) and tool.get("state_dir") != f".gsd/{name}":
            errors.append(
                f"{label}: state_dir must be '.gsd/{name}' "
                f"(got {tool.get('state_dir')!r}); run state is Core-owned "
                "under .gsd/ only (Phase 3 boundary map)"
            )
        for cue in tool.get("cues") or []:
            if isinstance(cue, list) and cue and isinstance(cue[0], str):
                try:
                    re.compile(cue[0])
                except re.error as exc:
                    errors.append(f"{label}: cue pattern {cue[0]!r} does not compile: {exc}")
        entry_point = tool.get("entry_point") or {}
        ref = entry_point.get("ref")
        if isinstance(ref, str) and "#" in ref:
            file_part = ref.split("#", 1)[0]
            if not file_part:
                errors.append(f"{label}: entry_point.ref {ref!r} has an anchor but no file")
    return errors


def load_registry(path: Path) -> dict:
    """Load and validate a registry file; raise ValueError on any problem."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"registry unreadable: {path}: {exc}") from exc
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"registry is not valid JSON: {path}: {exc}") from exc
    errors = validate_registry(data)
    if errors:
        raise ValueError("registry failed validation:\n" + "\n".join(f"  {e}" for e in errors))
    return data


def default_registry_path(repo: Path) -> Path:
    return repo / REGISTRY_REL


def tools_by_name(registry: dict) -> dict[str, dict]:
    return {tool["name"]: tool for tool in registry["tools"]}


def tool_by_suite_entry(registry: dict, suite_entry: str) -> dict | None:
    for tool in registry["tools"]:
        if tool.get("suite_entry") == suite_entry:
            return tool
    return None


def _fixture_registry() -> dict:
    return {
        "registry_version": 1,
        "tools": [
            {
                "name": "alpha-tool",
                "kind": "task",
                "suite_entry": "alpha-entry",
                "workflow": "alpha workflow",
                "subagent": "single worker",
                "skills": [],
                "cues": [[r"\balpha\b", 2]],
                "verification": {
                    "playbooks": ["plugins/pstack/skills/poteto-mode/playbooks/feature.md"],
                    "artefacts": [],
                    "done_check": "alpha done when checked",
                    "ww_task": None,
                },
                "termination": "alpha terminates",
                "failure": "alpha parks",
                "coverage": "covered",
                "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md#alpha-entry"},
                "state_dir": ".gsd/alpha-tool",
            }
        ],
    }


def self_test() -> int:
    checks = 0
    failures: list[str] = []

    def check(cond: bool, label: str) -> None:
        nonlocal checks
        checks += 1
        if not cond:
            failures.append(label)

    good = _fixture_registry()
    check(validate_registry(good) == [], "fixture registry validates")

    bad = json.loads(json.dumps(good))
    del bad["tools"][0]["termination"]
    check(any("termination" in e for e in validate_registry(bad)), "missing field caught")

    bad = json.loads(json.dumps(good))
    bad["tools"][0]["kind"] = "bogus"
    check(any("kind" in e for e in validate_registry(bad)), "bad kind caught")

    bad = json.loads(json.dumps(good))
    bad["tools"].append(json.loads(json.dumps(good["tools"][0])))
    check(any("duplicate" in e for e in validate_registry(bad)), "duplicate name caught")

    bad = json.loads(json.dumps(good))
    bad["tools"][0]["state_dir"] = ".planning/alpha-tool"
    check(any("state_dir" in e for e in validate_registry(bad)), "foreign state_dir caught")

    bad = json.loads(json.dumps(good))
    bad["tools"][0]["verification"] = {
        "playbooks": [], "artefacts": [], "done_check": "x", "ww_task": None,
    }
    check(any("no leg" in e for e in validate_registry(bad)), "legless verification caught")

    bad = json.loads(json.dumps(good))
    bad["tools"][0]["coverage"] = "ww-task"
    check(any("ww_task" in e for e in validate_registry(bad)), "ww-task coverage without task caught")

    bad = json.loads(json.dumps(good))
    bad["tools"][0]["cues"] = [["[unclosed", 2]]
    check(any("does not compile" in e for e in validate_registry(bad)), "bad cue regex caught")

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "tools.json"
        path.write_text(json.dumps(good), encoding="utf-8")
        loaded = load_registry(path)
        check(tools_by_name(loaded)["alpha-tool"]["kind"] == "task", "load + index by name")
        check(tool_by_suite_entry(loaded, "alpha-entry")["name"] == "alpha-tool", "index by suite entry")
        check(tool_by_suite_entry(loaded, "nope") is None, "unknown suite entry -> None")
        try:
            load_registry(Path(tmp) / "missing.json")
            check(False, "missing file raises")
        except ValueError:
            check(True, "missing file raises")

    if failures:
        print("SELF-TEST FAIL")
        for failure in failures:
            print(f"  {failure}")
        return 1
    print(f"SELF-TEST OK ({checks} checks)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."),
                        help="repository root holding omp-plugin/registry/tools.json")
    parser.add_argument("--registry", type=Path, default=None,
                        help="registry file (default: <repo>/omp-plugin/registry/tools.json)")
    parser.add_argument("--validate", action="store_true", help="validate and report")
    parser.add_argument("--name", default=None, help="print one tool record as JSON")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    path = args.registry or default_registry_path(args.repo)
    try:
        registry = load_registry(path)
    except ValueError as exc:
        print(str(exc))
        return 1
    if args.name:
        tool = tools_by_name(registry).get(args.name)
        if tool is None:
            print(f"no tool named {args.name!r} in {path}")
            return 1
        print(json.dumps(tool, indent=2))
        return 0
    print(f"OK: registry valid ({len(registry['tools'])} tools) at {path}")
    for tool in registry["tools"]:
        print(f"  {tool['name']:<18} {tool['kind']:<6} suite={tool.get('suite_entry') or '-'} "
              f"coverage={tool['coverage']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
