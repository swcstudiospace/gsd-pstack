#!/usr/bin/env python3
"""Read-only conflict check for an imported external plan (v6 plan-import-check).

This is the estate-code counterpart of the upstream ``gsd-import``
skill's conflict-detection leg (``gsd-core/skills/gsd-import``): an
external plan is compared against the decisions already locked in the
project *before anything is written*.  Unlike the upstream skill this
tool never imports, copies or edits anything -- it only reports.

Inputs
------
``--plan <file>``
    The external plan.  Two shapes are accepted:

    * Markdown (``.md`` or any non-JSON text): entries are headings
      and list items that carry an explicit id token near the front
      of the line (e.g. ``## DEC-1: ...``, ``- **DEC-2** -- ...``),
      plus numbered list items under a heading containing
      "decision", which receive the synthesised id ``D-<n>`` (the
      numbering used by real CONTEXT.md decision lists).
    * JSON (``.json`` suffix, or text whose first non-space character
      is ``{``/``[``): either a top-level list of entries, or an
      object holding such a list under one of ``items``, ``plan``,
      ``decisions``, ``tasks``, ``steps`` or ``entries``.  Each entry
      is an object with a string ``id`` and a string text under one
      of ``text``, ``title``, ``statement``, ``description``,
      ``decision`` or ``summary``.

``--root <repo>`` (default ``.``)
    Decision sources are read, in this order, from ``STATE.md`` and
    ``CONTEXT.md`` at the root and under ``.planning/``, then
    ``CONTEXT.md``/``STATE.md`` under each ``.planning/phases/*/``
    directory (sorted).  Decision entries are extracted with the
    same Markdown rules as a Markdown plan.  When two sources state
    the same id differently the first source in this order wins.

Conflict rule
-------------
Ids are normalised to upper case.  Statement texts are compared
after removing the id token itself, markdown emphasis/backticks,
case, whitespace runs and trailing/leading punctuation.  A plan
entry therefore conflicts when:

* its id matches a locked decision id but the normalised texts
  differ, or
* the plan repeats the id with a different text than its own first
  occurrence.

A plan entry whose id matches a decision with equal text, or whose
id matches no decision at all, is *accepted*.  A conflicting id is
never also accepted.

Output
------
Sorted deterministic JSON on stdout with exactly two keys:
``{accepted: [<id>, ...], conflicts: [{id, plan_ref, decision_ref,
detail}]}``.  ``accepted`` is sorted; ``conflicts`` is sorted by
``(id, plan_ref, decision_ref, detail)``.  ``plan_ref`` is
``<plan>:<line>`` for Markdown plans and ``<plan>:items[<i>]`` for
JSON plans; ``decision_ref`` is ``<root-relative path>:<line>`` (for
a duplicate-in-plan conflict it points at the first plan occurrence).

Exit codes
----------
0 -- no conflicts (``conflicts`` empty).
1 -- conflicts listed.
2 -- usage or malformed input: missing ``--plan``, plan file
missing/unreadable/not UTF-8, plan JSON invalid or holding no usable
entries, a Markdown plan with no id-bearing entries, ``--root``
missing/not a directory, no STATE.md/CONTEXT.md decision source
under the root, or decision sources yielding zero decision ids.
Errors are JSON on stderr.

Read-only: the script writes nothing.  ``--self-test`` builds
tempfile fixtures for the clean, conflict, JSON, malformed and
read-only cases and exits 0 iff every expectation holds (1 if any
fails).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ID_PATTERN = (
    r"[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)*[-_]\d+"
    r"|AC-[A-Z0-9]+(?:-[A-Za-z0-9]+)*"
)
ID_RE = re.compile(rf"(?<![A-Za-z0-9_-])(?:{ID_PATTERN})(?![A-Za-z0-9_-])")
_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*$")
_BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$")
_NUMBERED_RE = re.compile(r"^\s*(\d+)[.)]\s+(.*)$")
_DECISION_LINE_RE = re.compile(
    rf"(?i)\bdecision\s+((?:{ID_PATTERN}))\b\s*[:\-—]?\s*(.*)$"
)
_STRIP_CHARS = " .:;,-—–·|"
_JSON_TEXT_KEYS = ("text", "title", "statement", "description", "decision", "summary")
_JSON_LIST_KEYS = ("items", "plan", "decisions", "tasks", "steps", "entries")


def _display_text(body: str, entry_id: str) -> str:
    """Entry text with the id token and markdown emphasis removed."""
    text = re.sub(rf"(?i){re.escape(entry_id)}", " ", body)
    text = text.replace("`", " ").replace("*", " ")
    return " ".join(text.split()).strip(_STRIP_CHARS)


def _norm_text(body: str, entry_id: str) -> str:
    """Comparison form of an entry statement (see module docstring)."""
    return _display_text(body, entry_id).lower().strip(_STRIP_CHARS)


def extract_entries(text: str) -> list[dict[str, Any]]:
    """Extract id-bearing entries from Markdown text, in document order.

    Each entry is ``{id, text, line}`` with ``id`` upper-cased,
    ``text`` the display form (id token removed) and ``line`` the
    1-based source line.  Numbered items under a "decision" heading
    without an explicit id get the synthesised id ``D-<n>``.
    """
    entries: list[dict[str, Any]] = []
    in_decisions = False
    decision_level = 99
    for lineno, line in enumerate(text.splitlines(), 1):
        heading = _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            body = heading.group(2)
            if "decision" in body.lower():
                in_decisions = True
                decision_level = level
            elif level <= decision_level:
                in_decisions = False
            match = ID_RE.search(body)
            if match:
                entry_id = match.group(0).upper()
                entries.append(
                    {"id": entry_id, "text": _display_text(body, entry_id), "line": lineno}
                )
            continue
        bullet = _BULLET_RE.match(line)
        if bullet:
            body = bullet.group(1)
            match = ID_RE.search(body[:80])
            if match:
                entry_id = match.group(0).upper()
                entries.append(
                    {"id": entry_id, "text": _display_text(body, entry_id), "line": lineno}
                )
                continue
            numbered = _NUMBERED_RE.match(line)
            if numbered and in_decisions:
                entry_id = f"D-{numbered.group(1)}"
                entries.append(
                    {
                        "id": entry_id,
                        "text": _display_text(numbered.group(2), entry_id),
                        "line": lineno,
                    }
                )
            continue
        prose = _DECISION_LINE_RE.search(line)
        if prose:
            entry_id = prose.group(1).upper()
            entries.append(
                {"id": entry_id, "text": _display_text(prose.group(2), entry_id), "line": lineno}
            )
    return entries


def parse_plan_json(data: object, source: str) -> list[dict[str, Any]]:
    """Validate parsed plan JSON and return entries (refs use items[<i>]).

    Raises ``ValueError`` on every malformed shape.
    """
    items: object = data
    if isinstance(data, dict):
        items = None
        for key in _JSON_LIST_KEYS:
            if isinstance(data.get(key), list):
                items = data[key]
                break
        if items is None:
            raise ValueError(
                f"{source}: plan JSON object must hold a list under one of "
                f"{', '.join(_JSON_LIST_KEYS)}"
            )
    if not isinstance(items, list):
        raise ValueError(f"{source}: plan JSON must be a list of entries or an object holding one")
    if not items:
        raise ValueError(f"{source}: plan JSON has no entries")
    entries: list[dict[str, Any]] = []
    for index, item in enumerate(items):
        where = f"{source}:items[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{where}: plan entry must be an object with id and text")
        raw_id = item.get("id")
        if not isinstance(raw_id, str) or not raw_id.strip():
            raise ValueError(f"{where}: plan entry missing non-empty string id")
        entry_text = None
        for key in _JSON_TEXT_KEYS:
            if isinstance(item.get(key), str) and item[key].strip():
                entry_text = item[key]
                break
        if entry_text is None:
            raise ValueError(
                f"{where}: plan entry missing text (one of {', '.join(_JSON_TEXT_KEYS)})"
            )
        entry_id = raw_id.strip().upper()
        entries.append(
            {"id": entry_id, "text": _display_text(entry_text, entry_id), "line": index}
        )
    return entries


def load_plan(plan_path: Path) -> list[dict[str, Any]]:
    """Load and validate a plan file; entries gain a ``ref`` field.

    Raises ``OSError`` (unreadable), ``UnicodeDecodeError`` or
    ``ValueError`` (malformed) -- the caller maps all to exit 2.
    """
    raw = plan_path.read_bytes()
    text = raw.decode("utf-8")
    source = plan_path.as_posix()
    stripped = text.strip()
    if plan_path.suffix.lower() == ".json" or stripped[:1] in "[{":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{source}: malformed JSON plan: {exc}") from exc
        entries = parse_plan_json(data, source)
        for entry in entries:
            entry["ref"] = f"{source}:items[{entry['line']}]"
        return entries
    entries = extract_entries(text)
    if not entries:
        raise ValueError(
            f"{source}: no plan entries found (headings/list items carrying an id)"
        )
    for entry in entries:
        entry["ref"] = f"{source}:{entry['line']}"
    return entries


def _decision_sources(root: Path) -> list[Path]:
    """STATE.md/CONTEXT.md decision sources under ``root``, in win order."""
    candidates = [
        root / "STATE.md",
        root / "CONTEXT.md",
        root / ".planning" / "STATE.md",
        root / ".planning" / "CONTEXT.md",
    ]
    phases = root / ".planning" / "phases"
    if phases.is_dir():
        candidates += sorted(phases.glob("*/CONTEXT.md"))
        candidates += sorted(phases.glob("*/STATE.md"))
    sources: list[Path] = []
    seen: set[Path] = set()
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            resolved = candidate.resolve()
        except (OSError, RuntimeError):
            resolved = candidate
        if resolved in seen:
            continue
        seen.add(resolved)
        sources.append(candidate)
    return sources


def load_decisions(root: Path) -> dict[str, dict[str, Any]]:
    """Load locked decisions keyed by id; first source in order wins.

    Raises ``ValueError`` when no decision source exists under the
    root or the sources yield zero decision ids.
    """
    sources = _decision_sources(root)
    if not sources:
        raise ValueError(
            f"no STATE.md/CONTEXT.md decision source found under root '{root.as_posix()}'"
        )
    decisions: dict[str, dict[str, Any]] = {}
    for source in sources:
        text = source.read_text(encoding="utf-8")
        try:
            rel = source.relative_to(root).as_posix()
        except ValueError:
            rel = source.as_posix()
        for entry in extract_entries(text):
            if entry["id"] in decisions:
                continue
            decisions[entry["id"]] = {
                "text": entry["text"],
                "norm": _norm_text(entry["text"], entry["id"]),
                "ref": f"{rel}:{entry['line']}",
            }
    if not decisions:
        raise ValueError(
            f"decision sources under root '{root.as_posix()}' yield no decision ids"
        )
    return decisions


def check_plan(plan_entries: list[dict[str, Any]], decisions: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Compare plan entries against locked decisions (see module docstring)."""
    conflicts: list[dict[str, Any]] = []
    accepted: set[str] = set()
    seen: dict[str, tuple[str, str]] = {}
    for entry in plan_entries:
        entry_id = entry["id"]
        norm = _norm_text(entry["text"], entry_id)
        first = seen.get(entry_id)
        if first is not None and first[0] != norm:
            conflicts.append(
                {
                    "id": entry_id,
                    "plan_ref": entry["ref"],
                    "decision_ref": first[1],
                    "detail": (
                        f"duplicate plan entry {entry_id} with differing text "
                        f"(first occurrence at {first[1]})"
                    ),
                }
            )
            accepted.discard(entry_id)
            continue
        if first is None:
            seen[entry_id] = (norm, entry["ref"])
        decision = decisions.get(entry_id)
        if decision is not None and decision["norm"] != norm:
            conflicts.append(
                {
                    "id": entry_id,
                    "plan_ref": entry["ref"],
                    "decision_ref": decision["ref"],
                    "detail": (
                        f"plan entry {entry_id} differs from locked decision: "
                        f"plan={entry['text']!r} decision={decision['text']!r}"
                    ),
                }
            )
            accepted.discard(entry_id)
        elif first is None or entry_id not in {c["id"] for c in conflicts}:
            accepted.add(entry_id)
    conflicts.sort(key=lambda c: (c["id"], c["plan_ref"], c["decision_ref"], c["detail"]))
    conflicted = {c["id"] for c in conflicts}
    return {
        "accepted": sorted(accepted - conflicted),
        "conflicts": conflicts,
    }


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _snapshot(root: Path) -> dict[str, str]:
    import hashlib

    snap: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            snap[path.relative_to(root).as_posix()] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    return snap


