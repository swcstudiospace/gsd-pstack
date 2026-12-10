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
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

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
