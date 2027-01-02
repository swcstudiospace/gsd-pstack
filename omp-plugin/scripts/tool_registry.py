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

A code entry point may also carry a `gsd` binding: the name of the
Rust port of the same tool in the `gsd` binary (rust/gsd). The
binding is the tool's own name — the ports are the scripts of the
same names. `resolve_entry_point` turns a record into the command a
caller runs: the `gsd` port where the switch data
(omp-plugin/registry/gsd-switch.json) records it measured faster
than the Python script on this host class, the binary is present,
and the platform is x86-64 Linux; the Python script everywhere else
(phase 101: Python stays as the fallback, and a port that is not
faster is not switched over).

Standard library only, like the rest of the Core tooling. Exit codes:
0 ok, 1 validation/selection failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import socket
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

REGISTRY_REL = Path("omp-plugin/registry/tools.json")
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
KINDS = ("gsd", "swarm", "task")
COVERAGES = ("covered", "ww-task", "host-conditional", "refuse-when-absent")
ENTRY_TYPES = ("code", "contract")

# The subcommands of the Rust `gsd` binary (rust/gsd/src/main.rs HELP
# list). A registry `gsd` binding must name one of these. Kept in step
# with the binary by tests/test_gsd_switch.py, which reads the list
# back out of the binary's own help when a build is present.
GSD_SUBCOMMANDS = (
    "ai-spec-check",
    "bench-claim-check",
    "blast-radius-scan",
    "capture-queue",
    "cli-agent-lint",
    "codebase-inventory",
    "cursor-brief",
    "cursor-sdk-scan",
    "dispatch-events",
    "docs-ingest-inventory",
    "fanout-dispatch",
    "graphify-lite",
    "handoff-packet",
    "harness-drift",
    "lifecycle-next",
    "marketplace-inventory",
    "merge-conflict-scan",
    "milestone-close-check",
    "new-plugin-pr-check",
    "nyquist-gap-audit",
    "orchestrate-plan-check",
    "plan-import-check",
    "planning-health",
    "planning-stats",
    "poteto-explain",
    "pr-tidy-check",
    "progress-report",
    "pstack-docs-check",
    "ralph-milestone",
    "review-gate",
    "runner",
    "skill-chains",
    "sync-ledger",
    "thread-store",
    "verification-map-check",
    "work-digest",
    "workbook-select",
    "workbook-sync",
    "workflow-forensics",
    "workflow-stack",
)

SWITCH_REL = Path("omp-plugin/registry/gsd-switch.json")
GSD_BIN_REL = Path("rust/target/release/gsd")

# Argument surfaces that exist only in the Python scripts (rust/README.md
# records them per port). A caller passing one of these flags to a
# switched tool must run the script: the gsd port does not accept it.
# `--self-test` is script-only for every port. review-gate's two opt-in
# Substrate steps are env-gated (GSD_SUBSTRATE_VERDICTS), not arguments,
# so they have no entry here.
PYTHON_ONLY_FLAGS: dict[str, tuple[str, ...]] = {
    "planning-health": ("--write-consolidation-map",),
    "workbook-select": ("--log",),
    "sync-ledger": ("--confirm-live",),
}
PYTHON_ONLY_FLAGS_ALL = ("--self-test",)

