#!/usr/bin/env python3
"""Assemble a handoff packet from ``STATE.md`` + phase artifacts (v6 handoff-packet).

Row 6 of milestone v6 (``.planning/phases/21-core-v6-subcommands/
REQUIREMENTS.md``), derived read-only from the upstream
``gsd-pause-work`` skill / ``pause-work`` workflow
(``gsd-core/skills/gsd-pause-work``, ``gsd-core/workflows/pause-work.md``):
pausing work gathers position, completed work, remaining work,
decisions and blockers.  This tool is the read-only extraction leg;
it writes nothing and invents nothing -- every prose field below is
copied verbatim from a source line (bullet/checkbox markers and
surrounding whitespace stripped), never synthesised prose.

Sources, in order: ``.planning/STATE.md``, then phase artifacts --
the ``--phase N`` phase directory when given, otherwise every
numbered directory under ``.planning/phases/`` (directories in phase
order, ``*.md`` files within each sorted by name).

Section mapping (markdown headings, case-insensitive): a heading
containing ``goal``/``objective`` feeds ``goal``; ``complet*`` feeds
``completed``; ``remaining``/``next``/``todo`` feeds ``remaining``;
``decision`` feeds ``decisions``; ``blocker``/``blocked`` feeds the
extracted ``blockers`` items.  Bullet lines, numbered lines and plain
paragraph lines under a mapped heading become items verbatim (table
rows are skipped).  List sections are de-duplicated preserving order;
``goal`` is the first non-empty goal section's lines joined with a
space.  ``artifacts`` lists the relative paths of the sources
actually read, in source order.

Output (sorted deterministic JSON on stdout)::

    {"artifacts": [...], "blockers": [...], "completed": [...],
     "decisions": [...], "goal": "<str>", "remaining": [...]}

``blockers`` holds extracted blocker items first, then structural
blockers (unreadable source, missing ``--phase`` directory), then
``"missing section: <name>"`` for each required section
(``goal``/``completed``/``remaining``/``decisions``/``artifacts``)
with no extracted content.

Exit codes: 0 = complete packet emitted, 1 = packet emitted with
missing sections (or structural problems) listed as blockers,
2 = usage error (root missing/not a directory, malformed ``--phase``;
the error goes to stderr).  ``--self-test`` builds tempfile fixtures
and exits 0 iff every expectation holds.  Stdlib-only, no network,
read-only.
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

_HEADING_RE = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")
_BULLET_RE = re.compile(r"^(?:[-*+]\s+|\d+[.)]\s+)(.*)$")
_CHECKBOX_RE = re.compile(r"^\[[ xX]\]\s+")
_PHASE_DIR_RE = re.compile(r"^(\d+)(?:[-_].*)?$")
_LIST_SECTIONS = ("completed", "remaining", "decisions", "blockers")


def _rel(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except (OSError, RuntimeError, ValueError):
        return path.as_posix()


def _classify(heading: str) -> str | None:
    h = heading.strip().lower()
    if "goal" in h or "objective" in h:
        return "goal"
    if "decision" in h:
        return "decisions"
    if "blocker" in h or "blocked" in h:
        return "blockers"
    if "remaining" in h or "next" in h or "todo" in h or "to do" in h:
        return "remaining"
    if "complet" in h:
        return "completed"
    return None


def _items(lines: list[str]) -> list[str]:
    items: list[str] = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith(("|", "#")):
            continue
        match = _BULLET_RE.match(line)
        text = match.group(1).strip() if match else line
        text = _CHECKBOX_RE.sub("", text).strip()
        if text:
            items.append(text)
    return items


def extract_sections(text: str) -> dict[str, list[str]]:
    """Extract mapped sections from one markdown text, verbatim."""
    sections: dict[str, list[str]] = {"goal": [], "completed": [], "remaining": [], "decisions": [], "blockers": []}
    current: str | None = None
    buffer: list[str] = []

    def flush() -> None:
        if current is not None:
            sections[current].extend(_items(buffer))

    for line in text.splitlines():
        match = _HEADING_RE.match(line.strip())
        if match:
            flush()
            current = _classify(match.group(1))
            buffer = []
        elif current is not None:
            buffer.append(line)
    flush()
    return sections


def _phase_dirs(phases_dir: Path, phase: int | None) -> list[Path]:
    if not phases_dir.is_dir():
        return []
    try:
        entries = sorted(phases_dir.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    numbered: list[tuple[int, Path]] = []
    for entry in entries:
        if not entry.is_dir():
            continue
        match = _PHASE_DIR_RE.match(entry.name)
        if match:
            numbered.append((int(match.group(1)), entry))
    numbered.sort(key=lambda pair: (pair[0], pair[1].name))
    if phase is not None:
        return [d for num, d in numbered if num == phase]
    return [d for _, d in numbered]


def build_packet(root: Path, phase: int | None = None) -> tuple[dict[str, Any], bool]:
    """Build ``(packet, incomplete)`` from ``root``; root must exist."""
    planning = root if root.name == ".planning" else root / ".planning"
    sources: list[Path] = []
    structural: list[str] = []

    state = planning / "STATE.md"
    if state.is_file():
        sources.append(state)

    phases_dir = planning / "phases"
    phase_dirs = _phase_dirs(phases_dir, phase)
    if phase is not None and not phase_dirs:
        structural.append(f"missing phase directory: phase {phase}")
    for phase_dir in phase_dirs:
        try:
            files = sorted(phase_dir.iterdir(), key=lambda p: p.name)
        except OSError as exc:
            structural.append(f"unreadable artifact: {_rel(phase_dir, root)} ({exc})")
            continue
        sources.extend(p for p in files if p.is_file() and p.suffix.lower() == ".md")

    goal = ""
    lists: dict[str, list[str]] = {name: [] for name in _LIST_SECTIONS}
    seen: dict[str, set[str]] = {name: set() for name in _LIST_SECTIONS}
    artifacts: list[str] = []
    for source in sources:
        rel = _rel(source, root)
        try:
            text = source.read_text(encoding="utf-8", errors="strict")
        except (OSError, UnicodeDecodeError) as exc:
            structural.append(f"unreadable artifact: {rel} ({exc})")
            continue
        artifacts.append(rel)
        extracted = extract_sections(text)
        if not goal and extracted["goal"]:
            goal = " ".join(extracted["goal"])
        for name in _LIST_SECTIONS:
            for item in extracted[name]:
                if item not in seen[name]:
                    seen[name].add(item)
                    lists[name].append(item)

    missing: list[str] = []
    if not goal:
        missing.append("goal")
    for name in ("completed", "remaining", "decisions"):
        if not lists[name]:
            missing.append(name)
    if not artifacts:
        missing.append("artifacts")

    blockers = lists["blockers"] + structural + [f"missing section: {name}" for name in missing]
    packet = {
        "goal": goal,
        "completed": lists["completed"],
        "remaining": lists["remaining"],
        "decisions": lists["decisions"],
        "artifacts": artifacts,
        "blockers": blockers,
    }
    return packet, bool(structural or missing)


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


_COMPLETE_STATE = (
    "# State\n\n"
    "## Goal\n\nShip the complete fixture handoff packet.\n\n"
    "## Completed\n\n"
    "- Built the fixture STATE.md\n"
    "- [x] Wrote the phase summary\n\n"
    "## Remaining\n\n"
    "- Wire the packet into CI\n"
    "1. Run the self-test\n\n"
    "## Decisions\n\n"
    "- Fixtures live in tempfile directories\n\n"
    "## Blockers\n\n"
    "- None known\n"
)
_COMPLETE_PHASE = (
    "# Phase 1 summary\n\n"
    "## Completed\n\n- Extra completed item from summary\n\n"
    "## Remaining\n\n- Extra remaining item from summary\n"
)


def _complete_fixture(tmp: Path, name: str) -> Path:
    repo = tmp / name
    _write(repo, ".planning/STATE.md", _COMPLETE_STATE)
    _write(repo, ".planning/phases/01-alpha/01-01-PLAN.md", "# Plan\n")
    _write(repo, ".planning/phases/01-alpha/01-SUMMARY.md", _COMPLETE_PHASE)
    _write(repo, ".planning/phases/02-beta/02-01-PLAN.md", "# Beta plan\n\n## Completed\n\n- Beta-only item\n")
    return repo


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)
        repo = _complete_fixture(tmp, "complete")

        packet, incomplete = build_packet(repo, phase=1)
        expect(not incomplete, "complete-phase: packet complete")
        expect(packet["goal"] == "Ship the complete fixture handoff packet.", "complete-phase: goal verbatim")
        expect(
            packet["completed"]
            == ["Built the fixture STATE.md", "Wrote the phase summary", "Extra completed item from summary"],
            "complete-phase: completed verbatim + phase artifacts",
        )
        expect(
            packet["remaining"]
            == ["Wire the packet into CI", "Run the self-test", "Extra remaining item from summary"],
            "complete-phase: remaining verbatim",
        )
        expect(packet["decisions"] == ["Fixtures live in tempfile directories"], "complete-phase: decisions")
        expect(
            packet["artifacts"]
            == [
                ".planning/STATE.md",
                ".planning/phases/01-alpha/01-01-PLAN.md",
                ".planning/phases/01-alpha/01-SUMMARY.md",
            ],
            "complete-phase: artifacts scoped by --phase",
        )
        expect(packet["blockers"] == ["None known"], "complete-phase: extracted blockers only, no missing sections")
        expect(build_packet(repo, phase=1) == (packet, incomplete), "complete-phase: deterministic on re-run")

        proc = subprocess.run(
            [sys.executable, str(script), "--root", str(repo), "--phase", "1"],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(proc.returncode == 0, "cli-complete: exits 0")
        try:
            payload = json.loads(proc.stdout)
            expect(
                payload["goal"] == packet["goal"] and payload["blockers"] == ["None known"], "cli-complete: packet JSON"
            )
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-complete: packet JSON")

        all_packet, all_incomplete = build_packet(repo)
        expect(not all_incomplete, "no-phase: all phases scanned, complete")
        expect("Beta-only item" in all_packet["completed"], "no-phase: later phase items included")

        reduced = tmp / "reduced"
        _write(
            reduced,
            ".planning/STATE.md",
            "# State\n\n## Goal\n\nOnly a goal is recorded.\n\n"
            "## Completed\n\n- One completed item\n\n"
            "## Remaining\n\n- One remaining item\n",
        )
        packet, incomplete = build_packet(reduced)
        expect(incomplete, "incomplete: flagged incomplete")
        expect(packet["decisions"] == [], "incomplete: decisions empty, never invented")
        expect(packet["blockers"] == ["missing section: decisions"], "incomplete: missing section listed as blocker")
        expect(packet["goal"] == "Only a goal is recorded.", "incomplete: goal still extracted verbatim")

        proc = subprocess.run(
            [sys.executable, str(script), "--root", str(reduced)],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(proc.returncode == 1, "cli-incomplete: exits 1")
        try:
            payload = json.loads(proc.stdout)
            expect(payload["blockers"] == ["missing section: decisions"], "cli-incomplete: packet still emitted")
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-incomplete: packet still emitted")

        ghost = tmp / "ghost-phase"
        _write(ghost, ".planning/STATE.md", _COMPLETE_STATE)
        packet, incomplete = build_packet(ghost, phase=9)
        expect(
            incomplete and "missing phase directory: phase 9" in packet["blockers"],
            "ghost-phase: missing phase dir is a blocker, packet emitted",
        )

        empty = tmp / "empty"
        empty.mkdir(parents=True)
        packet, incomplete = build_packet(empty)
        expect(
            incomplete and packet["artifacts"] == [] and "missing section: artifacts" in packet["blockers"],
            "empty-root: every section missing, packet emitted",
        )

        proc = subprocess.run(
            [sys.executable, str(script), "--root", str(tmp / "absent-root")],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(proc.returncode == 2 and proc.stdout == "", "cli-missing-root: exits 2, no stdout packet")

        proc = subprocess.run(
            [sys.executable, str(script), "--root", str(repo), "--phase", "0"],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(proc.returncode == 2, "cli-bad-phase: exits 2")

    return 1 if failures else 0


def _resolve_root(args: argparse.Namespace) -> Path:
    chosen = args.path or args.root or args.repo or "."
    return Path(chosen)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Assemble a handoff packet from STATE.md + phase artifacts; "
        "prints JSON {goal, completed, remaining, decisions, artifacts, blockers}.",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "Exit codes: 0 = complete packet emitted, 1 = packet emitted with missing "
            "sections listed as blockers, 2 = usage error. "
            "--self-test exits 0 on pass, 1 on failure.\n"
            "Examples:\n"
            "  handoff_packet.py --root .\n"
            "  handoff_packet.py --root /path/to/repo --phase 3 --json\n"
            "  handoff_packet.py --dry-run --root . --phase 1"
        ),
    )
    where = parser.add_mutually_exclusive_group()
    where.add_argument("path", nargs="?", default=None, help="repo root (default: cwd)")
    where.add_argument("--root", default=None, help="repo root containing .planning/ (default: cwd)")
    where.add_argument("--repo", default=None, help="alias for --root")
    parser.add_argument(
        "--phase", type=int, default=None, metavar="N", help="restrict phase artifacts to phase N (positive integer)"
    )
    parser.add_argument("--json", action="store_true", help="accepted; output is always JSON")
    parser.add_argument(
        "--dry-run", action="store_true", help="accepted; the packet build is read-only and writes nothing"
    )
    parser.add_argument("--self-test", action="store_true", help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    if args.phase is not None and args.phase < 1:
        parser.error("--phase must be a positive integer")
    root = _resolve_root(args)
    if not root.is_dir():
        print(
            json.dumps({"error": f"root '{root.as_posix()}' does not exist or is not a readable directory"}),
            file=sys.stderr,
        )
        return 2
    packet, incomplete = build_packet(root, phase=args.phase)
    print(json.dumps(packet, indent=2, sort_keys=True))
    return 1 if incomplete else 0


if __name__ == "__main__":
    sys.exit(main())
