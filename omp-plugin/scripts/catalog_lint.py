#!/usr/bin/env python3
"""Drift guard keeping the command-suite trio in sync -- and the
TypeScript router twin in full-table parity with the Python router.

The same suite-entry set is stated in three places that must agree:

* omp-plugin/docs/command-suite.md -- coupled-entry headings
* omp-plugin/skills/gsd-poteto/SKILL.md -- Suite selection table (entry column)
* omp-plugin/scripts/suite_route.py -- _ENTRIES table entry keys

Why: drift already bit twice -- entry counts stated in prose went stale
against the tables, and AUDIT pairings (audit-sweep / secure-gate style
entries) diverged between the catalog, the SKILL table, and the router.
This lint makes the three sets equal or fails, instead of relying on
readers noticing.

The fourth source, omp-plugin/scripts/suite_route.ts, is a full second
implementation of the router table (entry keys, shapes, workbooks,
done-checks, scoring patterns, PRIORITY order, CONFIDENCE_THRESHOLD).
It used to sit outside this guard, covered only by the 13 shared
self-test fixtures both routers run; table drift beyond those fixtures
would have passed silently (Phase 1 forensic, defect D4). This lint now
also parses both router tables and fails on any difference between
them, so the twin is guarded on its whole table, not on fixtures.

Exclusions (non-entries, present in only one source by design):
catalog headings Root lifecycle mapping, ralph-exec hardening,
Core tools, and Watch-vs-land precedence; the SKILL lifecycle and
fallback rows; and the route lifecycle/fallback entries. The twin
parity check has no exclusions: the TS table mirrors the Python table
in full, lifecycle and fallback included.

Usage:
    catalog_lint.py [--repo ROOT]
    catalog_lint.py --self-test

Exit codes: 0 = in sync, 1 = drift, 2 = missing file(s).
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import io
import re
import sys
import tempfile
from pathlib import Path

CATALOG_REL = Path("omp-plugin/docs/command-suite.md")
SKILL_REL = Path("omp-plugin/skills/gsd-poteto/SKILL.md")
ROUTE_REL = Path("omp-plugin/scripts/suite_route.py")
ROUTE_TS_REL = Path("omp-plugin/scripts/suite_route.ts")

NON_ENTRY_HEADINGS = {
    "Root lifecycle mapping",
    "ralph-exec hardening",
    "Core tools",
    "Watch-vs-land precedence",
}
ROUTE_EXCLUDED = {"lifecycle", "fallback"}

_ENTRY_FIELDS = ("entry", "shape", "workbook", "done_check")


def parse_catalog(text: str) -> set[str]:
    headings = re.findall(r"^##\s+(.+?)\s*$", text, re.MULTILINE)
    return {h.strip() for h in headings} - NON_ENTRY_HEADINGS


def parse_skill(text: str) -> set[str]:
    entries = set()
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if "Suite selection" in line:
            start = i
            break
    if start is None:
        return entries
    in_table = False
    for line in lines[start + 1:]:
        stripped = line.strip()
        if not stripped.startswith("|"):
            if in_table:
                break
            continue
        in_table = True
        parts = stripped.split("|")
        if len(parts) in (0, 1, 2, 3):
            continue
        cell = parts[2].strip()
        if not cell or cell.lower() == "suite entry":
            continue
        if set(cell).issubset({"-", ":", " "}):
            continue
        token = cell.split()[0].strip("`").split("(")[0]
        if token in ROUTE_EXCLUDED or cell.lower().startswith("fall back"):
            continue
        entries.add(token)
    return entries



def parse_route(text: str) -> set[str]:
    names = re.findall(r'"entry"\s*:\s*"([^"]+)"', text)
    return set(names) - ROUTE_EXCLUDED


# ---------------------------------------------------------------------------
# Twin parity: full-table comparison of suite_route.py vs suite_route.ts.
#
# The Python table is literal data, so it is read with ast.literal_eval.
# The TS table is parsed with a small string-aware scanner (the file is a
# zero-dependency type-stripped script; there is no TS parser available
# to a stdlib-only Python lint, and none is needed for this regular
# table shape). TS string escapes are decoded so a pattern written
# "\\b" in TS compares equal to the Python raw string r"\b".
# ---------------------------------------------------------------------------


def _normalize_table(entries, priority, threshold):
    norm_entries = []
    for entry in entries:
        row = {field: entry.get(field) for field in _ENTRY_FIELDS}
        row["patterns"] = [
            (str(pattern), int(weight))
            for pattern, weight in entry.get("patterns", [])
        ]
        norm_entries.append(row)
    return {
        "entries": norm_entries,
        "priority": list(priority) if priority is not None else None,
        "threshold": threshold,
    }


def parse_route_table_py(text: str) -> dict:
    """Extract _ENTRIES / PRIORITY / CONFIDENCE_THRESHOLD from suite_route.py."""
    tree = ast.parse(text)
    values = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if isinstance(target, ast.Name) and target.id in (
            "_ENTRIES",
            "PRIORITY",
            "CONFIDENCE_THRESHOLD",
        ):
            values[target.id] = ast.literal_eval(node.value)
    if "_ENTRIES" not in values:
        raise ValueError("suite_route.py: no _ENTRIES assignment found")
    return _normalize_table(
        values["_ENTRIES"],
        values.get("PRIORITY"),
        values.get("CONFIDENCE_THRESHOLD"),
    )


def _decode_ts_string(raw: str) -> str:
    out = []
    simple = {
        "n": "\n",
        "t": "\t",
        "r": "\r",
        "b": "\b",
        "f": "\f",
        "v": "\v",
        "0": "\0",
    }
    i = 0
    while i < len(raw):
        ch = raw[i]
        if ch == "\\" and i + 1 < len(raw):
            nxt = raw[i + 1]
            if nxt == "u" and i + 6 <= len(raw):
                try:
                    out.append(chr(int(raw[i + 2: i + 6], 16)))
                    i += 6
                    continue
                except ValueError:
                    pass
            out.append(simple.get(nxt, nxt))
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _scan_balanced(text: str, start: int) -> tuple[str, int]:
    """Return (block, end) for the bracket block opening at text[start].

    String-aware: brackets inside quoted strings do not count.
    """
    pairs = {"[": "]", "{": "}", "(": ")"}
    open_ch = text[start]
    close_ch = pairs[open_ch]
    depth = 0
    in_str = None
    i = start
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("\"", "'"):
            in_str = ch
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start: i + 1], i + 1
        i += 1
    raise ValueError(f"unbalanced {open_ch!r} block at offset {start}")


def _scan_ts_string(text: str, start: int) -> tuple[str, int]:
    """Scan a double-quoted TS string at text[start]; return (value, end)."""
    if text[start] != '"':
        raise ValueError(f"expected string at offset {start}")
    raw = []
    i = start + 1
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            raw.append(text[i: i + 2])
            i += 2
            continue
        if ch == '"':
            return _decode_ts_string("".join(raw)), i + 1
        raw.append(ch)
        i += 1
    raise ValueError(f"unterminated string at offset {start}")


def _ts_field(obj: str, name: str):
    match = re.search(rf"\b{re.escape(name)}\s*:\s*", obj)
    if not match:
        return None
    value, _ = _scan_ts_string(obj, match.end())
    return value


def _ts_patterns(obj: str) -> list:
    match = re.search(r"\bpatterns\s*:\s*", obj)
    if not match:
        return []
    block, _ = _scan_balanced(obj, match.end())
    patterns = []
    i = 0
    while i < len(block):
        if block[i] == '"':
            pattern, end = _scan_ts_string(block, i)
            rest = re.match(r"\s*,\s*(\d+)\s*\]", block[end:])
            if not rest:
                raise ValueError("malformed pattern pair in TS table")
            patterns.append((pattern, int(rest.group(1))))
            i = end + rest.end()
        else:
            i += 1
    return patterns


def _ts_objects(block: str) -> list[str]:
    objects = []
    i = 0
    while i < len(block):
        ch = block[i]
        if ch == '"':
            _, i = _scan_ts_string(block, i)
            continue
        if ch == "{":
            obj, i = _scan_balanced(block, i)
            objects.append(obj)
            continue
        i += 1
    return objects


def parse_route_table_ts(text: str) -> dict:
    """Extract ENTRIES / PRIORITY / CONFIDENCE_THRESHOLD from suite_route.ts."""
    entries_match = re.search(r"\bconst\s+ENTRIES\b[^=]*=\s*", text)
    if not entries_match:
        raise ValueError("suite_route.ts: no ENTRIES assignment found")
    block, _ = _scan_balanced(text, entries_match.end())
    entries = []
    for obj in _ts_objects(block):
        row = {field: _ts_field(obj, field) for field in _ENTRY_FIELDS}
        row["patterns"] = _ts_patterns(obj)
        entries.append(row)
    priority = None
    priority_match = re.search(r"\bconst\s+PRIORITY\b[^=]*=\s*", text)
    if priority_match:
        block, _ = _scan_balanced(text, priority_match.end())
        priority = []
        i = 0
        while i < len(block):
            if block[i] == '"':
                value, i = _scan_ts_string(block, i)
                priority.append(value)
            else:
                i += 1
    threshold = None
    threshold_match = re.search(r"\bconst\s+CONFIDENCE_THRESHOLD\s*=\s*(\d+)", text)
    if threshold_match:
        threshold = int(threshold_match.group(1))
    table = _normalize_table(entries, priority, threshold)
    # _normalize_table re-reads "patterns" from dict rows; the TS rows
    # already carry decoded pattern tuples, which it passes through.
    return table


def _short(value, limit: int = 60) -> str:
    text = repr(value)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def twin_parity_diffs(py_table: dict, ts_table: dict) -> list[str]:
    """Human-readable differences between the two router tables ([] = parity)."""
    diffs = []
    py_entries = py_table["entries"]
    ts_entries = ts_table["entries"]
    if len(py_entries) != len(ts_entries):
        diffs.append(
            f"entry count differs: suite_route.py has {len(py_entries)}, "
            f"suite_route.ts has {len(ts_entries)}"
        )
    for index, (py_row, ts_row) in enumerate(zip(py_entries, ts_entries)):
        label = py_row.get("entry") or f"index {index}"
        if py_row.get("entry") != ts_row.get("entry"):
            diffs.append(
                f"entry at index {index} differs: "
                f"py={_short(py_row.get('entry'))} ts={_short(ts_row.get('entry'))}"
            )
            continue
        for field in ("shape", "workbook", "done_check"):
            if py_row.get(field) != ts_row.get(field):
                diffs.append(
                    f"entry {label!r} field {field!r} differs: "
                    f"py={_short(py_row.get(field))} ts={_short(ts_row.get(field))}"
                )
        py_patterns = py_row["patterns"]
        ts_patterns = ts_row["patterns"]
        if py_patterns != ts_patterns:
            if len(py_patterns) != len(ts_patterns):
                diffs.append(
                    f"entry {label!r} pattern count differs: "
                    f"py={len(py_patterns)} ts={len(ts_patterns)}"
                )
            for p_index, (py_pat, ts_pat) in enumerate(
                zip(py_patterns, ts_patterns)
            ):
                if py_pat != ts_pat:
                    diffs.append(
                        f"entry {label!r} pattern {p_index} differs: "
                        f"py={_short(py_pat)} ts={_short(ts_pat)}"
                    )
                    break
    if py_table["priority"] != ts_table["priority"]:
        py_priority = py_table["priority"] or []
        ts_priority = ts_table["priority"] or []
        diffs.append(
            f"PRIORITY differs: py has {len(py_priority)} names, "
            f"ts has {len(ts_priority)}"
        )
        for index, (py_name, ts_name) in enumerate(zip(py_priority, ts_priority)):
            if py_name != ts_name:
                diffs.append(
                    f"PRIORITY at index {index} differs: "
                    f"py={_short(py_name)} ts={_short(ts_name)}"
                )
                break
    if py_table["threshold"] != ts_table["threshold"]:
        diffs.append(
            f"CONFIDENCE_THRESHOLD differs: "
            f"py={py_table['threshold']} ts={ts_table['threshold']}"
        )
    return diffs


def lint_repo(root: Path) -> tuple[int, str]:
    paths = {
        "catalog": root / CATALOG_REL,
        "SKILL.md": root / SKILL_REL,
        "suite_route.py": root / ROUTE_REL,
        "suite_route.ts": root / ROUTE_TS_REL,
    }
    missing = [p for p in paths.values() if not p.is_file()]
    if missing:
        return 2, "\n".join(f"MISSING: {p}" for p in missing)
    route_text = paths["suite_route.py"].read_text(encoding="utf-8")
    sources = {
        "catalog": parse_catalog(paths["catalog"].read_text(encoding="utf-8")),
        "SKILL.md": parse_skill(paths["SKILL.md"].read_text(encoding="utf-8")),
        "suite_route.py": parse_route(route_text),
    }
    catalog = sources["catalog"]
    skill = sources["SKILL.md"]
    route = sources["suite_route.py"]
    if catalog != skill or skill != route:
        union = set.union(*sources.values())
        shared = set.intersection(*sources.values())
        drift = sorted(union - shared)
        lines = [
            "DRIFT: entry sets differ",
            "symmetric difference (entries in some but not all sources): "
            + ", ".join(drift),
        ]
        for label in ("catalog", "SKILL.md", "suite_route.py"):
            present = sorted(set(drift).intersection(sources[label]))
            absent = sorted(set(drift) - sources[label])
            lines.append(f"{label}: present={present} missing={absent}")
        return 1, "\n".join(lines)
    joined = ", ".join(sorted(catalog))
    ok_line = f"OK: trio in sync ({len(catalog)} entries): {joined}"
    try:
        py_table = parse_route_table_py(route_text)
    except (SyntaxError, ValueError) as exc:
        return 1, f"TWIN PARSE ERROR: suite_route.py table unreadable: {exc}"
    try:
        ts_table = parse_route_table_ts(
            paths["suite_route.ts"].read_text(encoding="utf-8")
        )
    except ValueError as exc:
        return 1, f"TWIN PARSE ERROR: suite_route.ts table unreadable: {exc}"
    diffs = twin_parity_diffs(py_table, ts_table)
    if diffs:
        lines = ["TWIN DRIFT: suite_route.ts out of parity with suite_route.py"]
        lines += [f"  {diff}" for diff in diffs]
        return 1, "\n".join(lines)
    return 0, (
        ok_line
        + f"\nOK: TS twin in parity ({len(py_table['entries'])} entries, "
        "full table incl. lifecycle/fallback)"
    )


def write_trio(
    root: Path,
    extra: bool = False,
    omit_skill: bool = False,
    omit_ts: bool = False,
) -> None:
    (root / "omp-plugin/docs").mkdir(parents=True, exist_ok=True)
    (root / "omp-plugin/skills/gsd-poteto").mkdir(parents=True, exist_ok=True)
    (root / "omp-plugin/scripts").mkdir(parents=True, exist_ok=True)
    catalog_lines = [
        "# Command suite (Omp)",
        "",
        "## alpha-entry",
        "",
        "Alpha body.",
        "",
        "## beta-entry",
        "",
        "Beta body.",
        "",
        "## Root lifecycle mapping",
        "",
        "## ralph-exec hardening",
        "",
        "## Core tools",
        "",
    ]
    if extra:
        catalog_lines += ["## extra-entry", "", "Extra body.", ""]
    (root / CATALOG_REL).write_text("\n".join(catalog_lines), encoding="utf-8")
    if not omit_skill:
        skill_lines = [
            "### Suite selection (agent-autonomous)",
            "",
            "| Task shape | Suite entry |",
            "|---|---|",
            "| Alpha shape | alpha-entry |",
            "| Beta shape | beta-entry |",
            "| Lifecycle op | lifecycle (gsd-progress) |",
            "| Anything else | Fall back to workbook selection above |",
            "",
        ]
        (root / SKILL_REL).write_text("\n".join(skill_lines), encoding="utf-8")
    route_lines = [
        "_ENTRIES = [",
        "    {",
        '        "entry": "alpha-entry",',
        '        "shape": "Alpha shape",',
        '        "workbook": "command-suite.md#alpha-entry (alpha playbook)",',
        '        "done_check": "alpha done when checked",',
        '        "patterns": [',
        '            (r"alpha shape", 4),',
        '            (r"\\balpha\\b", 2),',
        "        ],",
        "    },",
        "    {",
        '        "entry": "beta-entry",',
        '        "shape": "Beta shape",',
        '        "workbook": "command-suite.md#beta-entry (beta playbook)",',
        '        "done_check": "beta done when checked",',
        '        "patterns": [',
        '            (r"beta shape", 4),',
        "        ],",
        "    },",
        "    {",
        '        "entry": "lifecycle",',
        '        "shape": "Lifecycle op",',
        '        "workbook": "command-suite.md#lifecycle",',
        '        "done_check": "lifecycle done when checked",',
        '        "patterns": [],',
        "    },",
        "    {",
        '        "entry": "fallback",',
        '        "shape": "Anything else",',
        '        "workbook": "workbook-routing.md",',
        '        "done_check": "fallback done when checked",',
        '        "patterns": [],',
        "    },",
        "]",
        "",
        'PRIORITY = ["alpha-entry", "beta-entry", "lifecycle", "fallback"]',
        "",
        "CONFIDENCE_THRESHOLD = 2",
        "",
    ]
    (root / ROUTE_REL).write_text("\n".join(route_lines), encoding="utf-8")
    if not omit_ts:
        ts_lines = [
            "const CONFIDENCE_THRESHOLD = 2;",
            "",
            "const ENTRIES: SuiteEntry[] = [",
            "  {",
            '    entry: "alpha-entry",',
            '    shape: "Alpha shape",',
            '    workbook: "command-suite.md#alpha-entry (alpha playbook)",',
            '    done_check: "alpha done when checked",',
            "    patterns: [",
            '      ["alpha shape", 4],',
            '      ["\\\\balpha\\\\b", 2],',
            "    ],",
            "  },",
            "  {",
            '    entry: "beta-entry",',
            '    shape: "Beta shape",',
            '    workbook: "command-suite.md#beta-entry (beta playbook)",',
            '    done_check: "beta done when checked",',
            "    patterns: [",
            '      ["beta shape", 4],',
            "    ],",
            "  },",
            "  {",
            '    entry: "lifecycle",',
            '    shape: "Lifecycle op",',
            '    workbook: "command-suite.md#lifecycle",',
            '    done_check: "lifecycle done when checked",',
            "    patterns: [],",
            "  },",
            "  {",
            '    entry: "fallback",',
            '    shape: "Anything else",',
            '    workbook: "workbook-routing.md",',
            '    done_check: "fallback done when checked",',
            "    patterns: [],",
            "  },",
            "];",
            "",
            "const PRIORITY: string[] = [",
            '  "alpha-entry",',
            '  "beta-entry",',
            '  "lifecycle",',
            '  "fallback",',
            "];",
            "",
        ]
        (root / ROUTE_TS_REL).write_text("\n".join(ts_lines), encoding="utf-8")


def run_main(root: Path) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = main(["--repo", str(root)])
    return code, buf.getvalue()


def self_test() -> int:
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        ok_root = base / "ok"
        write_trio(ok_root)
        code, out = run_main(ok_root)
        ok = code == 0
        print(f"{'PASS' if ok else 'FAIL'}: consistent mini quartet passes (exit {code})")
        if not ok:
            print(out)
            failures += 1
        drift_root = base / "drift"
        write_trio(drift_root, extra=True)
        code, out = run_main(drift_root)
        ok = code == 1 and "extra-entry" in out
        print(f"{'PASS' if ok else 'FAIL'}: extra catalog heading drifts (exit {code})")
        if not ok:
            print(out)
            failures += 1
        missing_root = base / "missing"
        write_trio(missing_root, omit_skill=True)
        code, out = run_main(missing_root)
        ok = code == 2
        print(f"{'PASS' if ok else 'FAIL'}: missing SKILL.md exits 2 (exit {code})")
        if not ok:
            print(out)
            failures += 1
        twin_drift_root = base / "twin-drift"
        write_trio(twin_drift_root)
        ts_path = twin_drift_root / ROUTE_TS_REL
        ts_text = ts_path.read_text(encoding="utf-8")
        ts_path.write_text(
            ts_text.replace("alpha done when checked", "alpha done when unchecked"),
            encoding="utf-8",
        )
        code, out = run_main(twin_drift_root)
        ok = code == 1 and "TWIN DRIFT" in out and "alpha-entry" in out
        print(f"{'PASS' if ok else 'FAIL'}: TS twin done_check drift exits 1 (exit {code})")
        if not ok:
            print(out)
            failures += 1
        twin_missing_root = base / "twin-missing"
        write_trio(twin_missing_root, omit_ts=True)
        code, out = run_main(twin_missing_root)
        ok = code == 2 and "suite_route.ts" in out
        print(f"{'PASS' if ok else 'FAIL'}: missing suite_route.ts exits 2 (exit {code})")
        if not ok:
            print(out)
            failures += 1
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Drift guard keeping command-suite.md, SKILL.md, and suite_route.py entry sets equal, and suite_route.ts in full-table parity with suite_route.py.",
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
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    code, output = lint_repo(Path(args.repo))
    print(output)
    return code


if __name__ == "__main__":
    sys.exit(main())
