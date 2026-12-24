#!/usr/bin/env python3
"""Plan AGENTS.md edits from learning rows (E-P8 continual-learning bridge).

The continual-learning plugin keeps ``AGENTS.md`` current from mined
learnings, but the parent skill is orchestration-only: a subagent proposes
the updates and the orchestrator applies them.  This script is the
deterministic diff leg of that flow.  It reads learning rows (the E-P5
``learnings: [{fact, source_ref}]`` shape emitted by ``memory_bridge.py
--capsule``) plus the current ``agents_md_text``, and emits a reviewable
patch plan as JSON::

    {proposed_edits: [{anchor_line, new_text, source_ref}],
     skipped: [{fact, reason}],
     counts: {total, proposed, skipped, duplicate, unsourced,
              anchor_missing, empty}}

No edit is ever applied by this script and no file is written; applying
``proposed_edits`` (replace the ``anchor_line`` line with ``new_text``) is
the caller's job.  ``apply_proposed_edits`` below is the reference
in-memory applier the self-test and tests use to prove idempotency.

Rules, checked per row in input order (fail-closed, first match wins):

1. ``empty`` -- the fact is blank after stripping.
2. ``unsourced`` -- ``source_ref`` is missing, null, or blank.  An
   unsourced fact is never proposed, even if it is also a duplicate.
3. ``duplicate`` -- the fact already appears in ``agents_md_text``, or an
   earlier row in the same batch already proposed it.
4. ``anchor-missing`` -- no usable anchor line exists.  A row may carry an
   explicit ``anchor`` line; if that exact line is absent from the text the
   row is skipped rather than appended blindly.  Without an explicit
   anchor, the last non-empty line of the text anchors the edit; a text
   with no non-empty line has no anchor.

Otherwise the row becomes one proposed edit anchored on an existing line:
``new_text`` is ``anchor_line`` followed by ``- {fact}`` on the next line.
Because the proposed text embeds the fact verbatim, applying the plan and
re-running proposes zero edits for the same rows (idempotent).

Input (file via ``--input`` or stdin when omitted / ``-``) is a JSON
object ``{agents_md_text, learning_rows: [{fact, source_ref, anchor?}]}``.
``--agents-md PATH`` overrides ``agents_md_text`` with a file's content.
Malformed input exits 2 with the reason on stderr; a well-formed plan
exits 0 even when rows are skipped -- skips are the expected fail-closed
outcome, not an error.

Run ``--self-test`` for the built-in tempfile-free fixture check.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

REASON_EMPTY = "empty"
REASON_UNSOURCED = "unsourced"
REASON_DUPLICATE = "duplicate"
REASON_ANCHOR_MISSING = "anchor-missing"


def _default_anchor(lines: list[str]) -> str | None:
    """Return the last non-empty line, or None when the text has none."""
    for line in reversed(lines):
        if line.strip():
            return line
    return None


def plan_edits(agents_md_text: str, learning_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Build the patch plan for ``learning_rows`` against the text.

    Rows are processed in input order; ``proposed_edits`` and ``skipped``
    preserve that order.  Each row must be an object with a string ``fact``
    and an optional string ``source_ref`` / ``anchor`` (``source_ref`` may
    be null); anything else raises ``ValueError``.
    """
    lines = agents_md_text.split("\n")
    proposed: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    counts = {
        "total": 0,
        "proposed": 0,
        "skipped": 0,
        "duplicate": 0,
        "unsourced": 0,
        "anchor_missing": 0,
        "empty": 0,
    }
    proposed_facts: set[str] = set()

    def skip(fact: str, reason: str) -> None:
        skipped.append({"fact": fact, "reason": reason})
        counts["skipped"] += 1
        if reason == REASON_DUPLICATE:
            counts["duplicate"] += 1
        elif reason == REASON_UNSOURCED:
            counts["unsourced"] += 1
        elif reason == REASON_ANCHOR_MISSING:
            counts["anchor_missing"] += 1
        elif reason == REASON_EMPTY:
            counts["empty"] += 1

    for index, row in enumerate(learning_rows):
        counts["total"] += 1
        if not isinstance(row, dict):
            raise ValueError(f"learning_rows[{index}] is not an object")
        fact_raw = row.get("fact")
        if not isinstance(fact_raw, str):
            raise ValueError(f"learning_rows[{index}].fact is not a string")
        fact = fact_raw.strip()
        source_ref = row.get("source_ref")
        if source_ref is not None and not isinstance(source_ref, str):
            raise ValueError(
                f"learning_rows[{index}].source_ref is not a string"
            )
        anchor = row.get("anchor")
        if anchor is not None and not isinstance(anchor, str):
            raise ValueError(f"learning_rows[{index}].anchor is not a string")

        if not fact:
            skip(fact, REASON_EMPTY)
            continue
        if source_ref is None or not source_ref.strip():
            skip(fact, REASON_UNSOURCED)
            continue
        if fact in agents_md_text or fact in proposed_facts:
            skip(fact, REASON_DUPLICATE)
            continue

        anchor_line = anchor if anchor else _default_anchor(lines)
        if anchor_line is None or anchor_line not in lines:
            skip(fact, REASON_ANCHOR_MISSING)
            continue

        proposed.append(
            {
                "anchor_line": anchor_line,
                "new_text": f"{anchor_line}\n- {fact}",
                "source_ref": source_ref.strip(),
            }
        )
        proposed_facts.add(fact)
        counts["proposed"] += 1

    return {"proposed_edits": proposed, "skipped": skipped, "counts": counts}


