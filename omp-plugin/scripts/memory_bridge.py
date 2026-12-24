#!/usr/bin/env python3
"""Merge memory components into one deterministic brief.

Merge design
------------
This script is the file-level merger for the memory sources that the
surrounding workflows already produce:

* Planning state (``.planning/STATE.md``, ``.planning/ROADMAP.md``) is the
  authoritative, always-required record of where the project stands: the
  phase/milestone state and the roadmap it is executing against.
* Pstack *recall* briefs (``plugins/pstack/skills/recall``) reconstruct a
  tight current-state capsule from chat history and the shared record;
  whatever recall brief files a run leaves behind are picked up from
  ``.gsd/memory/*.md``.
* Pstack *reflect* (``plugins/pstack/skills/reflect``) mines durable
  learnings worth keeping across sessions; those learnings reach this
  merger the same way, as files under ``.gsd/memory/``.
* GSD MemPalace recall/capture (``gsd-core/commands/gsd/mempalace-*.md``)
  files decisions, patterns and surprises into MemPalace when that
  capability is enabled; the local pointers/artifacts it leaves are picked
  up from ``.planning/mempalace*``.  This script reads those local files
  only -- it does not contact a MemPalace service and does not mine chat
  transcripts itself.

Sources are merged in one fixed order -- STATE, ROADMAP, recall briefs
(sorted), MemPalace pointers (sorted) -- so the output is byte-for-byte
deterministic for a given input tree: no timestamps, no random ordering.
Each section carries its source path and the first 12 hex chars of the
SHA-256 of its content.  Sections whose full content hash duplicates an
earlier section are dropped (the first occurrence wins).

The script never writes anything except the file named by ``--out``;
without ``--out`` the brief goes to stdout.

Capsule mode (``--capsule``, E-P5 ``pstack-recall-packet``)
----------------------------------------------------------
``--capsule`` emits the recall packet shape as JSON instead of the brief::

    {capsule: {where_we_are, open_loops, next_action, evidence_refs[]},
     learnings: [{fact, source_ref}]}

plus a ``findings`` list (present only when non-empty).  Inputs are the
same caller-supplied files the brief merges (planning state, roadmap,
``.gsd/memory/*.md`` capsules), read in the same fixed order; no required
source is demanded, so a memory-capsule-only tree still yields a capsule.
Fields are extracted only from explicit cues in those files, never
invented: ``where_we_are:`` / ``next_action:`` / ``next move:`` /
``open_loops:`` labelled lines, ``## Where we are`` / ``## Open loops`` /
``## Next action`` / ``## Learnings`` sections, ``learning:`` /
``fact:`` lines, and unchecked ``- [ ]`` items (open loops; the first is
the fallback next action when none is labelled).  The fallback where-we-are
is the first content line of the first source.  Repeated extraction keeps
the first value for the scalar fields and de-duplicates list fields in
source order.

``evidence_refs`` holds sorted repo-relative paths of files that actually
contributed a field or learning, plus every explicitly cited evidence ref
(``evidence_refs:`` / ``evidence:`` lines and evidence sections) that
resolves to a real file under the repo.  A cited ref -- evidence or a
learning ``source_ref:`` -- that does not resolve is reported as a
``capsule/dangling-ref`` finding, is never emitted in ``evidence_refs``,
and makes the exit code 1.  A learning's ``source_ref`` is its explicitly
cited resolved file, else the file it was read from -- except
transcript-mined learnings, which are marked ``unverified``: an explicit
``unverified``/transcript/non-path source, a trailing ``(transcript)``
marker, or a learning read from a ``*transcript*``/``*reflect*`` file
without a resolvable cited source.  Output is deterministic JSON (sorted
refs and findings, no timestamps); exit 0 when no findings, else 1.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REQUIRED_SOURCES = (".planning/STATE.md", ".planning/ROADMAP.md")
OPTIONAL_PATTERNS = (".gsd/memory/*.md", ".planning/mempalace*")


@dataclass
class Source:
    """One memory source file read from the repo tree."""

    rel: str  # repo-relative POSIX path, used in the section heading
    digest: str  # full hex SHA-256 of the raw file bytes
    text: str  # file content decoded as UTF-8 (lossy)


def collect_sources(repo: Path) -> tuple[list[Source], list[str], list[str]]:
    """Collect sources in fixed merge order.

    Returns ``(sources, missing_required, missing_optional_patterns)``:
    sources present in merge order, the required rel paths that are absent,
    and the optional glob patterns that matched no file.
    """
    sources: list[Source] = []
    missing_required: list[str] = []

    def add(path: Path) -> None:
        raw = path.read_bytes()
        sources.append(
            Source(
                rel=path.relative_to(repo).as_posix(),
                digest=hashlib.sha256(raw).hexdigest(),
                text=raw.decode("utf-8", errors="replace"),
            )
        )

    for rel in REQUIRED_SOURCES:
        path = repo / rel
        if path.is_file():
            add(path)
        else:
            missing_required.append(rel)

    missing_optional: list[str] = []
    for pattern in OPTIONAL_PATTERNS:
        matched = sorted(
            (p for p in repo.glob(pattern) if p.is_file()),
            key=lambda p: p.relative_to(repo).as_posix(),
        )
        if not matched:
            missing_optional.append(pattern)
        for path in matched:
            add(path)

    return sources, missing_required, missing_optional


def dedupe(sources: list[Source]) -> list[Source]:
    """Drop sources whose content hash already appeared (first wins)."""
    seen: set[str] = set()
    kept: list[Source] = []
    for source in sources:
        if source.digest not in seen:
            seen.add(source.digest)
            kept.append(source)
    return kept


def build_brief(repo: Path) -> str:
    """Render the merged brief for ``repo`` as deterministic text."""
    sources, missing_required, _ = collect_sources(repo)
    if missing_required:
        raise FileNotFoundError(
            "missing required sources: " + ", ".join(missing_required)
        )
    chunks = ["# Memory brief\n"]
    for source in dedupe(sources):
        chunks.append(f"\n## {source.rel} sha256:{source.digest[:12]}\n")
        body = source.text
        if body and not body.endswith("\n"):
            body += "\n"
        chunks.append(body)
    return "".join(chunks)


def run_check(repo: Path) -> int:
    """Verify required sources exist; list absent optional patterns as SKIP."""
    sources, missing_required, missing_optional = collect_sources(repo)
    present = {source.rel for source in sources}
    for rel in REQUIRED_SOURCES:
        print(f"{'OK' if rel in present else 'MISSING'} {rel}")
    for source in sources:
        if source.rel not in REQUIRED_SOURCES:
            print(f"OK {source.rel}")
    for pattern in missing_optional:
        print(f"SKIP {pattern}")
    return 1 if missing_required else 0


# --- Capsule mode (E-P5) -------------------------------------------------

_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")
_LABEL_RE = re.compile(
    r"^\s*(?:[-*+]\s*)?([A-Za-z][A-Za-z0-9 _\-]*?)\s*[:=]\s+(.+?)\s*$"
)
_CHECKBOX_RE = re.compile(r"^\s*[-*+]\s*\[\s\]\s+(.+?)\s*$")
_BULLET_RE = re.compile(r"^\s*(?:[-*+]\s+|\d{1,3}[.)]\s+)(.+?)\s*$")
_SOURCE_MARKER_RE = re.compile(
    r"[\(\[]?\s*(?:source_ref|source|ref)\s*[:=]\s*([^\s,;\)\]]+)[\)\]]?",
    re.IGNORECASE,
)
_TRAILING_TRANSCRIPT_RE = re.compile(
    r"[\(\[]\s*transcript\s*[\)\]]\s*$", re.IGNORECASE
)
_TOKEN_SPLIT_RE = re.compile(r"[\s,;]+")

# Normalised heading/label text (lowercase, ``_``/``-`` folded to spaces).
_SECTION_ALIASES = {
    "where we are": "where",
    "current state": "where",
    "current status": "where",
    "open loops": "open",
    "open loop": "open",
    "open threads": "open",
    "open items": "open",
    "open questions": "open",
    "pending": "open",
    "remaining work": "open",
    "next action": "next",
    "next actions": "next",
    "next move": "next",
    "next step": "next",
    "next steps": "next",
    "learnings": "learnings",
    "learning": "learnings",
    "lessons": "learnings",
    "durable learnings": "learnings",
    "evidence refs": "evidence",
    "evidence ref": "evidence",
    "evidence": "evidence",
}
_LABEL_ALIASES = {
    **_SECTION_ALIASES,
    "status": "where",
    "todo": "open",
    "to do": "open",
    "fact": "learning",
}


def _norm_key(text: str) -> str:
    folded = text.strip().lower().replace("_", " ").replace("-", " ")
    return re.sub(r"\s+", " ", folded).strip(":`#*")


def _clean_token(token: str) -> str:
    return token.strip().strip("`'\"()[]{} ,;")


def _resolve_ref(repo: Path, token: str, source_rel: str, findings: list[dict[str, str]]) -> str | None:
    clean = _clean_token(token)
    if not clean or clean.lower() == "unverified":
        return None
    if "://" in clean or clean.startswith("#") or "*" in clean or "?" in clean:
        return None
    path_like = "/" in clean or clean.lower().endswith((".md", ".txt", ".json", ".yaml", ".yml", ".py", ".sh"))
    if not path_like:
        return None
    candidate = Path(clean) if Path(clean).is_absolute() else repo / clean
    resolved = candidate.resolve()
    try:
        rel = resolved.relative_to(repo.resolve()).as_posix()
    except ValueError:
        rel = None
    if rel is not None and resolved.is_file():
        return rel
    findings.append({"id": "capsule/dangling-ref", "ref": clean, "source": source_rel, "detail": "evidence ref does not resolve to a file under the repo: " + clean})
    return None


def _is_transcript_file(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1].lower()
    return "transcript" in name or "reflect" in name


def _make_learning(repo: Path, raw: str, source_rel: str, findings: list[dict[str, str]]) -> dict[str, str] | None:
    fact = raw.strip()
    forced_unverified = False
    if _TRAILING_TRANSCRIPT_RE.search(fact):
        forced_unverified = True
        fact = _TRAILING_TRANSCRIPT_RE.sub("", fact).strip()
    marker = _SOURCE_MARKER_RE.search(fact)
    source_ref = source_rel
    if marker:
        token = _clean_token(marker.group(1))
        fact = _SOURCE_MARKER_RE.sub("", fact, count=1).strip()
        fact = _TRAILING_TRANSCRIPT_RE.sub("", fact).strip()
        lowered = token.lower()
        if lowered == "unverified" or "transcript" in lowered or ("/" not in token and not lowered.endswith((".md", ".txt", ".json", ".yaml", ".yml", ".py", ".sh"))):
            source_ref = "unverified"
        else:
            resolved_rel = _resolve_ref(repo, token, source_rel, findings)
            source_ref = resolved_rel if resolved_rel is not None else "unverified"
    elif forced_unverified or _is_transcript_file(source_rel):
        source_ref = "unverified"
    fact = re.sub(r"\s*[\u2014\-;:]+$", "", fact).strip()
    if not fact:
        return None
    return {"fact": fact, "source_ref": source_ref}


def build_capsule(repo: Path) -> dict[str, Any]:
    """Build the E-P5 recall packet for ``repo`` (see module docstring)."""
    repo = Path(repo).resolve()
    sources, _missing_required, _missing_optional = collect_sources(repo)
    sources = dedupe(sources)
    findings: list[dict[str, str]] = []
    resolved_refs: set[str] = set()
    contributors: set[str] = set()
    where_value = None
    where_parts: list[str] = []
    next_value = None
    next_parts: list[str] = []
    open_loops: list[str] = []
    seen_loops: set[str] = set()
    learnings: list[dict[str, str]] = []
    seen_learnings: set[tuple[str, str]] = set()
    fallback_where = None

    def clean_value(text: str) -> str:
        bullet = _BULLET_RE.match(text.strip())
        value = bullet.group(1) if bullet else text.strip()
        return value.strip().strip("`'\"").strip()

    def add_loop(text: str, rel: str) -> None:
        value = clean_value(text)
        if value and value not in seen_loops:
            seen_loops.add(value)
            open_loops.append(value)
            contributors.add(rel)

    def add_learning(text: str, rel: str) -> None:
        item = _make_learning(repo, clean_value(text), rel, findings)
        if item is None:
            return
        key = (item["fact"], item["source_ref"])
        if key not in seen_learnings:
            seen_learnings.add(key)
            learnings.append(item)
            contributors.add(rel)
            if item["source_ref"] != "unverified":
                resolved_refs.add(item["source_ref"])

    def add_refs(text: str, rel: str) -> None:
        for token in _TOKEN_SPLIT_RE.split(text.strip()):
            resolved_rel = _resolve_ref(repo, token, rel, findings)
            if resolved_rel is not None:
                resolved_refs.add(resolved_rel)

    for source in sources:
        rel = source.rel
        section = None
        for line in source.text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            heading = _HEADING_RE.match(line)
            if heading:
                section = _SECTION_ALIASES.get(_norm_key(heading.group(1)))
                continue
            if fallback_where is None:
                candidate = clean_value(stripped)
                label_probe = _LABEL_RE.match(line)
                probe_alias = None
                if label_probe:
                    probe_alias = _LABEL_ALIASES.get(_norm_key(label_probe.group(1)))
                if probe_alias is None and candidate:
                    fallback_where = candidate
            checkbox = _CHECKBOX_RE.match(line)
            if checkbox:
                if section == "learnings":
                    add_learning(checkbox.group(1), rel)
                else:
                    add_loop(checkbox.group(1), rel)
                continue
            label = _LABEL_RE.match(line)
            alias = None
            if label:
                alias = _LABEL_ALIASES.get(_norm_key(label.group(1)))
            if label is not None and alias is not None and section != "evidence":
                value = label.group(2)
                if alias == "learnings" or alias == "learning":
                    add_learning(value, rel)
                elif alias == "evidence":
                    add_refs(value, rel)
                elif alias == "open":
                    add_loop(value, rel)
                elif alias == "where":
                    if where_value is None and not where_parts:
                        cleaned = clean_value(value)
                        if cleaned:
                            where_value = cleaned
                            contributors.add(rel)
                elif alias == "next":
                    if next_value is None and not next_parts:
                        cleaned = clean_value(value)
                        if cleaned:
                            next_value = cleaned
                            contributors.add(rel)
                continue
            if section == "where":
                cleaned = clean_value(stripped)
                if cleaned and where_value is None:
                    where_parts.append(cleaned)
                    contributors.add(rel)
            elif section == "next":
                cleaned = clean_value(stripped)
                if cleaned and next_value is None:
                    next_parts.append(cleaned)
                    contributors.add(rel)
            elif section == "open":
                add_loop(stripped, rel)
            elif section == "learnings":
                add_learning(stripped, rel)
            elif section == "evidence":
                add_refs(stripped, rel)

    where_we_are = where_value or " ".join(where_parts).strip() or (fallback_where or "")
    next_action = next_value or " ".join(next_parts).strip() or (open_loops[0] if open_loops else "")
    evidence_refs = sorted(resolved_refs | contributors)
    if not evidence_refs and sources:
        evidence_refs = sorted({item.rel for item in sources})
    unique_findings = []
    seen_findings = set()
    for finding in findings:
        key = (finding["id"], finding["ref"], finding["source"], finding["detail"])
        if key not in seen_findings:
            seen_findings.add(key)
            unique_findings.append(finding)
    unique_findings.sort(key=lambda f: (f["id"], f["ref"], f["source"], f["detail"]))
    payload: dict[str, Any] = {
        "capsule": {
            "where_we_are": where_we_are,
            "open_loops": open_loops,
            "next_action": next_action,
            "evidence_refs": evidence_refs,
        },
        "learnings": learnings,
    }
    if unique_findings:
        payload["findings"] = unique_findings
    return payload


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        (root / ".planning").mkdir(parents=True)
        (root / ".gsd" / "memory").mkdir(parents=True)
        (root / ".planning" / "STATE.md").write_text(
            "# State\n\nstate body\n", encoding="utf-8"
        )
        (root / ".planning" / "ROADMAP.md").write_text(
            "# Roadmap\n\nroadmap body\n", encoding="utf-8"
        )
        (root / ".gsd" / "memory" / "a-recall.md").write_text(
            "recall body\n", encoding="utf-8"
        )
        (root / ".gsd" / "memory" / "b-recall.md").write_text(
            "recall body\n", encoding="utf-8"
        )
        (root / ".planning" / "mempalace-notes.md").write_text(
            "mempalace pointer\n", encoding="utf-8"
        )

        first = build_brief(root)
        second = build_brief(root)
        expect(first == second, "idempotent: merge twice is byte-identical")

        recall_hash12 = hashlib.sha256(b"recall body\n").hexdigest()[:12]
        expect(
            first.count(f"sha256:{recall_hash12}") == 1
            and "a-recall.md" in first
            and "b-recall.md" not in first
            and first.count("\n## ") == 4,
            "dedupe: identical files yield one section",
        )

        empty = Path(tmp) / "empty"
        empty.mkdir()
        proc = subprocess.run(
            [sys.executable, str(script), "--repo", str(empty), "--check"],
            capture_output=True,
            text=True,
            check=False,
        )
        combined = proc.stdout + proc.stderr
        expect(
            proc.returncode == 1
            and ".planning/STATE.md" in combined
            and ".planning/ROADMAP.md" in combined
            and "SKIP" in combined,
            "check-empty: exits 1 naming missing required",
        )

        ok_proc = subprocess.run(
            [sys.executable, str(script), "--repo", str(root), "--check"],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(ok_proc.returncode == 0, "check-ok: exits 0 on a complete tree")

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Merge memory components into one deterministic brief.",
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="repository root to read memory sources from (default: cwd)",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="write the brief to this file instead of stdout",
    )
    parser.add_argument(
        "--capsule",
        action="store_true",
        help="emit the E-P5 recall packet JSON instead of the brief",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify required sources exist; absent optional sources are SKIP",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    repo = Path(args.repo).resolve()

    if args.capsule:
        payload = build_capsule(repo)
        text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        if args.out:
            out_path = Path(args.out)
            if out_path.parent != Path(""):
                out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(text, encoding="utf-8", newline="\n")
        else:
            sys.stdout.write(text)
        return 1 if payload.get("findings") else 0

    if args.check:
        return run_check(repo)

    try:
        brief = build_brief(repo)
    except FileNotFoundError as exc:
        print(f"MISSING {exc.args[0].removeprefix('missing required sources: ')}", file=sys.stderr)
        return 1

    if args.out:
        out_path = Path(args.out)
        if out_path.parent != Path(""):
            out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(brief, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(brief)
    return 0


if __name__ == "__main__":
    sys.exit(main())
