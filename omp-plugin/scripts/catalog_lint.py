#!/usr/bin/env python3
"""Drift guard keeping the command-suite trio in sync.

The same suite-entry set is stated in three places that must agree:

* omp-plugin/docs/command-suite.md -- coupled-entry headings
* omp-plugin/skills/gsd-poteto/SKILL.md -- Suite selection table (entry column)
* omp-plugin/scripts/suite_route.py -- _ENTRIES table entry keys

Why: drift already bit twice -- entry counts stated in prose went stale
against the tables, and AUDIT pairings (audit-sweep / secure-gate style
entries) diverged between the catalog, the SKILL table, and the router.
This lint makes the three sets equal or fails, instead of relying on
readers noticing.

Exclusions (non-entries, present in only one source by design):
catalog headings Root lifecycle mapping, ralph-exec hardening,
Core tools, and Watch-vs-land precedence; the SKILL lifecycle and
fallback rows; and the route lifecycle/fallback entries.

Usage:
    catalog_lint.py [--repo ROOT]
    catalog_lint.py --self-test

Exit codes: 0 = in sync, 1 = drift, 2 = missing file(s).
"""

from __future__ import annotations

import argparse
import contextlib
import io
import re
import sys
import tempfile
from pathlib import Path

CATALOG_REL = Path("omp-plugin/docs/command-suite.md")
SKILL_REL = Path("omp-plugin/skills/gsd-poteto/SKILL.md")
ROUTE_REL = Path("omp-plugin/scripts/suite_route.py")

NON_ENTRY_HEADINGS = {
    "Root lifecycle mapping",
    "ralph-exec hardening",
    "Core tools",
    "Watch-vs-land precedence",
}
ROUTE_EXCLUDED = {"lifecycle", "fallback"}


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


def lint_repo(root: Path) -> tuple[int, str]:
    paths = {
        "catalog": root / CATALOG_REL,
        "SKILL.md": root / SKILL_REL,
        "suite_route.py": root / ROUTE_REL,
    }
    missing = [p for p in paths.values() if not p.is_file()]
    if missing:
        return 2, "\n".join(f"MISSING: {p}" for p in missing)
    sources = {
        "catalog": parse_catalog(paths["catalog"].read_text(encoding="utf-8")),
        "SKILL.md": parse_skill(paths["SKILL.md"].read_text(encoding="utf-8")),
        "suite_route.py": parse_route(paths["suite_route.py"].read_text(encoding="utf-8")),
    }
    catalog = sources["catalog"]
    skill = sources["SKILL.md"]
    route = sources["suite_route.py"]
    if catalog == skill == route:
        joined = ", ".join(sorted(catalog))
        return 0, f"OK: trio in sync ({len(catalog)} entries): {joined}"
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


def write_trio(root: Path, extra: bool = False, omit_skill: bool = False) -> None:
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
        '    {"entry": "alpha-entry"},',
        '    {"entry": "beta-entry"},',
        '    {"entry": "lifecycle"},',
        '    {"entry": "fallback"},',
        "]",
        "",
    ]
    (root / ROUTE_REL).write_text("\n".join(route_lines), encoding="utf-8")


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
        print(f"{'PASS' if ok else 'FAIL'}: consistent mini trio passes (exit {code})")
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
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Drift guard keeping command-suite.md, SKILL.md, and suite_route.py entry sets equal.",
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
