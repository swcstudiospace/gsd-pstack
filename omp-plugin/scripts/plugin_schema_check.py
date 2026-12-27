#!/usr/bin/env python3
"""Validate plugin/marketplace manifests against the Cursor schemas.
Extends validate-plugins.sh (presence stays bash; shape is checked here).
Stdlib only: a structural subset of JSON Schema draft-07 ($ref to
#/$defs/, type, required, properties, additionalProperties, items,
minLength, pattern, minProperties, uniqueItems, const, oneOf). ``format``
is an annotation by default in draft-07 and is not asserted. Read-only:
never executes target code, no network.
Input: manifest paths (files, or dirs walked for plugin.json /
marketplace.json), or discovery under --root (repo root holding plugins/,
or a plugins/ dir; third_party pruned). Output JSON sorted by path:
{results:[{path,schema,valid,errors[]}],counts}. Exit 0 all valid,
1 any invalid/missing, 2 schema/input errors.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

MANIFEST_NAMES = ("plugin.json", "marketplace.json")


def _join(p: str, k: str) -> str:
    return f"{p}.{k}" if p else k


def _tname(v: object) -> str:
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, int):
        return "integer"
    if isinstance(v, float):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    if isinstance(v, dict):
        return "object"
    return "null"


def _is_type(v: object, t: object) -> bool:
    if t == "integer":
        return isinstance(v, int) and not isinstance(v, bool)
    if t == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    if t == "string":
        return isinstance(v, str)
    if t == "boolean":
        return isinstance(v, bool)
    if t == "array":
        return isinstance(v, list)
    if t == "object":
        return isinstance(v, dict)
    if t == "null":
        return v is None
    return True


def _ref_target(ref: str, root: Mapping[str, Any]) -> dict[str, Any] | None:
    if not ref.startswith("#/$defs/"):
        return None
    t = root.get("$defs", {}).get(ref[8:])
    return t if isinstance(t, dict) else None


def validate(inst: object, schema: Mapping[str, Any], root: Mapping[str, Any], path: str = "") -> list[str]:
    label = path or "$"
    ref = schema.get("$ref")
    if isinstance(ref, str):
        t = _ref_target(ref, root)
        return [f"{label}: unresolvable $ref {ref}"] if t is None else validate(inst, t, root, path)
    errs: list[str] = []
    if "const" in schema and inst != schema["const"]:
        errs.append(f"{label}: expected constant {schema['const']!r}")
    if "oneOf" in schema:
        branches = schema["oneOf"]
        if isinstance(branches, list):
            n = sum(1 for b in branches if isinstance(b, dict) and not validate(inst, b, root, path))
            if n == 0:
                errs.append(f"{label}: does not match any oneOf schema")
            elif n > 1:
                errs.append(f"{label}: matches more than one oneOf schema")
        else:
            errs.append(f"{label}: does not match any oneOf schema")
    if "type" in schema:
        t = schema["type"]
        if isinstance(t, str):
            if not _is_type(inst, t):
                errs.append(f"{label}: expected {t}, got {_tname(inst)}")
        elif isinstance(t, list) and t and all(isinstance(x, str) for x in t):
            if not any(_is_type(inst, x) for x in t):
                errs.append(f"{label}: expected {' or '.join(t)}, got {_tname(inst)}")
        else:
            errs.append(f"{label}: invalid type {t!r}")
    if isinstance(inst, str):
        ml = schema.get("minLength")
        if isinstance(ml, int) and ml > len(inst):
            errs.append(f"{label}: shorter than minLength {ml}")
        pat = schema.get("pattern")
        if isinstance(pat, str) and not re.search(pat, inst):
            errs.append(f"{label}: does not match pattern {pat}")
    if isinstance(inst, list):
        if schema.get("uniqueItems") is True:
            seen: list[object] = []
            for it in inst:
                if it in seen:
                    errs.append(f"{label}: duplicate item {it!r}")
                    break
                seen.append(it)
        ish = schema.get("items")
        if isinstance(ish, dict):
            for i, it in enumerate(inst):
                errs += validate(it, ish, root, f"{path}[{i}]")
    if isinstance(inst, dict):
        errs += _validate_object(inst, schema, root, path)
    return errs


def _validate_object(
    inst: Mapping[str, Any], schema: Mapping[str, Any], root: Mapping[str, Any], path: str
) -> list[str]:
    errs: list[str] = []
    mp = schema.get("minProperties")
    if isinstance(mp, int) and mp > len(inst):
        errs.append(f"{path or '$'}: fewer than minProperties {mp}")
    props = schema.get("properties", {})
    if not isinstance(props, dict):
        props = {}
    for req in schema.get("required", []):
        if req not in inst:
            errs.append(f"{_join(path, req)}: missing required field")
    for key in sorted(inst):
        child = _join(path, key)
        if key in props:
            errs += validate(inst[key], props[key], root, child)
        else:
            ap = schema.get("additionalProperties", True)
            if ap is False:
                errs.append(f"{child}: additional property not allowed")
            elif isinstance(ap, dict):
                errs += validate(inst[key], ap, root, child)
    return errs


def discover(base: Path) -> list[Path]:
    found = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in ("third_party", ".git"))
        for name in sorted(filenames):
            if name in MANIFEST_NAMES:
                found.append(Path(dirpath) / name)
    return sorted(found)


def infer_kind(path: Path, doc: object) -> str:
    if path.name == "marketplace.json" or "marketplace" in path.name:
        return "marketplace"
    if path.name == "plugin.json" or "plugin" in path.name:
        return "plugin"
    if isinstance(doc, dict) and isinstance(doc.get("plugins"), list):
        return "marketplace"
    return "plugin"


def display_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path)


def check_manifests(paths: Sequence[str | Path], schemas: Mapping[str, Any], root: Path) -> dict[str, Any]:
    seen, unique = set(), []
    for p in paths:
        key = str(Path(p).resolve()) if Path(p).exists() else str(p)
        if key not in seen:
            seen.add(key)
            unique.append(Path(p))
    results = []
    for p in sorted(unique, key=lambda q: display_path(q, root)):
        results.append(_check_one(p, schemas, root))
    valid = sum(1 for r in results if r["valid"])
    counts = {
        "total": len(results),
        "valid": valid,
        "invalid": len(results) - valid,
        "plugin": sum(1 for r in results if r["schema"] == "plugin"),
        "marketplace": sum(1 for r in results if r["schema"] == "marketplace"),
    }
    return {"results": results, "counts": counts}


def _check_one(path: Path, schemas: Mapping[str, Any], root: Path) -> dict[str, Any]:
    shown = display_path(path, root)
    if not path.is_file():
        return {"path": shown, "schema": infer_kind(path, None), "valid": False, "errors": ["$: file not found"]}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"path": shown, "schema": infer_kind(path, None), "valid": False, "errors": [f"$: invalid JSON: {exc}"]}
    kind = infer_kind(path, doc)
    errs = validate(doc, schemas[kind], schemas[kind])
    return {"path": shown, "schema": kind, "valid": not errs, "errors": errs}


def find_schema_dir(root: Path) -> Path:
    here = Path(__file__).resolve().parents[2] / "plugins" / "schemas"
    for cand in (root / "plugins" / "schemas", root / "schemas", here):
        if (cand / "plugin.schema.json").is_file() and (cand / "marketplace.schema.json").is_file():
            return cand
    raise FileNotFoundError("plugin/marketplace schemas not found under plugins/schemas")


def load_schemas(root: Path, plugin_schema: str | None = None, marketplace_schema: str | None = None) -> dict[str, Any]:
    sdir = find_schema_dir(root)
    pp = Path(plugin_schema) if plugin_schema else sdir / "plugin.schema.json"
    mp = Path(marketplace_schema) if marketplace_schema else sdir / "marketplace.schema.json"
    return {
        "plugin": json.loads(pp.read_text(encoding="utf-8")),
        "marketplace": json.loads(mp.read_text(encoding="utf-8")),
    }


def expand_paths(raw_paths: Sequence[str], root: Path) -> list[Path]:
    if not raw_paths:
        base = root / "plugins" if (root / "plugins").is_dir() else root
        return discover(base)
    out: list[Path] = []
    for raw in raw_paths:
        p = Path(raw)
        out += discover(p) if p.is_dir() else [p]
    return out


def _write_json(path: Path, obj: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj) + "\n", encoding="utf-8")
    return path


def _self_test() -> int:
    failures: list[str] = []

    def expect(cond: object, label: str) -> None:
        print(("PASS " if cond else "FAIL ") + label)
        if not cond:
            failures.append(label)

    repo = Path(__file__).resolve().parents[2]
    schemas = load_schemas(repo)
    ps, ms = schemas["plugin"], schemas["marketplace"]
    good_plugin = {"name": "demo-plugin", "version": "1.0.0", "keywords": ["x"]}
    expect(validate(good_plugin, ps, ps) == [], "valid-plugin")
    expect(validate({"version": "1.0.0"}, ps, ps) == ["name: missing required field"], "missing-name-exactly-one-error")
    expect(
        validate({"name": "mkt", "plugins": [{"name": "demo-plugin", "source": "./demo"}]}, ms, ms) == [],
        "valid-marketplace",
    )
    expect(validate({"name": "mkt"}, ms, ms) == ["plugins: missing required field"], "marketplace-missing-plugins")
    expect(validate({"name": "demo", "version": 3}, ps, ps) == ["version: expected string, got integer"], "type-error")
    script = str(Path(__file__).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_json(root / "plugins/demo/.cursor-plugin/plugin.json", {"version": "1.0.0"})
        _write_json(
            root / "plugins/.cursor-plugin/marketplace.json",
            {"name": "mkt", "plugins": [{"name": "demo", "source": "./demo"}]},
        )
        _write_json(root / "plugins/third_party/skip/plugin.json", {"name": "skip-me"})
        extra = [
            "--plugin-schema",
            str(repo / "plugins/schemas/plugin.schema.json"),
            "--marketplace-schema",
            str(repo / "plugins/schemas/marketplace.schema.json"),
        ]
        proc = subprocess.run(
            [sys.executable, script, "--root", str(root), *extra], capture_output=True, text=True, check=False
        )
        data = json.loads(proc.stdout or "{}")
        paths = [r["path"] for r in data.get("results", [])]
        expect(
            proc.returncode == 1 and data.get("counts", {}).get("total") == 2 and len(paths) == len(set(paths)),
            "discovery-exactly-once-prunes-third-party",
        )
        plug: dict[str, Any] = next((r for r in data.get("results", []) if r["schema"] == "plugin"), {})
        expect(plug.get("errors") == ["name: missing required field"], "cli-missing-name")
        dup = _write_json(root / "one/plugin.json", good_plugin)
        proc2 = subprocess.run(
            [sys.executable, script, "--root", str(root), *extra, str(dup), str(dup)],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(
            proc2.returncode == 0 and json.loads(proc2.stdout or "{}").get("counts", {}).get("total") == 1,
            "cli-valid-dedupes-duplicate-path",
        )
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False, description="Validate plugin/marketplace manifests against plugins/schemas."
    )
    parser.add_argument("paths", nargs="*", help="manifest files or dirs (default: discover under --root)")
    parser.add_argument("--root", default=".", help="repo root or plugins dir (default: cwd)")
    parser.add_argument("--plugin-schema", default=None, help="override plugin schema path")
    parser.add_argument("--marketplace-schema", default=None, help="override marketplace schema path")
    parser.add_argument("--self-test", action="store_true", help="run built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    root = Path(args.root)
    try:
        schemas = load_schemas(root, args.plugin_schema, args.marketplace_schema)
    except (OSError, ValueError, KeyError) as exc:
        print(
            json.dumps(
                {
                    "results": [],
                    "counts": {"total": 0, "valid": 0, "invalid": 0, "plugin": 0, "marketplace": 0},
                    "error": str(exc),
                },
                sort_keys=True,
            )
        )
        return 2
    payload = check_manifests(expand_paths(args.paths, root), schemas, root)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload["counts"]["valid"] == payload["counts"]["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
