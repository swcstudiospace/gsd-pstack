#!/usr/bin/env python3
"""Read-only progress report for a ``.planning/`` tree (v6 progress-report).

Mirrors the upstream gsd-progress skill situational-awareness leg
as a host-independent, stdlib-only script. It derives completed,
in-progress and next from ROADMAP.md phase entries (headings and
checklist lines), STATE.md phase headings and blocker sections,
and phase-artifact presence under phases/. It writes nothing and
never shells out.

Rules
-----
completed: ROADMAP phases with a checked checklist entry.
in_progress: unchecked ROADMAP phases that have PLAN artifacts in
  their phase directory, are named by a STATE.md phase heading, or
  whose plans all have SUMMARY partners (a stale ROADMAP entry).
next: the lowest-numbered incomplete phase, with action
  execute-plan (has PLAN artifacts not all summarized),
  complete-phase (all plans summarized but entry unchecked), or
  plan-phase (no PLAN artifacts); null when every phase is done.
blockers (exit 1): a missing STATE.md or ROADMAP.md, each bullet
  under a STATE.md heading containing "block" or "unresolved", a
  phase directory with no ROADMAP entry, a completed phase with no
  phase directory, and the stale entry described above.

Exit codes
----------
0 -- report emitted, no blockers (or a passing --self-test).
1 -- blockers present (or a failing --self-test).
2 -- usage error (argparse, missing --root, nonexistent root).
Errors go to stderr as JSON.

Read-only: the script writes nothing outside --self-test temp dirs.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROADMAP_PHASE_RE = re.compile(
    r"^\s{0,3}#{1,6}\s+Phase\s+(\d+)\b"
    r"|^\s*[-*+]\s*(?:\[[ xX]\]\s*)?Phase\s+(\d+)\b"
)
CHECKLIST_RE = re.compile(r"^\s*[-*+]\s*\[([ xX])\]\s*Phase\s+(\d+)\b")
STATE_PHASE_RE = re.compile(r"^\s{0,3}#{1,6}\s+Phase\s+(\d+)\b")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
BULLET_RE = re.compile(r"^\s*[-*+]\s+(?:\[[ xX]\]\s*)?(.*\S)\s*$")
PHASE_DIR_RE = re.compile(r"^(\d+)(?:[-_].*)?$")


def parse_roadmap(text):
    """Return (total, complete) phase-number sets from ROADMAP text."""
    total = set()
    complete = set()
    for line in text.splitlines():
        match = ROADMAP_PHASE_RE.search(line)
        if match:
            total.add(int(match.group(1) or match.group(2)))
        checked = CHECKLIST_RE.match(line)
        if checked:
            num = int(checked.group(2))
            total.add(num)
            if checked.group(1) in "xX":
                complete.add(num)
    return total, complete


def parse_state_phase_headings(text):
    """Return phase numbers named by STATE.md headings."""
    nums = set()
    for line in text.splitlines():
        match = STATE_PHASE_RE.match(line)
        if match:
            nums.add(int(match.group(1)))
    return nums


def parse_state_blocker_bullets(text):
    """Return bullet texts under blocker/unresolved STATE headings."""
    bullets = []
    level = None
    for line in text.splitlines():
        heading = HEADING_RE.match(line)
        if heading:
            depth = len(heading.group(1))
            title = heading.group(2).strip().lower()
            if level is not None and depth <= level:
                level = None
            if level is None and ("block" in title or "unresolved" in title):
                level = depth
            continue
        if level is not None:
            bullet = BULLET_RE.match(line)
            if bullet:
                bullets.append(bullet.group(1).strip())
    return bullets


def _stem_tokens(path):
    return set(re.split(r"[-_]", path.stem.upper()))


def _plan_files(phase_dir):
    if not phase_dir.is_dir():
        return []
    return [
        p for p in sorted(phase_dir.iterdir(), key=lambda p: p.name)
        if p.is_file() and p.suffix.lower() == ".md"
        and "PLAN" in _stem_tokens(p)
    ]


def _summary_partner(plan):
    return plan.with_name(
        re.sub(r"PLAN", "SUMMARY", plan.stem, flags=re.IGNORECASE)
        + plan.suffix
    )


def _read_text(path):
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _planning_dir(root):
    if root.name == ".planning":
        return root
    return root / ".planning"


def compute_report(root):
    """Return the progress-report payload for one repo root."""
    planning = _planning_dir(root)
    blockers = []

    roadmap_text = _read_text(planning / "ROADMAP.md")
    if roadmap_text is None:
        blockers.append("missing-roadmap: .planning/ROADMAP.md")
        total_phases, complete_phases = set(), set()
    else:
        total_phases, complete_phases = parse_roadmap(roadmap_text)

    state_text = _read_text(planning / "STATE.md")
    if state_text is None:
        blockers.append("missing-state: .planning/STATE.md")
        state_phases = set()
        state_bullets = []
    else:
        state_phases = parse_state_phase_headings(state_text)
        state_bullets = parse_state_blocker_bullets(state_text)
    blockers.extend(state_bullets)

    phase_dirs = []
    dirs = {}
    phases_root = planning / "phases"
    if phases_root.is_dir():
        try:
            entries = sorted(phases_root.iterdir(), key=lambda p: p.name)
        except OSError:
            entries = []
        for entry in entries:
            match = PHASE_DIR_RE.match(entry.name)
            if match and entry.is_dir():
                num = int(match.group(1))
                phase_dirs.append((num, entry))
                dirs.setdefault(num, entry)

    for num, phase_dir in phase_dirs:
        if num not in total_phases:
            blockers.append(
                "phase-dir-without-roadmap-entry: .planning/phases/"
                + phase_dir.name
            )
    for num in sorted(complete_phases):
        if num not in dirs:
            blockers.append(f"completed-phase-missing-dir: phase {num}")

    in_progress = []
    info = {}
    for num in sorted(total_phases):
        plans = _plan_files(dirs[num]) if num in dirs else []
        has_plan = bool(plans)
        all_summarized = has_plan and all(
            _summary_partner(p).is_file() for p in plans
        )
        info[num] = (has_plan, all_summarized)
        if num in complete_phases:
            continue
        if has_plan and all_summarized:
            blockers.append(
                f"stale-roadmap: phase {num} artifacts complete "
                "but ROADMAP entry is unchecked"
            )
            in_progress.append(num)
        elif has_plan or num in state_phases:
            in_progress.append(num)

    incomplete = sorted(total_phases - complete_phases)
    nxt = None
    if incomplete:
        num = incomplete[0]
        has_plan, all_summarized = info[num]
        if has_plan and all_summarized:
            action = "complete-phase"
        elif has_plan:
            action = "execute-plan"
        else:
            action = "plan-phase"
        nxt = {"phase": num, "action": action}

    return {
        "blockers": sorted(blockers),
        "completed": sorted(complete_phases),
        "in_progress": sorted(in_progress),
        "next": nxt,
    }


def _write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _fixture(tmp, name, with_state: bool=True):
    repo = tmp / name
    _write(repo, ".planning/ROADMAP.md",
           "# Roadmap\n\n- [x] Phase 1: Alpha\n- [ ] Phase 2: Beta\n\n"
           "### Phase 1: Alpha\n\n### Phase 2: Beta\n")
    if with_state:
        _write(repo, ".planning/STATE.md",
               "# State\n\n## Phase 2: Beta\n\nWorking on beta.\n")
    _write(repo, ".planning/phases/01-alpha/01-01-PLAN.md", "plan\n")
    _write(repo, ".planning/phases/01-alpha/01-01-SUMMARY.md", "summary\n")
    _write(repo, ".planning/phases/02-beta/02-01-PLAN.md", "plan\n")
    return repo


def _self_test():
    failures = []

    def expect(condition, label) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)
        clean = _fixture(tmp, "clean")
        result = compute_report(clean)
        expect(result["blockers"] == [], "clean: no blockers")
        expect(result["completed"] == [1], "clean: completed phases")
        expect(result["in_progress"] == [2], "clean: in-progress phases")
        expect(result["next"] == {"phase": 2, "action": "execute-plan"},
               "clean: next phase named")
        expect(compute_report(clean) == result, "clean: deterministic")

        dirty = _fixture(tmp, "dirty", with_state=False)
        dirty_blockers = compute_report(dirty)["blockers"]
        expect(any(b.startswith("missing-state:") for b in dirty_blockers),
               "dirty: missing-state blocker")

        blocked = _fixture(tmp, "blocked")
        _write(blocked, ".planning/STATE.md",
               "# State\n\n## Phase 2: Beta\n\n## Unresolved items\n\n"
               "- Waiting on vendor API key\n")
        expect("Waiting on vendor API key" in compute_report(blocked)["blockers"],
               "blocked: state bullet blocker")

        def run_cli(*args):
            return subprocess.run([sys.executable, str(script), *args],
                                  capture_output=True, text=True, check=False)

        ok = run_cli("--root", str(clean))
        expect(ok.returncode == 0, "cli-clean: exits 0")
        try:
            payload = json.loads(ok.stdout)
            expect(payload["next"] == {"phase": 2, "action": "execute-plan"}
                   and payload["blockers"] == [], "cli-clean: JSON shape")
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-clean: JSON shape")
        expect(run_cli("--root", str(dirty)).returncode == 1,
               "cli-dirty: exits 1")
        expect(run_cli("--root", str(tmp / "nope")).returncode == 2,
               "cli-missing-root: exits 2")
        expect(run_cli().returncode == 2, "cli-no-root: exits 2")
    return 1 if failures else 0


def _usage_error(message) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return 2


def main(argv=None):
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only progress report for a .planning/ tree; "
        "prints JSON to stdout.",
        epilog="Exit codes: 0 = report emitted, no blockers, "
        "1 = blockers present, 2 = usage error. "
        "--self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument("--root", default=None,
                        help="repo root containing .planning/ (required)")
    parser.add_argument("--self-test", action="store_true",
                        help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if not args.root:
        parser.error("--root is required")
    root = Path(args.root)
    if not root.is_dir():
        return _usage_error(
            f"root '{root.as_posix()}' does not exist or is not a directory"
        )
    result = compute_report(root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["blockers"] else 0


if __name__ == "__main__":
    sys.exit(main())
