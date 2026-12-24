#!/usr/bin/env python3
"""Read-only inventory of a plugins tree against its marketplace (v6).

Mirrors the upstream ``plugins/scripts/validate-plugins.mjs`` check plus
orphan/duplicate accounting, as a host-independent, stdlib-only script:
no ``ajv``, no network. ``.cursor-plugin/marketplace.json`` and every
per-plugin ``.cursor-plugin/plugin.json`` are checked structurally
against ``schemas/marketplace.schema.json`` /
``schemas/plugin.schema.json`` under the root when those files exist,
and against embedded fallback schemas of the same shape when they do
not. The structural validator is a small JSON-Schema subset (``type``,
``required``, ``properties``, ``additionalProperties``, ``items``,
``$ref`` into ``$defs``, ``oneOf``, ``const``/``enum``, ``minLength``/
``maxLength``, ``pattern``, ``minProperties``/``minItems``,
``uniqueItems``, numeric bounds, and light ``email``/``uri`` format
checks); anything outside the subset is ignored, never silently
treated as a failure.

Findings (exit 1): a missing or malformed marketplace manifest, schema
errors in any manifest, a marketplace entry whose source directory or
plugin manifest is missing, a source escaping the root, a plugin.json
name that disagrees with its marketplace entry, duplicate plugin
names/sources, and orphan plugin directories (on disk with a manifest
but not listed in the marketplace). Remote sources (URLs) skip the
filesystem checks and are counted under ``counts.remote``.

Exit codes
----------
0 -- every manifest present and valid (or a passing --self-test).
1 -- findings listed (or a failing --self-test).
2 -- usage error (argparse, missing --root, nonexistent root).
Errors go to stderr as JSON.

Read-only: the script writes nothing outside --self-test temp dirs.
"""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

NAME_PATTERN = r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$"
SEMVER_PATTERN = (
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?$"
)
MANIFEST_CANDIDATES = (
    ".cursor-plugin/plugin.json",
    ".claude-plugin/plugin.json",
    "plugin.json",
)
REMOTE_PREFIXES = ("http://", "https://", "git@", "ssh://")

_FALLBACK_PLUGIN_ENTRY: dict[str, Any] = {
    "type": "object",
    "required": ["name", "source"],
    "additionalProperties": False,
    "properties": {
        "name": {"type": "string", "minLength": 1, "pattern": NAME_PATTERN},
        "source": {"type": "string", "minLength": 1},
        "description": {"type": "string"},
        "minClientVersions": {
            "type": "object",
            "minProperties": 1,
            "additionalProperties": {
                "oneOf": [
                    {"type": "string", "pattern": SEMVER_PATTERN},
                    {"const": "never"},
                ]
            },
        },
    },
}
_FALLBACK_AUTHOR: dict[str, Any] = {
    "type": "object",
    "required": ["name"],
    "additionalProperties": False,
    "properties": {
        "name": {"type": "string", "minLength": 1},
        "email": {"type": "string", "format": "email"},
    },
}
_STRING_OR_STRING_ARRAY = {
    "oneOf": [
        {"type": "string"},
        {"type": "array", "items": {"type": "string"}},
    ]
}
_FALLBACK_MARKETPLACE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["name", "plugins"],
    "additionalProperties": False,
    "properties": {
        "name": {"type": "string", "minLength": 1},
        "owner": _FALLBACK_AUTHOR,
        "metadata": {"type": "object"},
        "plugins": {"type": "array", "items": _FALLBACK_PLUGIN_ENTRY},
    },
}
_FALLBACK_PLUGIN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["name"],
    "additionalProperties": False,
    "properties": {
        "name": {"type": "string", "minLength": 1, "pattern": NAME_PATTERN},
        "displayName": {"type": "string"},
        "description": {"type": "string"},
        "version": {"type": "string"},
        "minClientVersions": _FALLBACK_PLUGIN_ENTRY["properties"]["minClientVersions"],
        "author": _FALLBACK_AUTHOR,
        "publisher": {"type": "string", "minLength": 1},
        "homepage": {"type": "string", "format": "uri"},
        "repository": {"type": "string", "format": "uri"},
        "license": {"type": "string"},
        "logo": {"type": "string"},
        "keywords": {"type": "array", "items": {"type": "string"}},
        "category": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "commands": _STRING_OR_STRING_ARRAY,
        "agents": _STRING_OR_STRING_ARRAY,
        "skills": _STRING_OR_STRING_ARRAY,
        "rules": _STRING_OR_STRING_ARRAY,
        "hooks": {"oneOf": [{"type": "string"}, {"type": "object"}]},
        "variables": {
            "type": "object",
            "required": ["type"],
            "properties": {
                "type": {"const": "object"},
                "properties": {"type": "object"},
                "required": {
                    "type": "array",
                    "items": {"type": "string"},
                    "uniqueItems": True,
                },
            },
        },
        "mcpServers": {
            "oneOf": [
                {"type": "string"},
                {"type": "object"},
                {
                    "type": "array",
                    "items": {
                        "oneOf": [{"type": "string"}, {"type": "object"}]
                    },
                },
            ]
        },
    },
}


