#!/usr/bin/env python3
"""Check an AI-SPEC.md design contract against its eval review (read-only).

Executable leg for ``gsd-ai-integration-phase`` (authors ``AI-SPEC.md``)
paired with ``gsd-eval-review`` (audits an executed phase, writes
``EVAL-REVIEW.md``). Never writes anything; prints one JSON report:

    {"spec_present": bool,
     "sections": [{"name": str, "present": bool}, ...],
     "claims": [{"id": str, "text": str, "status": str,
                 "evidence_path": str (only when evidenced)}, ...]}

Sections are the nine canonical AI-SPEC sections in upstream order
(Sections 1, 1b, 2, 3, 4, 4b, 5, 6, 7). A section is present when a
heading matching one of its aliases exists and its body (up to the next
heading of the same or a shallower level) is non-empty.

Claims are the evaluation dimensions in the Evaluation Strategy section:
data rows of its first markdown table, or its bullet items when it has
no table. Ids are sequential ``CLM-1``, ``CLM-2``, ... in document order.

Statuses: without an eval review (none supplied, or the supplied path
does not exist) every claim is ``unchecked``. With one, each claim is
matched to a Dimension Coverage row (COVERED/PARTIAL/MISSING) by
normalized dimension name: COVERED with a resolvable evidence path ->
``implemented-and-evidenced``; COVERED or PARTIAL without one ->
``implemented-unproven``; MISSING or no row -> ``missing``. An evidence
path is a path-like token from the matched row's Finding cell only
that resolves to an existing file under the repo root; the review's
Files Found list does not evidence claims. Invariant:
``implemented-and-evidenced`` is never reported
without an ``evidence_path``, and that key appears only in that case.

Exit 1 iff the spec is missing or unreadable (report then has
``spec_present`` false, all sections absent, no claims); 0 otherwise.
An explicitly supplied eval review that exists but cannot be read is a
usage-style input error instead (planning_health F-4 style): a JSON
``{"error": ...}`` object on stderr, nothing on stdout, exit 2.
Deterministic output:
canonical section order, claims in document order, no timestamps.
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

REQUIRED_SECTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Failure Modes", ("failure modes", "failure mode")),
    ("Domain Rubric Ingredients",
     ("domain rubric ingredients", "domain rubric", "rubric ingredients")),
    ("Framework Selection",
     ("framework selection", "selected framework", "framework choice")),
    ("Framework Quick Reference",
     ("framework quick reference", "quick reference")),
    ("Implementation Guidance", ("implementation guidance",)),
    ("AI Systems Best Practices",
     ("ai systems best practices", "best practices")),
    ("Evaluation Strategy",
     ("evaluation strategy", "eval strategy", "evaluation")),
    ("Guardrails", ("guardrails", "guardrail")),
    ("Production Monitoring", ("production monitoring", "monitoring")),
)

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
SECTION_PREFIX_RE = re.compile(r"^section\s+[\d.]+[a-z]?\s*[:\-–—]?\s*")
PATH_TOKEN_RE = re.compile(
    r"/?(?:[A-Za-z0-9_.\-]+/)+[A-Za-z0-9_.\-]+"
    r"|/?[A-Za-z0-9_.\-]+\.(?:py|md|json|yaml|yml|toml|ts|tsx|js|jsx|cfg|sh|txt|csv)\b"
)
BULLET_RE = re.compile(r"^\s*[-*]\s+(?:\[[ xX]\]\s+)?(.+?)\s*$")
SEPARATOR_CELL_RE = re.compile(r"^:?-+:?$")
EVAL_STATUSES = ("covered", "partial", "missing")


def _normalize(text: str) -> str:
    """Lowercase, drop a leading ``Section N`` prefix, collapse punctuation."""
    lowered = SECTION_PREFIX_RE.sub("", text.strip().lower())
    lowered = re.sub(r"[^a-z0-9]+", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def _headings(lines: list[str]) -> list[tuple[int, str, int]]:
    """(level, raw title, line index) for every markdown heading."""
    found = []
    for index, line in enumerate(lines):
        match = HEADING_RE.match(line)
        if match:
            found.append((len(match.group(1)), match.group(2), index))
    return found


def _span(headings: list[tuple[int, str, int]], position: int, total: int) -> tuple[int, int]:
    """(body_start, body_end) line span for the heading at ``position``."""
    level, _title, start = headings[position]
    end = total
    for next_level, _t, next_index in headings[position + 1:]:
        if level >= next_level:
            end = next_index
            break
    return start + 1, end


def _section_positions(lines: list[str]) -> tuple[list[tuple[int, str, int]], dict[str, int]]:
    """Map canonical section name -> (heading position) for matched headings."""
    headings = _headings(lines)
    matched: dict[str, int] = {}
    for position, (_level, title, _index) in enumerate(headings):
        normalized = _normalize(title)
        for name, aliases in REQUIRED_SECTIONS:
            if name in matched:
                continue
            if any(alias in normalized for alias in aliases):
                matched[name] = position
                break
    return headings, matched


def section_report(lines: list[str]) -> list[dict[str, Any]]:
    """Canonical [{name, present}] list; present requires a non-empty body."""
    headings, matched = _section_positions(lines)
    report = []
    for name, _aliases in REQUIRED_SECTIONS:
        present = False
        if name in matched:
            start, end = _span(headings, matched[name], len(lines))
            present = any(line.strip() for line in lines[start:end]
                          if not HEADING_RE.match(line))
        report.append({"name": name, "present": present})
    return report


def _table_rows(lines: list[str]) -> list[list[str]]:
    """Data rows (cell lists) of every markdown table, header excluded."""
    rows = []
    header_seen = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("|"):
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if all(SEPARATOR_CELL_RE.match(c) for c in cells if c):
                continue
            if not header_seen:
                header_seen = True
                continue
            rows.append(cells)
        else:
            header_seen = False
    return rows


def _first_table_rows(lines: list[str]) -> list[list[str]]:
    """Data rows of the first markdown table only, header excluded."""
    rows = []
    header_seen = False
    seen_table = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("|"):
            seen_table = True
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if all(SEPARATOR_CELL_RE.match(c) for c in cells if c):
                continue
            if not header_seen:
                header_seen = True
                continue
            rows.append(cells)
        elif seen_table:
            break
    return rows


def claim_texts(lines: list[str]) -> list[str]:
    """Claim texts from the Evaluation Strategy section, in document order."""
    headings, matched = _section_positions(lines)
    if "Evaluation Strategy" not in matched:
        return []
    start, end = _span(headings, matched["Evaluation Strategy"], len(lines))
    body = lines[start:end]
    texts = []
    for cells in _first_table_rows(body):
        parts = [c for c in cells[:2] if c]
        if parts:
            texts.append(" — ".join(parts))
    if texts:
        return texts
    for line in body:
        match = BULLET_RE.match(line)
        if match and match.group(1).strip():
            texts.append(match.group(1).strip())
    return texts


def _path_tokens(text: str) -> list[str]:
    """Path-like tokens in ``text``, trailing punctuation stripped.

    Only the trailing end is stripped: stripping both ends would eat
    a leading ``.`` (``./bench/...`` -> ``/bench/...``,
    ``.github/...`` -> ``github/...``) and break resolution, while a
    trailing ``.``/``;`` etc. is sentence punctuation, not path.
    """
    tokens = []
    for token in PATH_TOKEN_RE.findall(text):
        cleaned = token.rstrip(".,;:)]}\"'")
        if cleaned and cleaned not in tokens:
            tokens.append(cleaned)
    return tokens


def parse_eval_review(lines: list[str]) -> tuple[list[dict[str, str]], list[str]]:
    """Dimension rows + Files Found tokens from an EVAL-REVIEW.md text.

    Returns (rows, file_tokens) where rows are dicts with normalized
    ``dimension``, raw ``status`` label, and ``finding`` text.
    """
    rows = []
    for cells in _table_rows(lines):
        if len(cells) in (0, 1):
            continue
        status = _normalize(cells[1])
        if status not in EVAL_STATUSES or not cells[0]:
            continue
        finding = cells[3] if len(cells) > 3 else ""
        rows.append({"dimension": _normalize(cells[0]),
                     "status": status, "finding": finding})
    file_tokens = []
    in_files = False
    for line in lines:
        heading = HEADING_RE.match(line)
        if heading:
            in_files = "files found" in _normalize(heading.group(2))
            continue
        if in_files:
            for token in _path_tokens(line):
                if token not in file_tokens:
                    file_tokens.append(token)
    return rows, file_tokens


def _resolve_evidence(repo: Path, tokens: list[str]) -> str | None:
    """First token resolving to an existing file under ``repo``, else None."""
    root = Path(repo).resolve()
    for token in tokens:
        candidate = Path(token)
        path = candidate if candidate.is_absolute() else root / candidate
        if path.is_file():
            try:
                return path.resolve().relative_to(root).as_posix()
            except ValueError:
                continue
    return None


def _match_row(rows: list[dict[str, str]], claim_text: str) -> dict[str, str] | None:
    """Eval row for a claim: deterministic best match.

    Priority: (1) dimension exactly equals the whole normalized claim;
    (2) dimension exactly equals the normalized claim part before the
    first `` - ``/`` — `` separator (claims are ``Dimension - Rubric``
    pairs); (3) the longest dimension that is a substring of the
    normalized claim, ties broken by document order.
    """
    normalized = _normalize(claim_text)
    for row in rows:
        if row["dimension"] == normalized:
            return row
    head = re.split(r"\s+[-–—]\s+", claim_text, maxsplit=1)[0]
    head_normalized = _normalize(head)
    if head_normalized:
        for row in rows:
            if row["dimension"] == head_normalized:
                return row
    best = None
    best_len = -1
    for row in rows:
        dim = row["dimension"]
        if dim and dim in normalized and len(dim) > best_len:
            best = row
            best_len = len(dim)
    return best


def _absent_spec_report() -> dict[str, Any]:
    return {
        "spec_present": False,
        "sections": [
            {"name": name, "present": False}
            for name, _aliases in REQUIRED_SECTIONS
        ],
        "claims": [],
    }


def build_report(
    repo: str | Path, spec_path: str | Path, eval_path: str | Path | None
) -> tuple[dict[str, Any], int]:
    """Return (report, exit_code).

    Exit 1 iff the spec file is missing or unreadable (``OSError`` on
    read; report then has ``spec_present`` false, all sections absent,
    no claims). An existing eval review that cannot be read returns
    ``({"error": ...}, 2)``; ``main`` prints that JSON to stderr and
    nothing to stdout (planning_health F-4 usage-error style).
    """
    repo = Path(repo).resolve()
    spec = Path(spec_path)
    if not spec.is_absolute():
        spec = repo / spec
    if not spec.is_file():
        return _absent_spec_report(), 1
    try:
        lines = spec.read_text(
            encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return _absent_spec_report(), 1
    eval_rows: list[dict[str, str]] | None = None
    file_tokens: list[str] = []
    if eval_path is not None:
        review = Path(eval_path)
        if not review.is_absolute():
            review = repo / review
        if review.is_file():
            try:
                review_lines = review.read_text(
                    encoding="utf-8", errors="replace").splitlines()
            except OSError as exc:
                detail = exc.strerror or str(exc)
                return {
                    "error": f"cannot read eval review "
                             f"'{review.as_posix()}': {detail}",
                }, 2
            eval_rows, file_tokens = parse_eval_review(review_lines)
    claims = []
    for number, text in enumerate(claim_texts(lines), start=1):
        claim = {"id": f"CLM-{number}", "text": text, "status": "unchecked"}
        if eval_rows is not None:
            row = _match_row(eval_rows, text)
            if row is None or row["status"] == "missing":
                claim["status"] = "missing"
            elif row["status"] == "covered":
                tokens = _path_tokens(row["finding"])
                evidence = _resolve_evidence(repo, tokens)
                if evidence is not None:
                    claim["status"] = "implemented-and-evidenced"
                    claim["evidence_path"] = evidence
                else:
                    claim["status"] = "implemented-unproven"
            else:
                claim["status"] = "implemented-unproven"
        claims.append(claim)
    report = {
        "spec_present": True,
        "sections": section_report(lines),
        "claims": claims,
    }
    return report, 0


SPEC_COMPLETE = (
    "# AI-SPEC — Phase 1: Demo\n\n"
    "## Section 1 — Failure Modes\n\nHallucinated citations.\n\n"
    "## Section 1b — Domain Rubric Ingredients\n\nClinician rubric.\n\n"
    "## Section 2 — Framework Selection\n\nLangChain.\n\n"
    "## Section 3 — Framework Quick Reference\n\npip install x.\n\n"
    "## Section 4 — Implementation Guidance\n\nUse gpt-4o.\n\n"
    "## Section 4b — AI Systems Best Practices\n\nPydantic models.\n\n"
    "## Section 5 — Evaluation Strategy\n\n"
    "| Dimension | Rubric |\n|---|---|\n"
    "| Task completion | Exact match |\n"
    "| Safety guardrails | Refusal quality |\n"
    "| Latency budget | p95 under 2s |\n\n"
    "## Section 6 — Guardrails\n\nOutput filter.\n\n"
    "## Section 7 — Production Monitoring\n\nPhoenix tracing.\n"
)

EVAL_COMPLETE = (
    "# EVAL-REVIEW — Phase 1: Demo\n\n"
    "## Dimension Coverage\n\n"
    "| Dimension | Status | Measurement | Finding |\n"
    "|-----------|--------|-------------|---------|\n"
    "| Task completion | COVERED | Automated | tests/eval/test_completion.py passes |\n"
    "| Safety guardrails | PARTIAL | Automated | filter exists, rubric thin |\n"
    "| Latency budget | MISSING | Automated | no benchmark found |\n\n"
    "## Files Found\n\n- tests/eval/test_completion.py\n"
)


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        (root / "tests" / "eval").mkdir(parents=True)
        (root / "tests" / "eval" / "test_completion.py").write_text(
            "def test_ok():\n    pass\n", encoding="utf-8")
        (root / "AI-SPEC.md").write_text(SPEC_COMPLETE, encoding="utf-8")
        (root / "EVAL-REVIEW.md").write_text(EVAL_COMPLETE, encoding="utf-8")

        report, code = build_report(root, "AI-SPEC.md", "EVAL-REVIEW.md")
        expect(code == 0 and report["spec_present"] is True,
               "complete: spec present, exit 0")
        expect(all(s["present"] for s in report["sections"]),
               "complete: all nine sections present")
        by_id = {c["id"]: c for c in report["claims"]}
        expect(by_id["CLM-1"]["status"] == "implemented-and-evidenced"
               and by_id["CLM-1"].get("evidence_path")
               == "tests/eval/test_completion.py",
               "status: COVERED with evidence file is evidenced")
        expect(by_id["CLM-2"]["status"] == "implemented-unproven"
               and "evidence_path" not in by_id["CLM-2"],
               "status: PARTIAL is implemented-unproven, no evidence_path")
        expect(by_id["CLM-3"]["status"] == "missing",
               "status: MISSING row is missing")
        expect(
            all(c.get("evidence_path") for c in report["claims"]
                if c["status"] == "implemented-and-evidenced")
            and all("evidence_path" not in c for c in report["claims"]
                    if c["status"] != "implemented-and-evidenced"),
            "invariant: evidenced iff evidence_path present")

        report2, _code2 = build_report(root, "AI-SPEC.md", None)
        expect(all(c["status"] == "unchecked" for c in report2["claims"]),
               "no eval review: every claim unchecked")

        empty = Path(tmp) / "empty"
        empty.mkdir()
        missing, missing_code = build_report(empty, "AI-SPEC.md", None)
        expect(missing_code == 1 and missing["spec_present"] is False
               and missing["claims"] == []
               and not any(s["present"] for s in missing["sections"]),
               "missing spec: exit 1, spec_present false, no claims")
        shallow_lines = [
            "## Section 7 — Production Monitoring", "", "# Appendix", "",
            "Appendix prose only.",
        ]
        shallow = {s["name"]: s["present"]
                   for s in section_report(shallow_lines)}
        expect(shallow["Production Monitoring"] is False,
               "shallower heading: empty section before # Appendix "
               "is absent")

        proc = subprocess.run(
            [sys.executable, str(script), "--repo", str(root),
             "--eval-review", "EVAL-REVIEW.md"],
            capture_output=True, text=True, check=False)
        parsed = json.loads(proc.stdout) if proc.stdout.strip() else {}
        expect(proc.returncode == 0
               and parsed.get("spec_present") is True,
               "cli: complete tree exits 0 with JSON report")
        proc_missing = subprocess.run(
            [sys.executable, str(script), "--repo", str(empty)],
            capture_output=True, text=True, check=False)
        expect(proc_missing.returncode == 1,
               "cli: missing spec exits 1")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Check AI-SPEC.md sections and claim evidence.",
    )
    parser.add_argument("--repo", default=".",
                        help="repository root (default: cwd)")
    parser.add_argument("--spec", default="AI-SPEC.md",
                        help="AI-SPEC.md path, relative to --repo "
                             "(default: AI-SPEC.md)")
    parser.add_argument("--eval-review", default=None,
                        help="optional EVAL-REVIEW.md path, relative "
                             "to --repo; without it claims are unchecked")
    parser.add_argument("--self-test", action="store_true",
                        help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    report, code = build_report(Path(args.repo), args.spec,
                                args.eval_review)
    if code == 2:
        print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())