def apply_proposed_edits(agents_md_text: str, proposed_edits: list[dict[str, Any]]) -> str:
    """Apply a plan in memory: replace each anchor line with its new_text.

    The first line equal to ``anchor_line`` is replaced.  Raises
    ``ValueError`` if an anchor line is absent.  Splitting and re-joining
    on ``"\\n"`` preserves the original trailing-newline shape exactly.
    """
    segments = agents_md_text.split("\n")
    for edit in proposed_edits:
        anchor_line = edit["anchor_line"]
        try:
            position = segments.index(anchor_line)
        except ValueError:
            raise ValueError(f"anchor line not found: {anchor_line!r}") from None
        segments[position : position + 1] = edit["new_text"].split("\n")
    return "\n".join(segments)


def _parse_input(raw: str) -> dict[str, Any]:
    """Parse the JSON input object, raising ValueError on bad shapes."""
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON input: {exc}") from None
    if not isinstance(payload, dict):
        raise ValueError("input must be a JSON object")
    rows = payload.get("learning_rows")
    if not isinstance(rows, list):
        raise ValueError("input.learning_rows must be a list")
    text = payload.get("agents_md_text")
    if text is not None and not isinstance(text, str):
        raise ValueError("input.agents_md_text must be a string")
    return payload


def run_plan(agents_md_text: str, learning_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate row shapes via plan_edits and return the plan payload."""
    return plan_edits(agents_md_text, learning_rows)


SELF_TEST_AGENTS_MD = "# AGENTS\n\n- Runs tests with `make test`.\n- Deploys on Fridays.\n"
SELF_TEST_ROWS = [
    {"fact": "Caches embeddings locally.", "source_ref": "notes/cache.md"},
    {"fact": "Deploys on Fridays.", "source_ref": "notes/deploy.md"},
    {"fact": "Uses Bun for the gateway.", "source_ref": ""},
    {"fact": "Anchored nowhere.", "source_ref": "notes/x.md", "anchor": "- Missing."},
]


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    plan = plan_edits(SELF_TEST_AGENTS_MD, SELF_TEST_ROWS)
    expect(len(plan["proposed_edits"]) == 1, "fixture: exactly one proposed edit")
    expect(
        plan["proposed_edits"][0]["anchor_line"] == "- Deploys on Fridays."
        and plan["proposed_edits"][0]["source_ref"] == "notes/cache.md"
        and "- Caches embeddings locally." in plan["proposed_edits"][0]["new_text"],
        "fixture: edit anchored on existing last line with fact verbatim",
    )
    reasons = [entry["reason"] for entry in plan["skipped"]]
    expect(
        reasons == ["duplicate", "unsourced", "anchor-missing"],
        "fixture: duplicate, unsourced, anchor-missing skips in order",
    )
    counts = plan["counts"]
    expect(
        counts["total"] == 4
        and counts["proposed"] == 1
        and counts["skipped"] == 3
        and counts["duplicate"] == 1
        and counts["unsourced"] == 1
        and counts["anchor_missing"] == 1,
        "fixture: counts agree with the plan",
    )

    applied = apply_proposed_edits(SELF_TEST_AGENTS_MD, plan["proposed_edits"])
    rerun = plan_edits(applied, SELF_TEST_ROWS)
    expect(rerun["proposed_edits"] == [], "idempotent: re-run proposes zero edits")

    import subprocess
    from pathlib import Path

    script = Path(__file__).resolve()
    proc = subprocess.run(
        [sys.executable, str(script)],
        input=json.dumps(
            {"agents_md_text": SELF_TEST_AGENTS_MD, "learning_rows": SELF_TEST_ROWS}
        ),
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        cli_plan = json.loads(proc.stdout)
    except json.JSONDecodeError:
        cli_plan = {}
    expect(
        proc.returncode == 0 and cli_plan == plan,
        "cli: stdin JSON yields the same plan, exit 0",
    )

    bad = subprocess.run(
        [sys.executable, str(script)],
        input="{not json",
        capture_output=True,
        text=True,
        check=False,
    )
    expect(bad.returncode == 2, "cli: malformed JSON exits 2")

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Plan AGENTS.md edits from learning rows (no edit applied).",
    )
    parser.add_argument(
        "--input",
        default="-",
        help="JSON input file path, or - for stdin (default: stdin)",
    )
    parser.add_argument(
        "--agents-md",
        default=None,
        help="read agents_md_text from this file instead of the JSON input",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the built-in fixture self-test",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    try:
        if args.input == "-":
            raw = sys.stdin.read()
        else:
            with open(args.input, encoding="utf-8") as handle:
                raw = handle.read()
        payload = _parse_input(raw)
        agents_md_text: str | None
        if args.agents_md is not None:
            with open(args.agents_md, encoding="utf-8") as handle:
                agents_md_text = handle.read()
        else:
            agents_md_text = payload.get("agents_md_text")
            if agents_md_text is None:
                raise ValueError(
                    "input.agents_md_text missing (or pass --agents-md PATH)"
                )
        plan = run_plan(agents_md_text, payload["learning_rows"])
    except (OSError, ValueError) as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 2

    sys.stdout.write(json.dumps(plan, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
