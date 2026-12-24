#!/usr/bin/env python3
"""Read-only milestone-close readiness check (row 10, milestone-close-check).

Answers the gsd-complete-milestone step-1 question -- check that all
phases in the milestone have completed plans (a SUMMARY artifact
exists) -- without archiving anything: it never writes, tags, or
moves files.

Scope and inputs
----------------
The --root argument names a repository root containing a .planning/
tree, or the .planning directory itself (mirroring planning_health):
ROADMAP.md, STATE.md and phases/ are looked up directly inside the
planning directory.  The milestone scope is every distinct phase
number named by ROADMAP.md -- markdown headings of the form
"Phase N: ..." and checklist/bullet lines "- [x] Phase N: ..." --
parsed with the same regexes as planning_health.py.  Phase
directories under phases/ are subdirectories whose name starts with
a number (01-alpha, 12-v4-...); non-numeric entries are ignored.

Output (sorted deterministic JSON on stdout)::

    {"blockers": [str, ...],
     "phases": [{"missing_artifacts": [str, ...], "num": int,
                 "status": str}, ...],
     "ready": bool}

Per-phase status, in ascending phase-number order:

complete
    At least one phase directory for the number directly contains a
    SUMMARY artifact: a file named SUMMARY.md or ending in
    -SUMMARY.md (case-insensitive; nested summaries do not count).
missing_summary
    A phase directory exists but none contains a SUMMARY artifact.
    missing_artifacts is ["SUMMARY.md"].
missing_dir
    No phase directory exists for the number.
    missing_artifacts is ["phase_dir", "SUMMARY.md"].

If several directories share one phase number, any one of them
holding a SUMMARY artifact completes the phase.

Blockers (deterministic order: STATE first, then the unreadable
phases/ note, then per-phase blockers in ascending number order):

* "missing .planning/STATE.md" -- STATE.md is not a regular file in
  the planning directory.
* "unreadable .planning/phases/ directory" -- listing phases/ raised
  OSError; every roadmap phase then also reports missing_dir.
* "phase N: missing phase directory" / "phase N: missing SUMMARY.md".

Exit codes: 0 = ready (every phase complete, no blockers),
1 = not ready (blockers listed), 2 = usage/malformed input --
missing/invalid --root, missing or unreadable ROADMAP.md, or a
ROADMAP.md naming no phases; the error JSON goes to stderr and
stdout stays empty.  --self-test builds tempfile fixtures and exits
0 iff every expectation holds.  Read-only: writes nothing, no network.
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

ROADMAP_PHASE_RE = re.compile(
    r"^\s{0,3}#{1,6}\s+Phase\s+(\d+)\b"
    r"|^\s*[-*+]\s*(?:\[[ xX]\]\s*)?Phase\s+(\d+)\b"
)
PHASE_DIR_RE = re.compile(r"^(\d+)(?:[-_].*)?$")


def parse_roadmap_phases(text: str) -> list[int]:
    """Return sorted distinct phase numbers named by ROADMAP text."""
    phases: set[int] = set()
    for line in text.splitlines():
        match = ROADMAP_PHASE_RE.search(line)
        if match:
            num = match.group(1) or match.group(2)
            phases.add(int(num))
    return sorted(phases)


def _is_summary_name(name: str) -> bool:
    upper = name.upper()
    return upper == "SUMMARY.MD" or upper.endswith("-SUMMARY.MD")


def _has_summary(phase_dir: Path) -> bool:
    try:
        children = list(phase_dir.iterdir())
    except OSError:
        return False
    return any(
        child.is_file() and _is_summary_name(child.name) for child in children
    )


def _planning_dir(root: Path) -> Path:
    return root if root.name == ".planning" else root / ".planning"


def check_milestone(root: Path) -> dict[str, Any]:
    """Check milestone readiness under ``root``.

    Raises ValueError when ROADMAP.md is missing/unreadable or names
    no phases (malformed input; the CLI maps that to exit 2).
    """
    planning = _planning_dir(Path(root))
    roadmap = planning / "ROADMAP.md"
    try:
        text = roadmap.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(
            f"cannot read ROADMAP.md at '{roadmap.as_posix()}': {exc}"
        ) from exc
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"ROADMAP.md at '{roadmap.as_posix()}' is not valid "
            f"UTF-8: {exc}"
        ) from exc

    nums = parse_roadmap_phases(text)
    if not nums:
        raise ValueError(
            f"ROADMAP.md at '{roadmap.as_posix()}' names no phases"
        )

    blockers: list[str] = []
    if not (planning / "STATE.md").is_file():
        blockers.append("missing .planning/STATE.md")

    dirs_by_num: dict[int, list[Path]] = {}
    phases_dir = planning / "phases"
    unreadable = False
    entries: list[Path] = []
    if phases_dir.is_dir():
        try:
            entries = list(phases_dir.iterdir())
        except OSError:
            unreadable = True
    if unreadable:
        blockers.append("unreadable .planning/phases/ directory")
    for entry in sorted(entries, key=lambda p: p.name):
        if not entry.is_dir():
            continue
        match = PHASE_DIR_RE.match(entry.name)
        if match:
            dirs_by_num.setdefault(int(match.group(1)), []).append(entry)

    phases: list[dict[str, Any]] = []
    for num in nums:
        dirs = dirs_by_num.get(num, [])
        if not dirs:
            status = "missing_dir"
            missing = ["phase_dir", "SUMMARY.md"]
            blockers.append(f"phase {num}: missing phase directory")
        elif any(_has_summary(d) for d in dirs):
            status = "complete"
            missing = []
        else:
            status = "missing_summary"
            missing = ["SUMMARY.md"]
            blockers.append(f"phase {num}: missing SUMMARY.md")
        phases.append(
            {"missing_artifacts": missing, "num": num, "status": status}
        )

    return {"blockers": blockers, "phases": phases, "ready": not blockers}


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


_COMPLETE_ROADMAP = (
    "# Roadmap\n\n### Phase 1: Alpha\n\n- [x] Phase 2: Beta\n"
)


def _complete_fixture(tmp: Path, name: str) -> Path:
    repo = tmp / name
    _write(repo, ".planning/ROADMAP.md", _COMPLETE_ROADMAP)
    _write(repo, ".planning/STATE.md", "# State\n")
    _write(repo, ".planning/phases/01-alpha/01-01-PLAN.md", "plan\n")
    _write(repo, ".planning/phases/01-alpha/01-01-SUMMARY.md", "done\n")
    _write(repo, ".planning/phases/02-beta/SUMMARY.md", "done\n")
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

        clean = _complete_fixture(tmp, "clean")
        result = check_milestone(clean)
        expect(result["ready"] is True, "clean: ready")
        expect(result["blockers"] == [], "clean: no blockers")
        expect(
            result["phases"] == [
                {"missing_artifacts": [], "num": 1, "status": "complete"},
                {"missing_artifacts": [], "num": 2, "status": "complete"},
            ],
            "clean: exact phases",
        )
        expect(
            check_milestone(clean) == result,
            "clean: deterministic on re-run",
        )
        expect(
            check_milestone(clean / ".planning") == result,
            "clean: .planning-as-root agrees",
        )

        # Incomplete: phase 2 directory without any SUMMARY artifact.
        dirty = _complete_fixture(tmp, "dirty")
        (dirty / ".planning/phases/02-beta/SUMMARY.md").unlink()
        dirty_result = check_milestone(dirty)
        expect(dirty_result["ready"] is False, "dirty: not ready")
        expect(
            dirty_result["blockers"] == ["phase 2: missing SUMMARY.md"],
            "dirty: exact blockers",
        )
        expect(
            dirty_result["phases"][1]
            == {
                "missing_artifacts": ["SUMMARY.md"],
                "num": 2,
                "status": "missing_summary",
            },
            "dirty: phase 2 missing_summary",
        )

        # Missing phase directory entirely.
        missing = _complete_fixture(tmp, "missing-dir")
        _write(
            missing, ".planning/ROADMAP.md",
            _COMPLETE_ROADMAP + "\n- [ ] Phase 3: Gamma\n",
        )
        missing_result = check_milestone(missing)
        expect(
            missing_result["phases"][2]
            == {
                "missing_artifacts": ["phase_dir", "SUMMARY.md"],
                "num": 3,
                "status": "missing_dir",
            },
            "missing-dir: phase 3 missing_dir",
        )
        expect(
            missing_result["blockers"]
            == ["phase 3: missing phase directory"],
            "missing-dir: exact blockers",
        )

        # Missing STATE.md blocks even when every phase is complete.
        no_state = _complete_fixture(tmp, "no-state")
        (no_state / ".planning/STATE.md").unlink()
        state_result = check_milestone(no_state)
        expect(
            state_result["ready"] is False
            and state_result["blockers"] == ["missing .planning/STATE.md"],
            "no-state: STATE blocker, not ready",
        )

        # Malformed: no ROADMAP.md, and a ROADMAP.md naming no phases.
        no_roadmap = tmp / "no-roadmap"
        _write(no_roadmap, ".planning/STATE.md", "# State\n")
        try:
            check_milestone(no_roadmap)
            expect(False, "no-roadmap: raises ValueError")
        except ValueError:
            expect(True, "no-roadmap: raises ValueError")

        empty = _complete_fixture(tmp, "empty-roadmap")
        _write(empty, ".planning/ROADMAP.md", "# Roadmap\n\nno phases\n")
        try:
            check_milestone(empty)
            expect(False, "empty-roadmap: raises ValueError")
        except ValueError:
            expect(True, "empty-roadmap: raises ValueError")

        # CLI exits: ready 0, not-ready 1, usage/malformed 2.
        ok_proc = subprocess.run(
            [sys.executable, str(script), "--root", str(clean)],
            capture_output=True, text=True, check=False,
        )
        expect(ok_proc.returncode == 0, "cli-clean: exits 0")
        try:
            payload = json.loads(ok_proc.stdout)
            expect(
                payload["ready"] is True and payload["blockers"] == [],
                "cli-clean: JSON shape",
            )
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-clean: JSON shape")

        dirty_proc = subprocess.run(
            [sys.executable, str(script), "--root", str(dirty)],
            capture_output=True, text=True, check=False,
        )
        expect(dirty_proc.returncode == 1, "cli-dirty: exits 1")
        try:
            payload = json.loads(dirty_proc.stdout)
            expect(
                payload["ready"] is False
                and payload["blockers"] == ["phase 2: missing SUMMARY.md"],
                "cli-dirty: JSON blockers on stdout",
            )
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-dirty: JSON blockers on stdout")

        for label, argv in (
            ("cli-no-root-arg", []),
            ("cli-missing-root", ["--root", str(tmp / "no-such-dir")]),
            ("cli-no-roadmap", ["--root", str(no_roadmap)]),
            ("cli-empty-roadmap", ["--root", str(empty)]),
        ):
            proc = subprocess.run(
                [sys.executable, str(script), *argv],
                capture_output=True, text=True, check=False,
            )
            expect(
                proc.returncode == 2 and proc.stdout == "",
                f"{label}: exits 2, error on stderr only",
            )

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only milestone-close readiness check; prints "
        "sorted JSON {phases, ready, blockers} to stdout. Output is "
        "always JSON.",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog="Non-interactive by default and read-only: the check "
        "writes nothing, never archives or tags, and is idempotent. "
        "Exit codes: 0 = ready (all phases complete with SUMMARY "
        "artifacts), 1 = not ready (blockers listed), "
        "2 = usage/malformed input. --self-test exits 0 on pass, "
        "1 on failure.\n"
        "Examples:\n"
        "  milestone_close_check.py --root .\n"
        "  milestone_close_check.py --root /path/to/repo",
    )
    parser.add_argument(
        "--root", default=None, metavar="DIR",
        help="repository root containing .planning/ (or the .planning "
        "directory itself); required",
    )
    parser.add_argument(
        "--self-test", action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    if not args.root:
        parser.error("--root is required")
    root = Path(args.root)
    if not root.is_dir():
        print(
            json.dumps(
                {"error": f"root '{args.root}' does not exist or is "
                          "not a directory"}
            ),
            file=sys.stderr,
        )
        return 2

    try:
        result = check_milestone(root)
    except ValueError as exc:
        print(
            json.dumps({"error": str(exc)}, sort_keys=True),
            file=sys.stderr,
        )
        return 2

    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