# JSON-Schema-shaped contract for one tool record. The validator below
# is hand-rolled (stdlib only) but driven by this data so the schema is
# itself inspectable and testable.
TOOL_SCHEMA = {
    "type": "object",
    "required": [
        "name",
        "kind",
        "suite_entry",
        "workflow",
        "subagent",
        "skills",
        "cues",
        "verification",
        "termination",
        "failure",
        "coverage",
        "entry_point",
        "state_dir",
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
                "type": "array",
                "minItems": 3,
                "maxItems": 3,
                "items": [
                    {"type": "string", "minLength": 1},
                    {"type": "integer", "minimum": 1},
                    {"type": "string", "pattern": NAME_RE.pattern},
                ],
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
                "gsd": {"type": "string", "pattern": NAME_RE.pattern},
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
        "cue_namespace": {
            "type": "object",
            "required": ["version", "governed_by", "families"],
            "properties": {
                "version": {"type": "integer", "minimum": 1},
                "governed_by": {"type": "string", "minLength": 1},
                "families": {"type": "object"},
            },
        },
        "tools": {"type": "array", "minItems": 1, "items": TOOL_SCHEMA},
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
        if t == "array" and isinstance(value, list):
            return True
        if t == "object" and isinstance(value, dict):
            return True
        if t == "null" and value is None:
            return True
    return False


def _validate(value: object, schema: Mapping[str, Any], path: str, errors: list[str]) -> None:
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


def validate_registry(data: object) -> list[str]:
    """All contract violations in a parsed registry ([] = valid)."""
    errors: list[str] = []
    _validate(data, REGISTRY_SCHEMA, "registry", errors)
    if errors or not isinstance(data, dict):
        return errors
    tools = data.get("tools") or []
    namespace = data.get("cue_namespace")
    families: dict[str, list[int]] = {}
    if isinstance(namespace, dict):
        if namespace.get("version") != 1:
            errors.append(f"cue_namespace.version: must be 1 (got {namespace.get('version')!r})")
        governed_by = namespace.get("governed_by")
        if not isinstance(governed_by, str) or not governed_by.strip():
            errors.append("cue_namespace.governed_by: must be a non-empty string")
        raw_families = namespace.get("families")
        if not isinstance(raw_families, dict) or not raw_families:
            errors.append("cue_namespace.families: must be a non-empty object")
        else:
            for family, spec in raw_families.items():
                label = f"cue_namespace.families.{family}"
                if not isinstance(family, str) or not NAME_RE.match(family):
                    errors.append(f"{label}: family name must be kebab-case")
                if not isinstance(spec, dict):
                    errors.append(f"{label}: must be an object")
                    continue
                extra = sorted(set(spec) - {"description", "weights"})
                if extra:
                    errors.append(f"{label}: unknown key(s): {', '.join(extra)}")
                description = spec.get("description")
                if not isinstance(description, str) or not description.strip() or len(description) > 200:
                    errors.append(f"{label}.description: must be a non-empty string of at most 200 characters")
                weights = spec.get("weights")
                if (
                    not isinstance(weights, list)
                    or not weights
                    or any(not isinstance(w, int) or isinstance(w, bool) or not 2 <= w <= 5 for w in weights)
                    or len(set(weights)) != len(weights)
                ):
                    errors.append(f"{label}.weights: must be a non-empty list of unique integers in 2..5")
                    continue
                families[family] = weights
    names: set[str] = set()
    suite_claims: dict[str, object] = {}
    cue_owners: dict[str, object] = {}
    used_families: set[str] = set()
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
                errors.append(f"{label}: suite_entry {suite_entry!r} already claimed by {suite_claims[suite_entry]!r}")
            suite_claims[suite_entry] = name
        verification = tool.get("verification") or {}
        playbooks = verification.get("playbooks") or []
        seen_playbooks: set[str] = set()
        for playbook in playbooks:
            if not isinstance(playbook, str):
                continue
            if playbook in seen_playbooks:
                errors.append(f"{label}: verification.playbooks lists {playbook!r} more than once")
            seen_playbooks.add(playbook)
        artefacts = verification.get("artefacts") or []
        ww_task = verification.get("ww_task")
        coverage = tool.get("coverage")
        if not playbooks and not artefacts and not ww_task:
            errors.append(f"{label}: verification declares no leg (need a playbook, artefact or WW task)")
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
        cues = tool.get("cues") or []
        if cues and namespace is None:
            errors.append(f"{label}: declares cues but registry has no cue_namespace")
        for cue in cues:
            if not isinstance(cue, list) or len(cue) != 3:
                continue
            pattern, weight, family = cue
            if isinstance(pattern, str):
                try:
                    re.compile(pattern)
                except re.error as exc:
                    errors.append(f"{label}: cue pattern {pattern!r} does not compile: {exc}")
                owner = cue_owners.get(pattern)
                if owner is not None:
                    errors.append(f"{label}: cue pattern {pattern!r} is already allocated to tool {owner!r}")
                else:
                    cue_owners[pattern] = name
            if isinstance(family, str):
                used_families.add(family)
                if namespace is not None:
                    if family not in families:
                        errors.append(f"{label}: cue family {family!r} is not in the governed cue_namespace")
                    elif isinstance(weight, int) and not isinstance(weight, bool) and weight not in families[family]:
                        errors.append(
                            f"{label}: cue weight {weight} is not allowed by "
                            f"family {family!r} (allowed: {families[family]})"
                        )
        entry_point = tool.get("entry_point") or {}
        ref = entry_point.get("ref")
        if isinstance(ref, str) and "#" in ref:
            file_part = ref.split("#", 1)[0]
            if not file_part:
                errors.append(f"{label}: entry_point.ref {ref!r} has an anchor but no file")
        if "gsd" in entry_point:
            gsd = entry_point.get("gsd")
            if entry_point.get("type") != "code":
                errors.append(f"{label}: entry_point.gsd {gsd!r} is on a non-code entry point")
            elif gsd not in GSD_SUBCOMMANDS:
                errors.append(f"{label}: entry_point.gsd {gsd!r} is not a gsd subcommand")
            elif gsd != name:
                errors.append(
                    f"{label}: entry_point.gsd {gsd!r} must be the tool's own name "
                    f"({name!r}); the ports are the scripts of the same names"
                )
    for family in sorted(set(families) - used_families):
        errors.append(f"cue_namespace.families.{family}: not allocated to any cue")
    return errors


def load_registry(path: Path) -> dict[str, Any]:
    """Load and validate a registry file; raise ValueError on any problem."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"registry unreadable: {path}: {exc}") from exc
    try:
        data: dict[str, Any] = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"registry is not valid JSON: {path}: {exc}") from exc
    errors = validate_registry(data)
    if errors:
        raise ValueError("registry failed validation:\n" + "\n".join(f"  {e}" for e in errors))
    return data


def default_registry_path(repo: Path) -> Path:
    return repo / REGISTRY_REL


def tools_by_name(registry: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {tool["name"]: tool for tool in registry["tools"]}


def tool_by_suite_entry(registry: dict[str, Any], suite_entry: str) -> dict[str, Any] | None:
    tools: list[dict[str, Any]] = registry["tools"]
    for tool in tools:
        if tool.get("suite_entry") == suite_entry:
            return tool
    return None


def load_switch_data(path: Path) -> dict[str, Any]:
    """Load the phase-101 switch data; a missing file means nothing is
    switched over (the Python scripts run everywhere). A malformed file
    raises ValueError: a switch decision nobody can read must not
    silently change what callers run."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise ValueError(f"switch data unreadable: {path}: {exc}") from exc
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"switch data is not valid JSON: {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("entries", {}), dict):
        raise ValueError(f"switch data has no entries object: {path}")
    return data


def _switch_evidence_on_record(switch: dict[str, Any]) -> bool:
    """The switch data must carry its equivalence evidence: a `parity`
    reference (the corpus that proves the ports' outputs identical) and
    the `measured_commit` the timings and the corpus verdict belong to.
    A record without them switches nothing."""
    parity = switch.get("parity")
    commit = switch.get("measured_commit")
    return isinstance(parity, str) and bool(parity) and isinstance(commit, str) and bool(commit)


def find_gsd_binary(repo: Path, env: Mapping[str, str] | None = None) -> Path | None:
    """The gsd binary to run, or None. GSD_BIN names it explicitly;
    otherwise the release build of the checkout whose registry this is.
    A named-but-absent binary is absent: callers fall back to Python."""
    env = os.environ if env is None else env
    named = env.get("GSD_BIN")
    if named:
        # An explicit override is honoured only for a file actually
        # named `gsd`: the variable must not become a route to run an
        # arbitrary executable as if it were the port (F-7). A named
        # binary that fails the check is absent — never substituted.
        candidate = Path(named)
        if candidate.name == "gsd" and candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
        return None
    candidate = repo / GSD_BIN_REL
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return candidate
    return None


def resolve_entry_point(
    tool: dict[str, Any],
    repo: Path,
    switch: dict[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
    system: str | None = None,
    machine: str | None = None,
    hostname: str | None = None,
    args: Sequence[str] | None = None,
) -> dict[str, Any]:
    """The command a caller runs for one tool record.

    Returns the record's entry point plus `via` ("gsd" or "python") and
    `command` (argv prefix, arguments appended by the caller). The gsd
    port is chosen only when every phase-101 condition holds: the record
    carries a binding, the platform is x86-64 Linux (the Rust ports
    target it; elsewhere Python is the fallback), a binary is present,
    the switch data records the port as switched — which the timing
    run only sets where the port measured faster than the script — the
    host is the host the switch data was measured on (a `host` field in
    the switch data binds the decision to that host; timings measured
    elsewhere are not evidence here), the switch data carries its
    equivalence evidence (`parity` and `measured_commit`: a record
    without them switches nothing — timings alone never route a caller
    to a port whose output equivalence is not on record), and the
    caller's `args` carry no Python-only flag for the tool (see
    PYTHON_ONLY_FLAGS). `args=None` means the caller's arguments are
    unknown: every port has a Python-only surface (`--self-test`), so
    unknown arguments resolve to Python — a caller that knows its
    arguments passes them, an empty sequence for a bare invocation.
    """
    entry_point = dict(tool["entry_point"])
    ref = entry_point["ref"]
    resolved = {**entry_point, "via": "python", "command": ["python3", ref]}
    sub = entry_point.get("gsd")
    if not isinstance(sub, str):
        return resolved
    system = platform.system() if system is None else system
    machine = platform.machine() if machine is None else machine
    if system != "Linux" or machine not in ("x86_64", "AMD64"):
        return resolved
    if switch is None:
        switch = load_switch_data(repo / SWITCH_REL)
    measured_host = switch.get("host")
    expected_host: str | None = None
    if isinstance(measured_host, str) and measured_host:
        expected_host = measured_host
    elif isinstance(measured_host, dict):
        name = measured_host.get("hostname")
        if isinstance(name, str) and name:
            expected_host = name
    if expected_host is not None:
        hostname = socket.gethostname() if hostname is None else hostname
        if hostname != expected_host:
            return resolved
    if not _switch_evidence_on_record(switch):
        return resolved
    entry = (switch.get("entries") or {}).get(sub)
    if not isinstance(entry, dict) or entry.get("switched") is not True:
        return resolved
    python_only = PYTHON_ONLY_FLAGS_ALL + PYTHON_ONLY_FLAGS.get(sub, ())
    if args is None:
        # Arguments unknown: every port has a Python-only surface, so
        # the conservative resolution is the script.
        return resolved
    if any(token == flag or token.startswith(flag + "=") for token in args for flag in python_only):
        return resolved
    binary = find_gsd_binary(repo, env)
    if binary is None:
        return resolved
    resolved["via"] = "gsd"
    resolved["command"] = [str(binary), sub]
    return resolved


def _fixture_registry() -> dict[str, Any]:
    return {
        "registry_version": 1,
        "cue_namespace": {
            "version": 1,
            "governed_by": "fixture",
            "families": {
                "capability": {
                    "description": "fixture capability cues",
                    "weights": [2, 3, 4, 5],
                }
            },
        },
        "tools": [
            {
                "name": "alpha-tool",
                "kind": "task",
                "suite_entry": "alpha-entry",
                "workflow": "alpha workflow",
                "subagent": "single worker",
                "skills": [],
                "cues": [[r"\balpha\b", 2, "capability"]],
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
        "playbooks": [],
        "artefacts": [],
        "done_check": "x",
        "ww_task": None,
    }
    check(any("no leg" in e for e in validate_registry(bad)), "legless verification caught")

    bad = json.loads(json.dumps(good))
    bad["tools"][0]["coverage"] = "ww-task"
    check(any("ww_task" in e for e in validate_registry(bad)), "ww-task coverage without task caught")

    bad = json.loads(json.dumps(good))
    bad["tools"][0]["cues"] = [["[unclosed", 2, "capability"]]
    check(any("does not compile" in e for e in validate_registry(bad)), "bad cue regex caught")

    bad = json.loads(json.dumps(good))
    bad["tools"][0]["cues"] = [[r"\balpha\b", 2]]
    check(any("fewer than minItems" in e for e in validate_registry(bad)), "2-tuple cue rejected")

    bad = json.loads(json.dumps(good))
    del bad["cue_namespace"]
    check(any("no cue_namespace" in e for e in validate_registry(bad)), "cues without namespace rejected")

    bad = json.loads(json.dumps(good))
    bad["tools"][0]["cues"] = [[r"\balpha\b", 2, "unknown"]]
    check(any("not in the governed cue_namespace" in e for e in validate_registry(bad)), "unknown cue family rejected")

    bad = json.loads(json.dumps(good))
    bad["cue_namespace"]["families"]["capability"]["weights"] = [2, 3, 4]
    bad["tools"][0]["cues"] = [[r"\balpha\b", 5, "capability"]]
    check(any("not allowed by family" in e for e in validate_registry(bad)), "disallowed cue weight rejected")

    bad = json.loads(json.dumps(good))
    second = json.loads(json.dumps(bad["tools"][0]))
    second["name"] = "beta-tool"
    second["suite_entry"] = "beta-entry"
    second["state_dir"] = ".gsd/beta-tool"
    bad["tools"].append(second)
    check(any("already allocated" in e for e in validate_registry(bad)), "duplicate cue pattern rejected")

    bad = json.loads(json.dumps(good))
    bad["cue_namespace"]["families"]["spare"] = {"description": "unused", "weights": [2]}
    check(any("not allocated to any cue" in e for e in validate_registry(bad)), "unallocated family rejected")

    bad = json.loads(json.dumps(good))
    bad["cue_namespace"]["version"] = 2
    check(any("must be 1" in e for e in validate_registry(bad)), "bad namespace version rejected")

    bad = json.loads(json.dumps(good))
    del bad["cue_namespace"]["governed_by"]
    check(any("governed_by" in e for e in validate_registry(bad)), "missing governed_by rejected")

    bad = json.loads(json.dumps(good))
    bad["cue_namespace"]["families"]["capability"]["weights"] = [2, 9]
    check(any("unique integers in 2..5" in e for e in validate_registry(bad)), "bad family weights rejected")

    bad = json.loads(json.dumps(good))
    bad["tools"][0]["entry_point"]["gsd"] = "alpha-tool"
    check(any("non-code" in e for e in validate_registry(bad)), "gsd binding on a contract entry rejected")

    bad = json.loads(json.dumps(good))
    bad["tools"][0]["entry_point"] = {"type": "code", "ref": "omp-plugin/scripts/alpha_tool.py", "gsd": "nope"}
    check(any("not a gsd subcommand" in e for e in validate_registry(bad)), "unknown gsd subcommand rejected")

    bad = json.loads(json.dumps(good))
    bad["tools"][0]["entry_point"] = {
        "type": "code",
        "ref": "omp-plugin/scripts/alpha_tool.py",
        "gsd": "harness-drift",
    }
    check(any("own name" in e for e in validate_registry(bad)), "gsd binding must be the tool's own name")

    good_gsd = json.loads(json.dumps(good))
    good_gsd["tools"][0]["name"] = "harness-drift"
    good_gsd["tools"][0]["state_dir"] = ".gsd/harness-drift"
    good_gsd["tools"][0]["entry_point"] = {
        "type": "code",
        "ref": "omp-plugin/scripts/harness_drift.py",
        "gsd": "harness-drift",
    }
    check(validate_registry(good_gsd) == [], "gsd-bound code entry validates")

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        tool = good_gsd["tools"][0]
        switched = {
            "parity": "fixture parity corpus reference",
            "measured_commit": "fixture-commit",
            "entries": {"harness-drift": {"switched": True}},
        }
        unswitched = {"entries": {"harness-drift": {"switched": False}}}
        binary = repo / GSD_BIN_REL
        binary.parent.mkdir(parents=True)
        binary.write_text("#!/bin/sh\n", encoding="utf-8")
        binary.chmod(0o755)
        resolved = resolve_entry_point(tool, repo, switch=switched, env={}, system="Linux", machine="x86_64", args=[])
        check(
            resolved["via"] == "gsd" and resolved["command"] == [str(binary), "harness-drift"],
            "switched port with binary resolves to gsd",
        )
        resolved = resolve_entry_point(tool, repo, switch=switched, env={}, system="Linux", machine="x86_64")
        check(resolved["via"] == "python", "unknown arguments resolve to python (every port has a Python-only surface)")
        no_evidence = {"entries": {"harness-drift": {"switched": True}}}
        resolved = resolve_entry_point(
            tool, repo, switch=no_evidence, env={}, system="Linux", machine="x86_64", args=[]
        )
        check(resolved["via"] == "python", "switch data without parity evidence switches nothing")
        resolved = resolve_entry_point(tool, repo, switch=unswitched, env={}, system="Linux", machine="x86_64")
        check(resolved["via"] == "python", "unswitched port stays on python")
        resolved = resolve_entry_point(tool, repo, switch=switched, env={}, system="Darwin", machine="arm64")
        check(resolved["via"] == "python", "non-x86-64-linux host falls back to python")
        binary.unlink()
        resolved = resolve_entry_point(tool, repo, switch=switched, env={}, system="Linux", machine="x86_64")
        check(resolved["via"] == "python", "missing binary falls back to python")
        binary.write_text("#!/bin/sh\n", encoding="utf-8")
        binary.chmod(0o755)
        host_bound = {
            "host": "measure-host",
            "parity": "fixture parity corpus reference",
            "measured_commit": "fixture-commit",
            "entries": {"harness-drift": {"switched": True}},
        }
        resolved = resolve_entry_point(
            tool, repo, switch=host_bound, env={}, system="Linux", machine="x86_64", hostname="other-host", args=[]
        )
        check(resolved["via"] == "python", "switch data measured on another host switches nothing here")
        resolved = resolve_entry_point(
            tool, repo, switch=host_bound, env={}, system="Linux", machine="x86_64", hostname="measure-host", args=[]
        )
        check(resolved["via"] == "gsd", "switch data applies on the host it was measured on")
        resolved = resolve_entry_point(
            tool, repo, switch=switched, env={}, system="Linux", machine="x86_64", args=["--self-test"]
        )
        check(resolved["via"] == "python", "a Python-only flag resolves to the script")
        resolved = resolve_entry_point(
            tool,
            repo,
            switch=switched,
            env={},
            system="Linux",
            machine="x86_64",
            args=["--write-consolidation-map=/tmp/x.json"],
        )
        check(resolved["via"] == "gsd", "a flag belonging to another tool does not block this one")
        resolved = resolve_entry_point(
            tool, repo, switch=switched, env={}, system="Linux", machine="x86_64", args=["--self-test=1"]
        )
        check(resolved["via"] == "python", "the --flag=value form of a Python-only flag also resolves to the script")
        impostor = repo / "not-gsd"
        impostor.write_text("#!/bin/sh\n", encoding="utf-8")
        impostor.chmod(0o755)
        resolved = resolve_entry_point(
            tool, repo, switch=switched, env={"GSD_BIN": str(impostor)}, system="Linux", machine="x86_64"
        )
        check(resolved["via"] == "python", "GSD_BIN naming a non-gsd file is not honoured")
        check(load_switch_data(repo / SWITCH_REL) == {}, "missing switch data switches nothing")

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "tools.json"
        path.write_text(json.dumps(good), encoding="utf-8")
        loaded = load_registry(path)
        check(tools_by_name(loaded)["alpha-tool"]["kind"] == "task", "load + index by name")
        by_entry = tool_by_suite_entry(loaded, "alpha-entry")
        check(by_entry is not None and by_entry["name"] == "alpha-tool", "index by suite entry")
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
    parser.add_argument(
        "--repo", type=Path, default=Path("."), help="repository root holding omp-plugin/registry/tools.json"
    )
    parser.add_argument(
        "--registry", type=Path, default=None, help="registry file (default: <repo>/omp-plugin/registry/tools.json)"
    )
    parser.add_argument("--validate", action="store_true", help="validate and report")
    parser.add_argument("--name", default=None, help="print one tool record as JSON")
    parser.add_argument(
        "--resolve",
        default=None,
        help="print one tool record with its entry point resolved to the command a caller runs",
    )
    parser.add_argument(
        "--resolve-args",
        default=None,
        help="whitespace-separated arguments the caller intends to pass (with --resolve; "
        "an empty value means a bare invocation). Without it the arguments are unknown "
        "and the resolution is conservative: the Python script. A Python-only flag "
        "in the arguments also resolves to the Python script",
    )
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
    if args.resolve:
        tool = tools_by_name(registry).get(args.resolve)
        if tool is None:
            print(f"no tool named {args.resolve!r} in {path}")
            return 1
        record = json.loads(json.dumps(tool))
        try:
            record["entry_point"] = resolve_entry_point(
                record,
                args.repo,
                args=None if args.resolve_args is None else args.resolve_args.split(),
            )
        except ValueError as exc:
            print(str(exc))
            return 1
        print(json.dumps(record, indent=2))
        return 0
    print(f"OK: registry valid ({len(registry['tools'])} tools) at {path}")
    for tool in registry["tools"]:
        print(
            f"  {tool['name']:<18} {tool['kind']:<6} suite={tool.get('suite_entry') or '-'} coverage={tool['coverage']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