_CLEAN_CONTEXT = (
    "# Context\n\n## Locked decisions\n\n"
    "- DEC-1: Use SQLite for local state.\n"
    "- DEC-2: Scripts are stdlib-only.\n"
)
_CLEAN_STATE = "# State\n\n## Decisions\n\n1. Cache expires after one day.\n"
_CLEAN_PLAN = (
    "# Import plan\n\n"
    "- DEC-1: Use SQLite for local state\n"
    "- NEW-1: Add an export command\n"
    "- D-1: Cache expires after one day\n"
)


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()

    def cli(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(script), *args],
            capture_output=True, text=True, check=False,
        )

    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)
        repo = tmp / "repo"
        _write(repo, ".planning/CONTEXT.md", _CLEAN_CONTEXT)
        _write(repo, ".planning/STATE.md", _CLEAN_STATE)
        clean_plan = _write(tmp, "clean-plan.md", _CLEAN_PLAN)

        decisions = load_decisions(repo)
        expect(
            sorted(decisions) == ["D-1", "DEC-1", "DEC-2"],
            "decisions: ids extracted incl. synthesised D-1",
        )

        before = _snapshot(tmp)
        proc = cli("--plan", str(clean_plan), "--root", str(repo))
        payload = json.loads(proc.stdout) if proc.stdout else {}
        expect(proc.returncode == 0, "clean-md: exits 0")
        expect(
            payload.get("conflicts") == []
            and payload.get("accepted") == ["D-1", "DEC-1", "NEW-1"],
            "clean-md: conforming entries accepted",
        )
        expect(_snapshot(tmp) == before, "clean-md: read-only (tree unchanged)")

        again = cli("--plan", str(clean_plan), "--root", str(repo))
        expect(again.stdout == proc.stdout, "clean-md: deterministic on re-run")

        conflict_plan = _write(
            tmp, "conflict-plan.md",
            "# Import plan\n\n- DEC-1: Use Postgres for local state\n",
        )
        proc = cli("--plan", str(conflict_plan), "--root", str(repo))
        payload = json.loads(proc.stdout) if proc.stdout else {}
        entry = (payload.get("conflicts") or [{}])[0]
        expect(proc.returncode == 1, "conflict-md: exits 1")
        expect(
            entry.get("id") == "DEC-1"
            and entry.get("plan_ref", "").endswith("conflict-plan.md:3")
            and entry.get("decision_ref") == ".planning/CONTEXT.md:5"
            and "DEC-1" in entry.get("detail", ""),
            "conflict-md: conflict names id, plan_ref, decision_ref, detail",
        )
        expect(payload.get("accepted") == [], "conflict-md: conflicted id not accepted")

        json_plan = _write(
            tmp, "plan.json",
            json.dumps({"items": [
                {"id": "DEC-2", "text": "Scripts are stdlib-only"},
                {"id": "NEW-9", "title": "Ship it"},
            ]}),
        )
        proc = cli("--plan", str(json_plan), "--root", str(repo))
        payload = json.loads(proc.stdout) if proc.stdout else {}
        expect(
            proc.returncode == 0
            and payload.get("accepted") == ["DEC-2", "NEW-9"],
            "clean-json: exits 0 with accepted ids",
        )

        bad_json = _write(tmp, "bad.json", "{not json")
        expect(
            cli("--plan", str(bad_json), "--root", str(repo)).returncode == 2,
            "malformed-json: exits 2",
        )
        no_ids = _write(tmp, "no-ids.md", "# Plan\n\nJust prose, no ids here.\n")
        expect(
            cli("--plan", str(no_ids), "--root", str(repo)).returncode == 2,
            "malformed-md-no-ids: exits 2",
        )
        expect(cli().returncode == 2, "usage-no-plan: exits 2")
        expect(
            cli("--plan", str(clean_plan), "--root", str(tmp / "absent")).returncode == 2,
            "usage-missing-root: exits 2",
        )
        empty_repo = tmp / "empty-repo"
        empty_repo.mkdir()
        expect(
            cli("--plan", str(clean_plan), "--root", str(empty_repo)).returncode == 2,
            "usage-no-decision-source: exits 2",
        )

        dup_plan = _write(
            tmp, "dup-plan.md",
            "# Plan\n\n- NEW-1: First wording\n- NEW-1: Second wording\n",
        )
        proc = cli("--plan", str(dup_plan), "--root", str(repo))
        expect(proc.returncode == 1, "duplicate-id: exits 1")

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only conflict check of an external plan against "
        "locked STATE.md/CONTEXT.md decisions; prints JSON "
        "{accepted, conflicts} to stdout. Writes nothing.",
        epilog="Exit codes: 0 = no conflicts, 1 = conflicts listed, "
        "2 = usage error or malformed plan/root. "
        "--self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument(
        "--plan", default=None,
        help="external plan file (.md headings/ids or JSON entries)",
    )
    parser.add_argument(
        "--root", default=".",
        help="repo root holding STATE.md/CONTEXT.md decisions (default: cwd)",
    )
    parser.add_argument(
        "--self-test", action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if not args.plan:
        parser.error("--plan is required")
    plan_path = Path(args.plan)
    root = Path(args.root)
    try:
        if not plan_path.is_file():
            raise ValueError(f"plan file '{plan_path.as_posix()}' does not exist or is not a file")
        if not root.is_dir():
            raise ValueError(f"root '{root.as_posix()}' does not exist or is not a directory")
        plan_entries = load_plan(plan_path)
        decisions = load_decisions(root)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    result = check_plan(plan_entries, decisions)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["conflicts"] else 0


if __name__ == "__main__":
    sys.exit(main())
