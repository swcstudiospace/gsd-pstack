#!/usr/bin/env python3
"""Validator for the orchestration tool registry (omp-plugin/registry/tools.json).

The registry is the frozen P4 interface: one ENTRY per suite_route.py
_ENTRIES key, each entry carrying selection cues, the subagent kind that
runs it, its skill/workbook couplings from command-suite.md, and its
termination / failure behaviour. This lint enforces that contract as a
mechanism rather than a guideline:

* every entry has exactly the frozen fields, correctly typed, with
  non-empty strings/lists where the interface requires them;
* enum fields stay inside their allowlists;
* entry names are unique;
* the registry name set drifts against suite_route.py _ENTRIES keys
  (``lifecycle``/``fallback`` excluded, mirroring catalog_lint's
  ROUTE_EXCLUDED) is reported, never silently tolerated.

Usage:
    registry_lint.py validate [PATH] [--repo ROOT]
    registry_lint.py [--repo ROOT]          (same as validate)
    registry_lint.py --self-test

PATH defaults to omp-plugin/registry/tools.json relative to --repo.
A relative PATH is also resolved relative to --repo; an absolute PATH
is used as given.

Exit codes: 0 = valid, 1 = violations (one line each: entry, field,
problem), 2 = usage / IO / parse error.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

REGISTRY_REL = Path("omp-plugin/registry/tools.json")
ROUTE_REL = Path("omp-plugin/scripts/suite_route.py")

# Mirror catalog_lint: lifecycle/fallback are router infrastructure,
# not registry tools.
ROUTE_EXCLUDED = {"lifecycle", "fallback"}

ENTRY_FIELDS = (
    "name",
    "selection_cues",
    "subagent_kind",
    "skills",
    "workbooks",
    "termination",
    "failure_behaviour",
    "coverage_status",
)
TOP_LEVEL_FIELDS = {"version", "tools", "_note"}
SUBAGENT_KINDS = {"swarm", "gsd-core", "task"}
COVERAGE_STATUSES = {"covered", "partial", "blocked", "unknown"}


def parse_route_keys(text: str) -> set[str]:
    """Extract suite_route.py _ENTRIES keys textually (as catalog_lint does)."""
    names = re.findall(r'"entry"\s*:\s*"([^"]+)"', text)
    return set(names) - ROUTE_EXCLUDED


# Catalog-lint-compatible alias.
parse_route = parse_route_keys


def _is_non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _validate_str_list(
    label: str,
    field: str,
    value: Any,
    violations: list[str],
    *,
    allow_empty: bool,
) -> None:
    if not isinstance(value, list):
        violations.append(f"{label}: {field}: must be a list of strings")
        return
    if not value and not allow_empty:
        violations.append(f"{label}: {field}: must be a non-empty list")
        return
    for item in value:
        if not _is_non_empty_str(item):
            violations.append(
                f"{label}: {field}: entries must be non-empty strings"
            )
            return


def validate_data(data: Any, route_keys: set[str] | None = None) -> list[str]:
    """Validate parsed registry JSON against the frozen interface.

    Returns one ``"<entry>: <field>: <problem>"`` line per violation
    ([] when valid). When route_keys is given, name-set drift against
    suite_route.py is reported as additional violations.
    """
    violations: list[str] = []
    if not isinstance(data, dict):
        return ["<registry>: tools: top level must be a JSON object"]

    for field in sorted(set(data) - TOP_LEVEL_FIELDS):
        violations.append(f"<registry>: {field}: unknown top-level field")

    version = data.get("version")
    if isinstance(version, bool) or version != 1:
        violations.append("<registry>: version: must be integer 1")

    if "_note" in data and not isinstance(data["_note"], str):
        violations.append("<registry>: _note: must be a string")

    tools = data.get("tools")
    if not isinstance(tools, list):
        violations.append("<registry>: tools: must be a list of entries")
        return violations
    if not tools:
        violations.append("<registry>: tools: must be a non-empty list")

    seen: dict[str, int] = {}
    names: set[str] = set()
    for index, entry in enumerate(tools):
        if not isinstance(entry, dict):
            violations.append(f"tools[{index}]: tools: entry must be an object")
            continue

        raw_name = entry.get("name")
        label = raw_name if _is_non_empty_str(raw_name) else f"tools[{index}]"

        for field in ENTRY_FIELDS:
            if field not in entry:
                violations.append(f"{label}: {field}: missing required field")
        for field in sorted(set(entry) - set(ENTRY_FIELDS)):
            violations.append(f"{label}: {field}: unknown entry field")

        if "name" in entry:
            if not _is_non_empty_str(raw_name):
                violations.append(f"{label}: name: must be a non-empty string")
            else:
                names.add(raw_name)
                if raw_name in seen:
                    violations.append(f"{label}: name: duplicate entry name")
                seen[raw_name] = index

        if "selection_cues" in entry:
            _validate_str_list(
                label,
                "selection_cues",
                entry["selection_cues"],
                violations,
                allow_empty=False,
            )

        if "subagent_kind" in entry:
            kind = entry["subagent_kind"]
            if not isinstance(kind, str) or kind not in SUBAGENT_KINDS:
                violations.append(
                    f"{label}: subagent_kind: must be one of "
                    f"{sorted(SUBAGENT_KINDS)} (got {kind!r})"
                )

        coverage = entry.get("coverage_status")
        allow_empty_lists = coverage == "blocked"
        for field in ("skills", "workbooks"):
            if field in entry:
                _validate_str_list(
                    label,
                    field,
                    entry[field],
                    violations,
                    allow_empty=allow_empty_lists,
                )

        for field in ("termination", "failure_behaviour"):
            if field in entry and not _is_non_empty_str(entry[field]):
                violations.append(f"{label}: {field}: must be a non-empty string")

        if "coverage_status" in entry:
            if not isinstance(coverage, str) or coverage not in COVERAGE_STATUSES:
                violations.append(
                    f"{label}: coverage_status: must be one of "
                    f"{sorted(COVERAGE_STATUSES)} (got {coverage!r})"
                )

    if route_keys is not None:
        for name in sorted(names - route_keys):
            violations.append(
                f"{name}: name: registry entry not in suite_route.py _ENTRIES"
            )
        for name in sorted(route_keys - names):
            violations.append(
                f"{name}: name: missing from registry "
                "(present in suite_route.py _ENTRIES)"
            )

    return violations


# Alias: descriptive name for the same validator.
validate_registry = validate_data


def lint_repo(root: Path, registry_path: Path | None = None) -> tuple[int, str]:
    """Validate the registry under root; return (exit_code, output)."""
    if registry_path is None:
        registry_file = root / REGISTRY_REL
    elif registry_path.is_absolute():
        registry_file = registry_path
    else:
        registry_file = root / registry_path
    route_file = root / ROUTE_REL

    missing = [p for p in (registry_file, route_file) if not p.is_file()]
    if missing:
        return 2, "\n".join(f"MISSING: {p}" for p in missing)

    try:
        registry_text = registry_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return 2, f"ERROR: cannot read {registry_file}: {exc}"
    try:
        data = json.loads(registry_text)
    except json.JSONDecodeError as exc:
        return 2, f"PARSE ERROR: {registry_file}: {exc}"

    try:
        route_text = route_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return 2, f"ERROR: cannot read {route_file}: {exc}"
    route_keys = parse_route_keys(route_text)
    if not route_keys:
        return 2, f"PARSE ERROR: {route_file}: no _ENTRIES keys found"

    violations = validate_data(data, route_keys)
    if violations:
        lines = [f"INVALID: {len(violations)} violation(s) in {REGISTRY_REL}"]
        lines += [f"  {v}" for v in violations]
        return 1, "\n".join(lines)

    tools = data["tools"]
    joined = ", ".join(entry["name"] for entry in tools)
    return 0, f"OK: registry valid ({len(tools)} entries): {joined}"


def write_mini_repo(
    root: Path,
    data: Any,
    route_names: tuple[str, ...] = ("alpha-entry", "beta-entry"),
    *,
    omit_route: bool = False,
) -> None:
    """Write a minimal repo replica (registry + suite_route keys) for tests."""
    registry_file = root / REGISTRY_REL
    registry_file.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        registry_file.write_text(data, encoding="utf-8")
    else:
        registry_file.write_text(json.dumps(data), encoding="utf-8")
    if omit_route:
        return
    route_file = root / ROUTE_REL
    route_file.parent.mkdir(parents=True, exist_ok=True)
    lines = ["_ENTRIES = ["]
    for name in route_names:
        lines.append(f'    {{"entry": "{name}"}},')
    lines.append("]")
    route_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def mini_entry(name: str, **overrides: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "name": name,
        "selection_cues": ["alpha cue"],
        "subagent_kind": "task",
        "skills": ["plugins/example/skills/example/SKILL.md"],
        "workbooks": ["omp-plugin/docs/command-suite.md#alpha-entry"],
        "termination": "done when the check passes",
        "failure_behaviour": "stop and report blockers to HITL",
        "coverage_status": "covered",
    }
    entry.update(overrides)
    return entry


def run_main(argv: list[str] | None = None) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = main(argv)
    return code, buf.getvalue()


def self_test() -> int:
    failures = 0

    def check(label: str, ok: bool, code: int, out: str) -> None:
        nonlocal failures
        print(f"{'PASS' if ok else 'FAIL'}: {label} (exit {code})")
        if not ok:
            print(out)
            failures += 1

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)

        ok_root = base / "ok"
        write_mini_repo(
            ok_root,
            {"version": 1, "tools": [mini_entry("alpha-entry"), mini_entry("beta-entry")]},
        )
        code, out = lint_repo(ok_root)
        check("valid mini registry passes", code == 0, code, out)

        cues_root = base / "empty-cues"
        write_mini_repo(
            cues_root,
            {
                "version": 1,
                "tools": [
                    mini_entry("alpha-entry", selection_cues=[]),
                    mini_entry("beta-entry"),
                ],
            },
        )
        code, out = lint_repo(cues_root)
        check(
            "empty selection_cues exits 1",
            code == 1 and "alpha-entry" in out and "selection_cues" in out,
            code,
            out,
        )

        dup_root = base / "duplicate"
        write_mini_repo(
            dup_root,
            {
                "version": 1,
                "tools": [mini_entry("alpha-entry"), mini_entry("alpha-entry")],
            },
            route_names=("alpha-entry",),
        )
        code, out = lint_repo(dup_root)
        check(
            "duplicate name exits 1",
            code == 1 and "alpha-entry" in out and "duplicate" in out,
            code,
            out,
        )

        enum_root = base / "bad-enum"
        write_mini_repo(
            enum_root,
            {
                "version": 1,
                "tools": [
                    mini_entry("alpha-entry", subagent_kind="bogus"),
                    mini_entry("beta-entry"),
                ],
            },
        )
        code, out = lint_repo(enum_root)
        check(
            "unknown subagent_kind exits 1",
            code == 1 and "alpha-entry" in out and "subagent_kind" in out,
            code,
            out,
        )

        drift_root = base / "drift"
        write_mini_repo(
            drift_root,
            {
                "version": 1,
                "tools": [
                    mini_entry("alpha-entry"),
                    mini_entry("beta-entry"),
                    mini_entry("extra-entry"),
                ],
            },
        )
        code, out = lint_repo(drift_root)
        check(
            "drift extra entry exits 1",
            code == 1 and "extra-entry" in out and "not in suite_route" in out,
            code,
            out,
        )

        missing_root = base / "missing"
        write_mini_repo(
            missing_root,
            {"version": 1, "tools": [mini_entry("alpha-entry")]},
            omit_route=True,
        )
        code, out = lint_repo(missing_root)
        check("missing suite_route exits 2", code == 2, code, out)

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Validate omp-plugin/registry/tools.json against the "
        "frozen registry interface and suite_route.py _ENTRIES keys.",
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="repo root containing omp-plugin/... (default: cwd)",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run tempfile fixture self-tests",
    )
    subparsers = parser.add_subparsers(dest="command")
    validate_parser = subparsers.add_parser(
        "validate",
        help="validate the registry (default when no subcommand is given)",
    )
    validate_parser.add_argument(
        "path",
        nargs="?",
        default=None,
        help=f"registry path (default: {REGISTRY_REL} relative to --repo)",
    )
    validate_parser.add_argument(
        "--repo",
        default=None,
        dest="validate_repo",
        help="repo root containing omp-plugin/... (overrides top-level --repo)",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    repo = Path(getattr(args, "validate_repo", None) or args.repo)
    registry_path = Path(args.path) if getattr(args, "path", None) else None
    code, output = lint_repo(repo, registry_path)
    print(output)
    return code


if __name__ == "__main__":
    sys.exit(main())
