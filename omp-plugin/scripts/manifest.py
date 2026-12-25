#!/usr/bin/env python3
"""Self-describing manifests for /gsd-poteto tools and workbooks.

Core 40 feature F38. A manifest is a small, portable description of one
callable thing in the Core estate -- a registry tool or a pstack
Workbook -- stated in one shared shape, so a host that has never seen
the registry can learn what a tool is called, what it takes, what
gates it, and how its completion is verified, from the manifest alone.

The data shape (the contract this module validates and derives):

    MANIFEST = {
      "name": str (same NAME_RE pattern as tool_registry),
      "kind": "tool" | "workbook",
      "description": str, minLength 1,
      "inputs": [ {"name": str, "type": str, "required": bool,
                   "description": str} ],
      "gates": [ str ],
      "verification": {"playbooks": [str], "artefacts": [str],
                       "done_check": str},
      "entry_point": {"type": str, "ref": str} | None,
      "source": str, minLength 1
    }

Tool manifests are derived from the live tool registry
(omp-plugin/registry/tools.json, via tool_registry.py) -- the registry
stays the single source of truth, and the manifest is its projection.
Workbook manifests are built from a name, a description and the
playbook path. Manifests round-trip through JSON, and parsing a
manifest back validates it: a malformed manifest never loads silently.

Standard library only, like the rest of the Core tooling. Exit codes:
0 ok, 1 validation failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

REGISTRY_SOURCE = "omp-plugin/registry/tools.json"
KINDS = ("tool", "workbook")


def _load_sibling(name: str) -> ModuleType:
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"manifest_{name}", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"sibling module {name}.py not loadable from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import tool_registry
else:
    tool_registry = _load_sibling("tool_registry")

NAME_RE = tool_registry.NAME_RE

# JSON-Schema-shaped contract for one manifest. The validator below is
# hand-rolled (stdlib only) but driven by this data, mirroring
# tool_registry.TOOL_SCHEMA and its validator.
MANIFEST_SCHEMA = {
    "type": "object",
    "required": [
        "name", "kind", "description", "inputs", "gates",
        "verification", "entry_point", "source",
    ],
    "properties": {
        "name": {"type": "string", "pattern": NAME_RE.pattern},
        "kind": {"type": "string", "enum": list(KINDS)},
        "description": {"type": "string", "minLength": 1},
        "inputs": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["name", "type", "required", "description"],
                "properties": {
                    "name": {"type": "string", "minLength": 1},
                    "type": {"type": "string", "minLength": 1},
                    "required": {"type": "boolean"},
                    "description": {"type": "string"},
                },
            },
        },
        "gates": {"type": "array", "items": {"type": "string"}},
        "verification": {
            "type": "object",
            "required": ["playbooks", "artefacts", "done_check"],
            "properties": {
                "playbooks": {"type": "array", "items": {"type": "string"}},
                "artefacts": {"type": "array", "items": {"type": "string"}},
                "done_check": {"type": "string"},
            },
        },
        "entry_point": {
            "type": ["object", "null"],
            "required": ["type", "ref"],
            "properties": {
                "type": {"type": "string", "minLength": 1},
                "ref": {"type": "string", "minLength": 1},
            },
        },
        "source": {"type": "string", "minLength": 1},
    },
}


def _type_ok(value: object, types: str | list[str]) -> bool:
    if isinstance(types, str):
        types = [types]
    for t in types:
        if t == "string" and isinstance(value, str):
            return True
        if t == "integer" and isinstance(value, int) and not isinstance(value, bool):
            return True
        if t == "boolean" and isinstance(value, bool):
            return True
        if t == "array" and isinstance(value, list):
            return True
        if t == "object" and isinstance(value, dict):
            return True
        if t == "null" and value is None:
            return True
    return False


def _search(pattern: str, value: str) -> bool:
    """JSON Schema ``pattern``: an unanchored search (MANIFEST_SCHEMA anchors
    its own) where ``$`` is the end of the string; Python's ``$`` also matches
    before a final newline."""
    # Every ``$`` outside an escape or a character class becomes ``\Z``.
    strict = re.sub(r"\\.|\[\^?\]?(?:\\.|[^\]\\])*\]|\$",
                    lambda m: r"\Z" if m[0] == "$" else m[0], pattern)
    return re.search(strict, value) is not None


def _validate(value: object, schema: dict[str, Any], path: str, errors: list[str]) -> None:
    types = schema.get("type")
    if types is not None and not _type_ok(value, types):
        errors.append(f"{path}: expected type {types}, got {type(value).__name__}")
        return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} not in {schema['enum']}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: shorter than minLength {schema['minLength']}")
        if "pattern" in schema and not _search(schema["pattern"], value):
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
                errors.append(f"{path}.{key}: missing required field")
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                _validate(value[key], sub, f"{path}.{key}", errors)


def validate_manifest(data: object) -> list[str]:
    """All contract violations in one manifest ([] = valid).

    Every defect names its path, e.g.
    "manifest.inputs[0].name: missing required field".
    """
    errors: list[str] = []
    _validate(data, MANIFEST_SCHEMA, "manifest", errors)
    return errors


def tool_manifest(record: dict[str, Any]) -> dict[str, Any]:
    """Derive the self-describing manifest for one registry record."""
    verification = record.get("verification") or {}
    playbooks = list(verification.get("playbooks") or [])
    artefacts = list(verification.get("artefacts") or [])
    done_check = verification.get("done_check") or ""
    entry_point = record.get("entry_point")
    if isinstance(entry_point, dict):
        entry_point = {
            "type": entry_point.get("type"),
            "ref": entry_point.get("ref"),
        }
    else:
        entry_point = None
    return {
        "name": record.get("name"),
        "kind": "tool",
        "description": record.get("workflow"),
        "inputs": [
            {
                "name": "repo",
                "type": "path",
                "required": True,
                "description": "absolute target repo path the run executes against",
            },
            {
                "name": "prompt",
                "type": "string",
                "required": False,
                "description": "the brief handed to the tool at dispatch",
            },
        ],
        "gates": [f"playbook: {playbook}" for playbook in playbooks]
        + [f"done_check: {done_check}"],
        "verification": {
            "playbooks": playbooks,
            "artefacts": artefacts,
            "done_check": done_check,
        },
        "entry_point": entry_point,
        "source": REGISTRY_SOURCE,
    }


def workbook_manifest(name: str, description: str, path: str) -> dict[str, Any]:
    """Build the self-describing manifest for one Workbook playbook."""
    return {
        "name": name,
        "kind": "workbook",
        "description": description,
        "inputs": [],
        "gates": [],
        "verification": {"playbooks": [path], "artefacts": [], "done_check": ""},
        "entry_point": {"type": "playbook", "ref": path},
        "source": path,
    }


def registry_manifests(registry: dict[str, Any]) -> list[dict[str, Any]]:
    """One derived manifest per tool in a loaded registry."""
    return [tool_manifest(tool) for tool in registry["tools"]]


def manifests_to_json(manifests: list[dict[str, Any]]) -> str:
    """Serialise manifests to JSON text (the round-trip wire form)."""
    return json.dumps(manifests, indent=2) + "\n"


def manifests_from_json(text: str) -> list[dict[str, Any]]:
    """Parse manifests from JSON text, validating every one.

    Raises ValueError naming all defects if any manifest is malformed.
    """
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"manifests are not valid JSON: {exc}") from exc
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise ValueError(
            f"manifests must be a JSON object or array, got {type(data).__name__}"
        )
    defects: list[str] = []
    for i, manifest in enumerate(data):
        for defect in validate_manifest(manifest):
            defects.append(f"manifests[{i}]: {defect}")
    if defects:
        raise ValueError(
            "manifest validation failed:\n" + "\n".join(f"  {d}" for d in defects)
        )
    return data


def _fixture_record() -> dict[str, Any]:
    return {
        "name": "alpha-tool",
        "kind": "task",
        "workflow": "alpha workflow",
        "verification": {
            "playbooks": ["plugins/pstack/skills/poteto-mode/playbooks/feature.md"],
            "artefacts": [],
            "done_check": "alpha done when checked",
            "ww_task": None,
        },
        "entry_point": {
            "type": "contract",
            "ref": "omp-plugin/docs/command-suite.md#alpha-entry",
        },
    }


def _fixture_registry() -> dict[str, Any]:
    beta = json.loads(json.dumps(_fixture_record()))
    beta["name"] = "beta-tool"
    beta["workflow"] = "beta workflow"
    beta["verification"] = {
        "playbooks": [],
        "artefacts": ["docs/beta-artefact.md"],
        "done_check": "beta done when checked",
        "ww_task": None,
    }
    beta["entry_point"] = {"type": "code", "ref": "omp-plugin/scripts/beta.py"}
    return {"tools": [_fixture_record(), beta]}


def self_test() -> int:
    checks = 0
    failures: list[str] = []

    def check(cond: bool, label: str) -> None:
        nonlocal checks
        checks += 1
        if not cond:
            failures.append(label)

    # (a) A valid manifest round-trips through JSON with dict equality.
    valid = tool_manifest(_fixture_record())
    check(validate_manifest(valid) == [], "fixture tool manifest validates")
    round_tripped = manifests_from_json(manifests_to_json([valid]))
    check(round_tripped == [valid], "valid manifest JSON round-trip is equal")

    # (b) A malformed manifest is rejected with each defect named.
    bad = {
        # "name" missing entirely
        "kind": "bogus",
        "description": "malformed fixture",
        "inputs": [{"name": "repo", "type": "path", "description": "no required"}],
        "gates": "not-a-list",
        "verification": {"playbooks": [], "artefacts": [], "done_check": "x"},
        "entry_point": None,
        "source": "fixture",
    }
    defects = validate_manifest(bad)
    check(any("manifest.name" in d for d in defects), "missing name defect named")
    check(any("manifest.kind" in d for d in defects), "bad kind defect named")
    check(
        any("manifest.inputs[0].required" in d for d in defects),
        "inputs entry missing required defect named",
    )
    check(any("manifest.gates" in d for d in defects), "non-list gates defect named")
    try:
        manifests_from_json(manifests_to_json([bad]))
        check(False, "manifests_from_json rejects malformed manifest")
    except ValueError as exc:
        message = str(exc)
        check(
            "manifest.name" in message and "manifest.gates" in message,
            "manifests_from_json error names all defects",
        )

    # (c) Every manifest derived from a fixture registry validates clean.
    derived = registry_manifests(_fixture_registry())
    check(len(derived) == 2, "fixture registry derives two manifests")
    check(
        all(validate_manifest(m) == [] for m in derived),
        "fixture registry manifests all validate",
    )

    # (d) A workbook manifest validates clean.
    workbook = workbook_manifest(
        "feature-workbook",
        "the feature workbook",
        "plugins/pstack/skills/poteto-mode/playbooks/feature.md",
    )
    check(validate_manifest(workbook) == [], "workbook manifest validates")
    check(
        manifests_from_json(manifests_to_json([workbook])) == [workbook],
        "workbook manifest JSON round-trip is equal",
    )

    if failures:
        print("SELF-TEST FAIL")
        for failure in failures:
            print(f"  {failure}")
        return 1
    print(f"SELF-TEST OK ({checks} checks)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="repository root holding omp-plugin/registry/tools.json",
    )
    parser.add_argument(
        "--registry",
        type=Path,
        default=None,
        help="registry file (default: <repo>/omp-plugin/registry/tools.json)",
    )
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--tool", default=None, help="print one tool's manifest as JSON")
    parser.add_argument(
        "--all",
        action="store_true",
        help="derive and validate every registry manifest",
    )
    parser.add_argument(
        "--validate",
        type=Path,
        default=None,
        help="validate a JSON manifest or list of manifests from a file",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    if args.validate is not None:
        try:
            text = args.validate.read_text(encoding="utf-8")
        except OSError as exc:
            print(f"manifest file unreadable: {args.validate}: {exc}")
            return 1
        try:
            manifests = manifests_from_json(text)
        except ValueError as exc:
            print(str(exc))
            return 1
        print(f"OK: {len(manifests)} manifest(s) valid in {args.validate}")
        return 0

    path = args.registry or tool_registry.default_registry_path(args.repo)
    try:
        registry = tool_registry.load_registry(path)
    except ValueError as exc:
        print(str(exc))
        return 1

    if args.tool:
        record = tool_registry.tools_by_name(registry).get(args.tool)
        if record is None:
            print(f"no tool named {args.tool!r} in {path}")
            return 1
        print(json.dumps(tool_manifest(record), indent=2))
        return 0

    if args.all:
        manifests = registry_manifests(registry)
        defects: list[str] = []
        for manifest in manifests:
            defects.extend(validate_manifest(manifest))
        if defects:
            print(f"FAIL: {len(defects)} defect(s) across {len(manifests)} manifests")
            for defect in defects:
                print(f"  {defect}")
            return 1
        print(f"OK: {len(manifests)} manifests, no defects")
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