def _json_type_name(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    if isinstance(value, str):
        return "string"
    if isinstance(value, int):
        return "integer"
    return "number"


def _type_ok(value: object, type_name: object) -> bool:
    if type_name == "object":
        return isinstance(value, dict)
    if type_name == "array":
        return isinstance(value, list)
    if type_name == "string":
        return isinstance(value, str)
    if type_name == "boolean":
        return isinstance(value, bool)
    if type_name == "null":
        return value is None
    if type_name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if type_name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return True


def _resolve_ref(ref: object, root_schema: object) -> dict[str, Any] | None:
    if ref == "#":
        return root_schema if isinstance(root_schema, dict) else None
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return None
    current = root_schema
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current if isinstance(current, dict) else None


def validate_instance(instance: object, schema: object, root_schema: object, path: str = "$") -> list[str]:
    """Return structural schema errors for ``instance`` (subset validator)."""
    errors: list[str] = []
    if not isinstance(schema, dict):
        return errors
    if "$ref" in schema:
        target = _resolve_ref(schema.get("$ref"), root_schema)
        if target is None:
            return [f"{path}: unresolvable $ref '{schema.get('$ref')}'"]
        errors.extend(validate_instance(instance, target, root_schema, path))
        schema = {k: v for k, v in schema.items() if k != "$ref"}
        if not schema:
            return errors
    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: must equal {schema['const']!r}")
    if isinstance(schema.get("enum"), list) and instance not in schema["enum"]:
        errors.append(f"{path}: must be one of {schema['enum']!r}")
    if isinstance(schema.get("oneOf"), list) and schema["oneOf"]:
        matched = sum(
            1
            for sub in schema["oneOf"]
            if not validate_instance(instance, sub, root_schema, path)
        )
        if matched != 1:
            errors.append(
                f"{path}: must match exactly one schema in oneOf (matched {matched})"
            )
    type_spec = schema.get("type")
    if type_spec is not None:
        type_names = type_spec if isinstance(type_spec, list) else [type_spec]
        if not any(_type_ok(instance, name) for name in type_names):
            label = "|".join(str(name) for name in type_names)
            errors.append(
                f"{path}: expected type {label} but got {_json_type_name(instance)}"
            )
            return errors
    if isinstance(instance, dict):
        for field in sorted(schema.get("required") or []):
            if field not in instance:
                errors.append(f"{path}: missing required field '{field}'")
        min_props = schema.get("minProperties")
        if isinstance(min_props, int) and min_props > len(instance):
            errors.append(f"{path}: fewer than minProperties {min_props}")
        max_props = schema.get("maxProperties")
        if isinstance(max_props, int) and len(instance) > max_props:
            errors.append(f"{path}: more than maxProperties {max_props}")
        props = schema.get("properties") or {}
        additional = schema.get("additionalProperties", True)
        for key in sorted(instance):
            child = f"{path}.{key}"
            if key in props:
                errors.extend(validate_instance(instance[key], props[key], root_schema, child))
            elif additional is False:
                errors.append(f"{child}: additional property not allowed")
            elif isinstance(additional, dict):
                errors.extend(validate_instance(instance[key], additional, root_schema, child))
    if isinstance(instance, list):
        items = schema.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(instance):
                errors.extend(validate_instance(item, items, root_schema, f"{path}[{index}]"))
        if schema.get("uniqueItems"):
            seen = set()
            duplicate = False
            for item in instance:
                marker = json.dumps(item, sort_keys=True, default=str)
                if marker in seen:
                    duplicate = True
                seen.add(marker)
            if duplicate:
                errors.append(f"{path}: items must be unique")
        min_items = schema.get("minItems")
        if isinstance(min_items, int) and min_items > len(instance):
            errors.append(f"{path}: fewer than minItems {min_items}")
    if isinstance(instance, str):
        min_length = schema.get("minLength")
        if isinstance(min_length, int) and min_length > len(instance):
            errors.append(f"{path}: shorter than minLength {min_length}")
        max_length = schema.get("maxLength")
        if isinstance(max_length, int) and len(instance) > max_length:
            errors.append(f"{path}: longer than maxLength {max_length}")
        pattern = schema.get("pattern")
        if isinstance(pattern, str):
            try:
                matched = re.search(pattern, instance) is not None
            except re.error:
                matched = True
            if not matched:
                errors.append(f"{path}: does not match pattern '{pattern}'")
        fmt = schema.get("format")
        if fmt == "email" and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", instance):
            errors.append(f"{path}: not a valid email")
        elif fmt == "uri" and not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:\S+$", instance):
            errors.append(f"{path}: not a valid uri")
    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        minimum = schema.get("minimum")
        if isinstance(minimum, (int, float)) and minimum > instance:
            errors.append(f"{path}: less than minimum {minimum}")
        maximum = schema.get("maximum")
        if isinstance(maximum, (int, float)) and instance > maximum:
            errors.append(f"{path}: greater than maximum {maximum}")
    return errors


def _load_schema(path: Path, fallback: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """Load a schema JSON file, falling back with an error note on failure."""
    if not path.is_file():
        return fallback, None
    try:
        schema = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return fallback, f"schema {path.name} unreadable ({exc}); fallback used"
    if not isinstance(schema, dict):
        return fallback, f"schema {path.name} is not a JSON object; fallback used"
    return schema, None


def _norm_source(source: str) -> str:
    text = source.strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    text = text.rstrip("/")
    if text in ("", "."):
        return ""
    normalized = posixpath.normpath(text)
    return "" if normalized == "." else normalized


def _is_remote(source: str) -> bool:
    return source.strip().startswith(REMOTE_PREFIXES)


def _inside(base: Path, target: Path) -> bool:
    try:
        return target.resolve().is_relative_to(base.resolve())
    except (OSError, RuntimeError, ValueError):
        return False


def _result(path: str, errors: list[str]) -> dict[str, Any]:
    unique = sorted(set(errors))
    return {"path": path, "valid": not unique, "errors": unique}


def _marketplace_base(root: Path) -> Path:
    return root.parent if root.name == ".cursor-plugin" else root


def inventory_marketplace(root: Path | str) -> dict[str, Any]:
    """Return the marketplace-inventory payload for one plugins root."""
    base = _marketplace_base(Path(root))
    marketplace_rel = ".cursor-plugin/marketplace.json"
    marketplace_path = base / ".cursor-plugin" / "marketplace.json"
    market_schema, market_schema_note = _load_schema(
        base / "schemas" / "marketplace.schema.json", _FALLBACK_MARKETPLACE_SCHEMA
    )
    plugin_schema, plugin_schema_note = _load_schema(
        base / "schemas" / "plugin.schema.json", _FALLBACK_PLUGIN_SCHEMA
    )
    schema_notes = [n for n in (market_schema_note, plugin_schema_note) if n]
    results: list[dict[str, Any]] = []
    marketplace_plugins: list[dict[str, Any]] = []
    entries: list[Any] = []
    marketplace_result: dict[str, Any] | None = None

    if not marketplace_path.is_file():
        marketplace_result = _result(
            marketplace_rel,
            schema_notes + [f"missing marketplace manifest: {marketplace_rel}"],
        )
        results.append(marketplace_result)
    else:
        try:
            data = json.loads(marketplace_path.read_text(encoding="utf-8"))
            parse_error = None
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            data = None
            parse_error = f"malformed JSON in {marketplace_rel}: {exc}"
        if parse_error is not None:
            marketplace_result = _result(marketplace_rel, schema_notes + [parse_error])
        else:
            errors = schema_notes + validate_instance(
                data, market_schema, market_schema, "$"
            )
            marketplace_result = _result(marketplace_rel, errors)
            if isinstance(data, dict) and isinstance(data.get("plugins"), list):
                entries = data["plugins"]
        results.append(marketplace_result)

    seen_names: dict[str, bool] = {}
    seen_sources: dict[str, bool] = {}
    referenced: set[str] = set()
    duplicates = 0
    missing_manifests = 0
    manifests_checked = 0
    remote = 0

    for entry in entries:
        if not isinstance(entry, dict):
            marketplace_plugins.append({"name": None, "source": None})
            continue
        name = entry.get("name") if isinstance(entry.get("name"), str) else None
        source = entry.get("source") if isinstance(entry.get("source"), str) else None
        marketplace_plugins.append({"name": name, "source": source})
        dup_errors = []
        if name is not None:
            if name in seen_names:
                duplicates += 1
                dup_errors.append(f"duplicate plugin name '{name}'")
            else:
                seen_names[name] = True
        if source is not None and not _is_remote(source):
            normalized = _norm_source(source)
            if normalized in seen_sources:
                duplicates += 1
                dup_errors.append(f"duplicate plugin source '{source}'")
            else:
                seen_sources[normalized] = True
            referenced.add(normalized)
        if source is None:
            if marketplace_result is not None and dup_errors:
                marketplace_result["errors"] = sorted(
                    set(marketplace_result["errors"]) | set(dup_errors)
                )
                marketplace_result["valid"] = False
            continue
        if _is_remote(source):
            remote += 1
            results.append(_result(source, dup_errors))
            continue
        manifests_checked += 1
        normalized = _norm_source(source)
        plugin_dir = base / source
        if not _inside(base, plugin_dir):
            results.append(_result(
                normalized,
                dup_errors + [f"source '{source}' escapes the marketplace root"],
            ))
            continue
        if not plugin_dir.is_dir():
            missing_manifests += 1
            results.append(_result(
                normalized,
                dup_errors + [f"source directory '{source}' does not exist"],
            ))
            continue
        manifest_rel = f"{normalized}/.cursor-plugin/plugin.json"
        manifest_path = plugin_dir / ".cursor-plugin" / "plugin.json"
        if not manifest_path.is_file():
            missing_manifests += 1
            results.append(_result(
                manifest_rel,
                dup_errors + [f"missing plugin manifest: {manifest_rel}"],
            ))
            continue
        plugin_data = None
        try:
            plugin_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            plugin_errors = validate_instance(
                plugin_data, plugin_schema, plugin_schema, "$"
            )
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            plugin_errors = [f"malformed JSON in {manifest_rel}: {exc}"]
        if (
            isinstance(plugin_data, dict)
            and name is not None
            and isinstance(plugin_data.get("name"), str)
            and plugin_data["name"] != name
        ):
            plugin_errors.append(
                f"$.name: plugin.json name '{plugin_data['name']}' does not match "
                f"marketplace entry name '{name}'"
            )
        results.append(_result(manifest_rel, dup_errors + plugin_errors))

    referenced_tops = {
        item.split("/")[0] for item in referenced if item and item != ".."
    }
    on_disk_plugins = 0
    orphans = 0
    try:
        children = sorted(base.iterdir(), key=lambda p: p.name)
    except OSError:
        children = []
    for child in children:
        if not child.is_dir() or child.name.startswith("."):
            continue
        found = None
        for candidate in MANIFEST_CANDIDATES:
            if (child / candidate).is_file():
                found = f"{child.name}/{candidate}"
                break
        if found is None:
            continue
        on_disk_plugins += 1
        if child.name not in referenced_tops:
            orphans += 1
            results.append(_result(
                found,
                [
                    f"orphan plugin directory '{child.name}' is not listed "
                    "in the marketplace"
                ],
            ))

    valid_count = sum(1 for row in results if row["valid"])
    counts = {
        "duplicates": duplicates,
        "entries": len(entries),
        "invalid": len(results) - valid_count,
        "manifests_checked": manifests_checked,
        "missing_manifests": missing_manifests,
        "on_disk_plugins": on_disk_plugins,
        "orphans": orphans,
        "remote": remote,
        "valid": valid_count,
    }
    return {
        "counts": counts,
        "marketplace": {"plugins": marketplace_plugins},
        "results": results,
    }


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


_FIXTURE_MARKET_SCHEMA = {
    "type": "object",
    "required": ["name", "plugins"],
    "additionalProperties": False,
    "properties": {
        "name": {"type": "string", "minLength": 1},
        "owner": {"$ref": "#/$defs/owner"},
        "metadata": {"type": "object"},
        "plugins": {"type": "array", "items": {"$ref": "#/$defs/pluginEntry"}},
    },
    "$defs": {
        "owner": {
            "type": "object",
            "required": ["name"],
            "additionalProperties": False,
            "properties": {"name": {"type": "string", "minLength": 1}},
        },
        "pluginEntry": {
            "type": "object",
            "required": ["name", "source"],
            "additionalProperties": False,
            "properties": {
                "name": {"type": "string", "minLength": 1, "pattern": NAME_PATTERN},
                "source": {"type": "string", "minLength": 1},
                "description": {"type": "string"},
            },
        },
    },
}
_FIXTURE_PLUGIN_SCHEMA = {
    "type": "object",
    "required": ["name"],
    "additionalProperties": False,
    "properties": {
        "name": {"type": "string", "minLength": 1, "pattern": NAME_PATTERN},
        "version": {"type": "string"},
        "description": {"type": "string"},
        "author": {"$ref": "#/$defs/author"},
    },
    "$defs": {
        "author": {
            "type": "object",
            "required": ["name"],
            "additionalProperties": False,
            "properties": {"name": {"type": "string", "minLength": 1}},
        }
    },
}


def _fixture(
    tmp: Path,
    name: str,
    plugins: Sequence[Mapping[str, str]],
    manifests: Mapping[str, object],
    write_schemas: bool = True,
) -> Path:
    root = tmp / name
    if write_schemas:
        _write(root, "schemas/marketplace.schema.json", json.dumps(_FIXTURE_MARKET_SCHEMA))
        _write(root, "schemas/plugin.schema.json", json.dumps(_FIXTURE_PLUGIN_SCHEMA))
    _write(
        root,
        ".cursor-plugin/marketplace.json",
        json.dumps({"name": "fixture-market", "plugins": plugins}),
    )
    for rel, payload in manifests.items():
        text = payload if isinstance(payload, str) else json.dumps(payload)
        _write(root, f"{rel}/.cursor-plugin/plugin.json", text)
    return root


_CLEAN_PLUGINS = [
    {"name": "alpha", "source": "alpha"},
    {"name": "beta", "source": "beta"},
]
_CLEAN_MANIFESTS = {
    "alpha": {"name": "alpha", "version": "1.0.0"},
    "beta": {"name": "beta", "version": "2.0.0"},
}


def _errors_for(result: dict[str, Any], path: str) -> list[str]:
    for row in result["results"]:
        if row["path"] == path:
            errors: list[str] = row["errors"]
            return errors
    return []


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: object, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)
        clean = _fixture(tmp, "clean", _CLEAN_PLUGINS, _CLEAN_MANIFESTS)
        result = inventory_marketplace(clean)
        expect(result["counts"] == {
            "duplicates": 0, "entries": 2, "invalid": 0,
            "manifests_checked": 2, "missing_manifests": 0,
            "on_disk_plugins": 2, "orphans": 0, "remote": 0, "valid": 3,
        }, "clean: exact counts")
        expect(result["marketplace"]["plugins"] == _CLEAN_PLUGINS,
               "clean: marketplace plugins")
        expect([row["path"] for row in result["results"]] == [
            ".cursor-plugin/marketplace.json",
            "alpha/.cursor-plugin/plugin.json",
            "beta/.cursor-plugin/plugin.json",
        ], "clean: result paths")
        expect(inventory_marketplace(clean) == result,
               "clean: deterministic on re-run")

        gap = _fixture(
            tmp, "gap",
            [{"name": "alpha", "source": "alpha"}, {"name": "beta"}],
            {"alpha": {"name": "alpha"}},
        )
        gap_result = inventory_marketplace(gap)
        expect(any("missing required field 'source'" in err
                   for err in _errors_for(gap_result, ".cursor-plugin/marketplace.json")),
               "gap: seeded missing field named")
        expect(gap_result["counts"]["invalid"] == 1, "gap: one invalid result")

        missing = _fixture(
            tmp, "missing",
            _CLEAN_PLUGINS + [{"name": "gamma", "source": "gamma"}],
            dict(_CLEAN_MANIFESTS),
        )
        missing_result = inventory_marketplace(missing)
        expect(missing_result["counts"]["missing_manifests"] == 1,
               "missing: missing_manifests count")
        expect(any("does not exist" in err
                   for err in _errors_for(missing_result, "gamma")),
               "missing: gamma result named")

        dupe_manifests = dict(_CLEAN_MANIFESTS)
        dupe_manifests["delta"] = {"name": "delta"}
        duped = _fixture(
            tmp, "duped",
            _CLEAN_PLUGINS + [{"name": "alpha", "source": "alpha"}],
            dupe_manifests,
        )
        duped_result = inventory_marketplace(duped)
        expect(duped_result["counts"]["duplicates"] == 2,
               "duped: duplicate name and source counted")
        expect(duped_result["counts"]["orphans"] == 1, "duped: orphan counted")
        expect(duped_result["counts"]["on_disk_plugins"] == 3,
               "duped: on-disk count")

        mismatch_manifests = dict(_CLEAN_MANIFESTS)
        mismatch_manifests["beta"] = {"name": "beta-2"}
        mismatched = _fixture(tmp, "mismatched", _CLEAN_PLUGINS, mismatch_manifests)
        mismatched_result = inventory_marketplace(mismatched)
        expect(any("does not match" in err
                   for err in _errors_for(
                       mismatched_result, "beta/.cursor-plugin/plugin.json")),
               "mismatch: name mismatch named")

        broken = _fixture(tmp, "broken", _CLEAN_PLUGINS,
                          {"alpha": "{not json", "beta": {"name": "beta"}})
        broken_result = inventory_marketplace(broken)
        expect(any("malformed JSON" in err
                   for err in _errors_for(
                       broken_result, "alpha/.cursor-plugin/plugin.json")),
               "broken: malformed JSON named")

        fallback = _fixture(
            tmp, "fallback",
            [{"name": "alpha", "source": "alpha"}, {"name": "beta"}],
            {"alpha": {"name": "alpha"}},
            write_schemas=False,
        )
        fallback_result = inventory_marketplace(fallback)
        expect(any("missing required field 'source'" in err
                   for err in _errors_for(
                       fallback_result, ".cursor-plugin/marketplace.json")),
               "fallback: embedded schema catches missing field")

        def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run([sys.executable, str(script), *args],
                                  capture_output=True, text=True, check=False)

        ok = run_cli("--root", str(clean))
        expect(ok.returncode == 0, "cli-clean: exits 0")
        try:
            payload = json.loads(ok.stdout)
            expect(payload["counts"]["valid"] == 3
                   and payload["results"][0]["valid"],
                   "cli-clean: JSON shape")
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-clean: JSON shape")
        expect(run_cli("--root", str(gap)).returncode == 1,
               "cli-gap: exits 1")
        expect(run_cli("--root", str(tmp / "nope")).returncode == 2,
               "cli-missing-root: exits 2")
        expect(run_cli().returncode == 2, "cli-no-root: exits 2")
    return 1 if failures else 0


def _usage_error(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only inventory of a plugins tree against its "
        ".cursor-plugin/marketplace.json; prints sorted JSON to stdout.",
        epilog="Exit codes: 0 = all manifests present and valid, "
        "1 = missing/invalid manifest findings, 2 = usage error. "
        "--self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument("--root", default=None,
                        help="plugins root holding .cursor-plugin/ (required)")
    parser.add_argument("--self-test", action="store_true",
                        help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if not args.root:
        parser.error("--root is required")
    root = Path(args.root)
    if not root.is_dir():
        return _usage_error(
            f"root '{root.as_posix()}' does not exist or is not a directory"
        )
    result = inventory_marketplace(root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["counts"]["invalid"] else 0


if __name__ == "__main__":
    sys.exit(main())       