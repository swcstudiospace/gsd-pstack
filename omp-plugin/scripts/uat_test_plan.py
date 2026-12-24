#!/usr/bin/env python3
"""Emit a test plan from a phase VERIFICATION/UAT markdown file.

Read-only: the script parses one markdown document and prints a JSON
plan on stdout; the worker writes the actual tests from that plan.  It
never executes tests, generates code, or touches the network.

Input and output
----------------
Input is a phase's ``VERIFICATION.md`` / UAT markdown.  Output JSON is
``{"phase": ..., "cases": [...]}`` where each case is
``{"id", "criterion", "source_line", "kind", "evidence_path"}`` and
gap entries additionally carry ``"detail"``.  ``source_line`` is the
1-based line number of the criterion line in the input file.  Kinds
reuse the ``eval-audit`` vocabulary from ``suite_route.py``:
``implemented-and-evidenced`` / ``implemented-unproven`` / ``missing``,
plus ``gap`` for criteria that cannot be mapped to a case.  A gap is
emitted, never dropped: every criterion line in the input lands in
exactly one case-or-gap entry, in document order, with sequential ids
``TC-001``, ``TC-002``, ... (gaps consume an id too, so ids stay
unique and stable for a given input).

Criterion lines (the whole parser, deliberately simple)
-------------------------------------------------------
A line is a criterion line when it matches one of these, checked in
this order so each line starts at most one criterion:

1. Checklist item: ``- [x] text``, ``- [ ] text`` (also ``*`` bullets).
   Indented continuation lines directly below are folded into the
   criterion text and searched for evidence.
2. Criterion heading: an ATX heading (level 2-4) whose text starts
   with ``Criterion``, ``Test case`` or ``Case``, or is an
   id such as ``TC-1`` / ``C-1`` / ``UAT-1``.  Its section body (until
   the next heading) is searched for status words and evidence.
3. UAT table row: a ``|``-row whose first cell is an id such as
   ``TC-9``; the second cell is the criterion text and the whole row
   is searched for status words and evidence.
4. Numbered item (``1. text``) only inside a criteria section: a
   heading whose text contains ``criterion``/``criteria``, ``uat``,
   ``checklist``, ``acceptance`` or ``test`` (case-insensitive).
   Numbered items elsewhere (and all other prose) are not criteria.

Classification (deterministic, first match wins)
------------------------------------------------
* Empty criterion text -> ``gap`` ("empty criterion line").
* Checklist: unchecked -> ``missing``; checked with an evidence path
  -> ``implemented-and-evidenced``; checked without one ->
  ``implemented-unproven``.
* Table row / heading / numbered: a missing status word
  (``missing``, ``not implemented``, ``unimplemented``, ``todo``,
  ``pending``) -> ``missing``; an implemented status word
  (``implemented``, ``pass``/``passed``, ``done``, ``verified``) with
  an evidence path -> ``implemented-and-evidenced``, without one ->
  ``implemented-unproven``; anything else -> ``gap`` ("unmapped
  criterion: no status or evidence found").  For headings the status
  search covers the section body, not the heading text itself.
* Evidence path: the first backtick span in the criterion block that
  looks like a path (contains ``/`` or a ``.``), else the first bare
  ``path`` token ending in a known source/doc suffix, else ``null``.

Phase derivation: ``phase:`` in YAML frontmatter, else the first
``Phase <token>`` in an H1, else a leading numeric token of the file
name (``01-VERIFICATION.md`` -> ``"01"``), else ``"unknown"``; the
``--phase`` flag overrides all of these.

Emitting a plan is not a gate: exit code 0 means a plan was emitted
(gaps and missing kinds included); exit 1 means the input could not
be read.  Output has no timestamps and is byte-for-byte deterministic
for a given input.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CHECKLIST_RE = re.compile(r"^(\s*)[-*]\s+\[([ xX])\](?:\s+(.*\S))?\s*$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
CRITERION_HEADING_RE = re.compile(
    r"^(?:criterion|test\s+case|case)\b|^TC-\d+\b|^C-\d+\b|^UAT-\d+\b",
    re.IGNORECASE,
)
TABLE_ROW_RE = re.compile(r"^\s*\|(.*)\|\s*$")
TABLE_ID_RE = re.compile(r"^(?:TC|C|UAT)[-\s]?\d+$", re.IGNORECASE)
NUMBERED_RE = re.compile(r"^(\s*)\d+[.)]\s+(.*\S)\s*$")
CRITERIA_SECTION_WORDS = ("criterion", "criteria", "uat", "checklist", "acceptance", "test")
CRITERIA_SECTION_RE = re.compile(r"\b(?:%s)\b" % "|".join(CRITERIA_SECTION_WORDS))
BACKTICK_RE = re.compile(r"`([^`]+)`")
BARE_PATH_RE = re.compile(
    r"(?<![\w./-])((?:[\w.-]+/)*[\w.-]+\.(?:md|markdown|py|ts|tsx|js|jsx|json|sh|yaml|yml|toml|txt|rs|go|java))\b"
)
MISSING_WORDS_RE = re.compile(
    r"\b(?:not\s+implemented|unimplemented|missing|todo|pending)\b", re.IGNORECASE
)
IMPLEMENTED_WORDS_RE = re.compile(
    r"\b(?:implemented|pass(?:ed|s)?|done|verified)\b", re.IGNORECASE
)
PHASE_FRONTMATTER_RE = re.compile(r'^phase:\s*["\']?([^"\s#]+)["\']?\s*$', re.MULTILINE)
PHASE_HEADING_RE = re.compile(r"^#\s+Phase\s+([0-9A-Za-z][\w.-]*)", re.MULTILINE)
FILENAME_PHASE_RE = re.compile(r"^(\d+)")


@dataclass
class Criterion:
    """One parsed criterion line and the block lines that belong to it."""

    source_line: int  # 1-based line number of the criterion line
    text: str  # criterion text (continuation lines folded in)
    source: str  # checklist | heading | table | numbered
    checked: bool | None = None  # checklist only: True for [x], False for [ ]
    block: list[str] = field(default_factory=list)  # raw lines searched for evidence/status


def find_evidence_path(block: list[str]) -> str | None:
    """Return the first path-like evidence token in the block, or None.

    Two passes: a backticked path anywhere in the block (in document
    order) beats a bare path anywhere, so a bare path mentioned on the
    criterion line cannot shadow backticked evidence that follows on a
    continuation line."""
    for line in block:
        for match in BACKTICK_RE.finditer(line):
            candidate = match.group(1).strip().strip(",;:)")
            if candidate and " " not in candidate and ("/" in candidate or "." in candidate):
                return candidate
    for line in block:
        bare = BARE_PATH_RE.search(line)
        if bare:
            return bare.group(1)
    return None


def _is_criteria_section(heading_text: str) -> bool:
    return CRITERIA_SECTION_RE.search(heading_text.lower()) is not None


def parse_criteria(text: str) -> list[Criterion]:
    """Parse criterion lines out of markdown in document order."""
    criteria: list[Criterion] = []
    lines = text.splitlines()
    in_frontmatter = bool(lines and lines[0].strip() == "---")
    criteria_section = False
    criteria_level: int | None = None
    active_heading: Criterion | None = None
    active_item: Criterion | None = None
    active_indent = 0

    for index, line in enumerate(lines):
        lineno = index + 1
        if in_frontmatter:
            if index > 0 and line.strip() == "---":
                in_frontmatter = False
            continue

        heading = HEADING_RE.match(line)
        if heading:
            active_heading = None
            active_item = None
            level = len(heading.group(1))
            heading_text = heading.group(2).strip()
            if criteria_section and criteria_level is not None and level > criteria_level:
                # Subheading inside the criteria section: keep mode
                # until a heading at the same or a shallower level
                # resets it below. A subheading that itself names a
                # criteria section re-anchors the level there (so a
                # matching H1 title does not pin the level at 1 and
                # swallow every later H2 peer heading).
                if _is_criteria_section(heading_text):
                    criteria_level = level
            else:
                criteria_section = _is_criteria_section(heading_text)
                criteria_level = level if criteria_section else None
            if 2 <= level <= 4 and CRITERION_HEADING_RE.match(heading_text):
                criterion = Criterion(
                    source_line=lineno,
                    text=heading_text.rstrip(":").strip(),
                    source="heading",
                    block=[line],
                )
                criteria.append(criterion)
                active_heading = criterion
            continue

        checklist = CHECKLIST_RE.match(line)
        if checklist:
            active_heading = None
            body = (checklist.group(3) or "").strip()
            criterion = Criterion(
                source_line=lineno,
                text=body,
                source="checklist",
                checked=checklist.group(2).lower() == "x",
                block=[line],
            )
            criteria.append(criterion)
            active_item = criterion
            active_indent = len(checklist.group(1))
            continue

        table = TABLE_ROW_RE.match(line)
        if table:
            cells = [cell.strip() for cell in table.group(1).split("|")]
            if (
                len(cells) >= 2
                and TABLE_ID_RE.match(cells[0])
                and not set(cells[0]) <= {"-", ":"}
            ):
                active_heading = None
                active_item = None
                criteria.append(
                    Criterion(
                        source_line=lineno,
                        text=cells[1],
                        source="table",
                        block=[line],
                    )
                )
                continue

        numbered = NUMBERED_RE.match(line)
        if numbered and criteria_section:
            active_heading = None
            criterion = Criterion(
                source_line=lineno,
                text=numbered.group(2).strip(),
                source="numbered",
                block=[line],
            )
            criteria.append(criterion)
            active_item = criterion
            active_indent = len(numbered.group(1))
            continue

        # Continuation / body lines.
        if active_item is not None and line.strip():
            indent = len(line) - len(line.lstrip())
            if indent > active_indent:
                active_item.block.append(line)
                folded = line.strip()
                active_item.text = f"{active_item.text} {folded}".strip()
                continue
            active_item = None
        if active_heading is not None:
            active_heading.block.append(line)

    return criteria


def classify(criterion: Criterion) -> tuple[str, str | None, str | None]:
    """Return ``(kind, evidence_path, detail)`` for one criterion."""
    evidence = find_evidence_path(criterion.block)
    if not criterion.text.strip():
        return "gap", evidence, "empty criterion line"

    if criterion.source == "checklist":
        if not criterion.checked:
            return "missing", evidence, None
        if evidence is not None:
            return "implemented-and-evidenced", evidence, None
        return "implemented-unproven", None, None

    # Headings: status words live in the section body, not the heading.
    status_text = "\n".join(criterion.block[1:]) if criterion.source == "heading" else "\n".join(criterion.block)
    if MISSING_WORDS_RE.search(status_text):
        return "missing", evidence, None
    if IMPLEMENTED_WORDS_RE.search(status_text):
        if evidence is not None:
            return "implemented-and-evidenced", evidence, None
        return "implemented-unproven", None, None
    return "gap", evidence, "unmapped criterion: no status or evidence found"


def derive_phase(text: str, filename: str) -> str:
    """Derive the phase token: frontmatter, then H1, then file name."""
    frontmatter = re.match(r"\A---\n(.*?)\n---", text, re.DOTALL)
    if frontmatter:
        match = PHASE_FRONTMATTER_RE.search(frontmatter.group(1))
        if match:
            return match.group(1)
    heading = PHASE_HEADING_RE.search(text)
    if heading:
        return heading.group(1)
    named = FILENAME_PHASE_RE.match(Path(filename).name)
    if named:
        return named.group(1)
    return "unknown"


def build_plan(text: str, filename: str, phase_override: str | None = None) -> dict[str, Any]:
    """Build the ``{phase, cases}`` plan dict for one markdown document."""
    phase = phase_override or derive_phase(text, filename)
    cases: list[dict[str, Any]] = []
    for number, criterion in enumerate(parse_criteria(text), start=1):
        kind, evidence, detail = classify(criterion)
        case: dict[str, Any] = {
            "id": f"TC-{number:03d}",
            "criterion": criterion.text,
            "source_line": criterion.source_line,
            "kind": kind,
            "evidence_path": evidence,
        }
        if detail is not None:
            case["detail"] = detail
        cases.append(case)
    return {"phase": phase, "cases": cases}


FIXTURE = """\
---
phase: "13"
status: passed
---

# Phase 13: UAT test plan — VERIFICATION

## Criteria

- [x] Login succeeds with valid credentials — evidence: `tests/test_login.py`
- [x] Session persists across reload
- [ ] Password reset email is sent
- [x]

## Test cases

### Criterion: Dashboard renders without data

Status: implemented. Evidence: `src/dashboard.ts`

### Criterion: Legacy export works

No status recorded yet.

## UAT table

| id | criterion | evidence | status |
|---|---|---|---|
| TC-9 | Chart updates on filter change | `src/chart.tsx` | passed |
| TC-10 | Offline notice shows |  | missing |

## Acceptance checklist (numbered)

1. Billing invoice downloads as PDF (implemented) — evidence: `src/billing.py`
2. Trial banner is dismissible

## Notes

1. Not a criterion: numbered prose outside a criteria section.
"""


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    lines = FIXTURE.splitlines()

    def line_of(fragment: str) -> int:
        return next(i + 1 for i, raw in enumerate(lines) if fragment in raw)

    empty_line = next(i + 1 for i, raw in enumerate(lines) if raw.strip() == "- [x]")

    expected = {
        "Login succeeds": ("implemented-and-evidenced", "tests/test_login.py"),
        "Session persists": ("implemented-unproven", None),
        "Password reset": ("missing", None),
        "Dashboard renders": ("implemented-and-evidenced", "src/dashboard.ts"),
        "Legacy export": ("gap", None),
        "Chart updates": ("implemented-and-evidenced", "src/chart.tsx"),
        "Offline notice": ("missing", None),
        "Billing invoice": ("implemented-and-evidenced", "src/billing.py"),
        "Trial banner": ("gap", None),
    }
    plan = build_plan(FIXTURE, "13-VERIFICATION.md")
    by_line = {case["source_line"]: case for case in plan["cases"]}

    expect(plan["phase"] == "13", "phase: frontmatter phase wins")
    expect(
        sorted(by_line) == sorted({line_of(fragment) for fragment in expected} | {empty_line})
        and len(by_line) == len(plan["cases"]) == 10,
        "coverage: every criterion line lands in exactly one case-or-gap",
    )
    for fragment, (kind, evidence) in expected.items():
        case = by_line.get(line_of(fragment), {})
        expect(
            case.get("kind") == kind and case.get("evidence_path") == evidence,
            f"classify: {fragment!r} -> {kind} evidence={evidence}",
        )
    empty = by_line.get(empty_line, {})
    expect(
        empty.get("kind") == "gap" and bool(empty.get("detail")),
        "gap: empty checklist line is emitted as a gap with detail",
    )
    expect(
        [case["id"] for case in plan["cases"]]
        == [f"TC-{n:03d}" for n in range(1, len(plan["cases"]) + 1)],
        "ids: sequential TC-001.. over cases and gaps",
    )
    expect(
        build_plan(FIXTURE, "13-VERIFICATION.md") == plan,
        "determinism: building twice yields the same plan",
    )

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        input_path = Path(tmp) / "13-VERIFICATION.md"
        input_path.write_text(FIXTURE, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(script), str(input_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        try:
            emitted = json.loads(proc.stdout)
        except json.JSONDecodeError:
            emitted = None
        expect(
            proc.returncode == 0 and emitted == plan,
            "cli: subprocess emits the same plan as JSON on stdout",
        )
        missing_proc = subprocess.run(
            [sys.executable, str(script), str(Path(tmp) / "nope.md")],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(missing_proc.returncode == 1, "cli: unreadable input exits 1")

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Emit a test plan from a phase VERIFICATION/UAT markdown file.",
    )
    parser.add_argument(
        "input",
        nargs="?",
        help="path to the VERIFICATION/UAT markdown file to read",
    )
    parser.add_argument(
        "--phase",
        default=None,
        help="phase token override (default: derived from the document)",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="write the JSON plan to this file instead of stdout",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if not args.input:
        parser.error("an input markdown file or --self-test is required")

    input_path = Path(args.input)
    if not input_path.is_file():
        print(json.dumps({"error": f"input not found: {args.input}"}), file=sys.stderr)
        return 1

    plan = build_plan(
        input_path.read_text(encoding="utf-8", errors="replace"),
        input_path.name,
        phase_override=args.phase,
    )
    rendered = json.dumps(plan, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        if str(out_path.parent):
            out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    sys.exit(main())
