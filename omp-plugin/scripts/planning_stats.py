#!/usr/bin/env python3
"""Read-only statistics for a ``.planning/`` tree (v6 planning-stats).

Mirrors the upstream gsd-stats skill as a host-independent,
stdlib-only script: it never shells out to git. Git metrics come
only from an optional --commits-file JSON fixture (a list of
commit-shaped objects, or a mapping with a commits list, or a
pre-aggregated commits count with first/last dates). Without that
file git is null.

Counts
------
phases: distinct phase numbers from ROADMAP.md phase headings and
  checklist lines; complete is the subset with a checked checklist
  entry; pending is total minus complete.
plans: PLAN artifacts (files whose stem tokens include PLAN) in
  numbered phase directories; done counts plans whose SUMMARY
  partner file exists.
requirements: checkbox lines in REQUIREMENTS.md (total / checked);
  a missing file counts zero and is not a finding.
timeline: earliest and latest UTC dates over files under the
  planning tree, or null when the tree holds no files.

Findings (exit 1): missing ROADMAP.md, missing STATE.md, a ROADMAP
phase with no phase directory, a phase directory with no ROADMAP
entry. Unchecked phases and unfinished plans are progress, not
findings.

Exit codes
----------
0 -- counts emitted, no findings (or a passing --self-test).
1 -- findings listed (or a failing --self-test).
2 -- usage error (argparse, missing --root, nonexistent root) or an
unreadable/malformed --commits-file. Errors go to stderr as JSON.

Read-only: the script writes nothing outside --self-test temp dirs.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROADMAP_PHASE_RE = re.compile(
    r"^\s{0,3}#{1,6}\s+Phase\s+(\d+)\b"
    r"|^\s*[-*+]\s*(?:\[[ xX]\]\s*)?Phase\s+(\d+)\b"
)
CHECKLIST_RE = re.compile(r"^\s*[-*+]\s*\[([ xX])\]\s*Phase\s+(\d+)\b")
CHECKBOX_RE = re.compile(r"^\s*[-*+]\s*\[([ xX])\]", re.MULTILINE)
PHASE_DIR_RE = re.compile(r"^(\d+)(?:[-_].*)?$")
DATE_KEYS = ("date", "datetime", "committed_at", "commit_date", "timestamp", "time")

CODES = (
    "missing_roadmap",
    "missing_state",
    "roadmap_phase_without_dir",
    "phase_dir_without_roadmap_entry",
)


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


def parse_roadmap_phases(text):
    """Return distinct phase numbers named by ROADMAP text."""
    return parse_roadmap(text)[0]


def count_requirements(text):
    """Return (total, checked) checkbox counts for REQUIREMENTS text."""
    marks = CHECKBOX_RE.findall(text)
    return len(marks), sum(1 for m in marks if m in "xX")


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


def _rel(planning, path):
    if path == planning:
        return ".planning"
    return ".planning/" + path.relative_to(planning).as_posix()


def _finding(code, path, detail):
    return {"code": code, "path": path, "detail": detail}


def _date_str(value):
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc).date().isoformat()
    return None


def _entry_date(entry):
    for key in DATE_KEYS:
        if key in entry:
            return _date_str(entry[key])
    return None


def parse_commits(raw):
    """Return the git object for a parsed commits-file payload.

    Raise ValueError on a malformed shape. Accepts a list of
    commit-shaped mappings or date strings, a mapping with a
    commits list, or a mapping with a pre-aggregated integer
    commits count plus first/last dates.
    """
    entries = None
    count = None
    first = None
    last = None
    if isinstance(raw, dict):
        inner = raw.get("commits")
        if isinstance(inner, list):
            entries = inner
        elif isinstance(inner, int) and not isinstance(inner, bool):
            count = inner
            first = _date_str(raw.get("first") or raw.get("first_commit_date"))
            last = _date_str(raw.get("last") or raw.get("last_commit_date"))
        else:
            raise ValueError("commits mapping needs a commits list or count")
    elif isinstance(raw, list):
        entries = raw
    else:
        raise ValueError("commits file must be a list or a mapping")
    if entries is not None:
        dates = []
        for entry in entries:
            if isinstance(entry, str):
                dates.append(entry.strip())
            elif isinstance(entry, dict):
                found = _entry_date(entry)
                if found:
                    dates.append(found)
            else:
                raise ValueError("commit entries must be objects or strings")
        dates.sort()
        count = len(entries)
        first = dates[0] if dates else None
        last = dates[-1] if dates else None
    return {"commits": count, "first": first, "last": last}


def _timeline(planning):
    if not planning.is_dir():
        return None
    stamps = []
    try:
        for path in planning.rglob("*"):
            try:
                if path.is_file():
                    stamps.append(path.stat().st_mtime)
            except OSError:
                continue
    except OSError:
        return None
    if not stamps:
        return None
    return {
        "first": datetime.fromtimestamp(
            min(stamps), timezone.utc
        ).date().isoformat(),
        "last": datetime.fromtimestamp(
            max(stamps), timezone.utc
        ).date().isoformat(),
    }


def compute_stats(root, commits=None, has_commits: bool=False):
    """Return the planning-stats payload for one repo root.

    commits is the already-parsed JSON payload of --commits-file;
    has_commits distinguishes an absent file (git null) from a
    present one. Raise ValueError when the payload is malformed.
    """
    planning = _planning_dir(root)
    findings = []

    roadmap_text = _read_text(planning / "ROADMAP.md")
    if roadmap_text is None:
        findings.append(_finding(
            "missing_roadmap", _rel(planning, planning / "ROADMAP.md"),
            "ROADMAP.md is missing or unreadable",
        ))
        total_phases, complete_phases = set(), set()
    else:
        total_phases, complete_phases = parse_roadmap(roadmap_text)

    if _read_text(planning / "STATE.md") is None:
        findings.append(_finding(
            "missing_state", _rel(planning, planning / "STATE.md"),
            "STATE.md is missing or unreadable",
        ))

    phase_dirs = []
    phases_root = planning / "phases"
    if phases_root.is_dir():
        try:
            entries = sorted(phases_root.iterdir(), key=lambda p: p.name)
        except OSError:
            entries = []
        for entry in entries:
            match = PHASE_DIR_RE.match(entry.name)
            if match and entry.is_dir():
                phase_dirs.append((int(match.group(1)), entry))

    dir_numbers = {num for num, _dir in phase_dirs}
    for num in sorted(total_phases):
        if num not in dir_numbers:
            findings.append(_finding(
                "roadmap_phase_without_dir",
                _rel(planning, planning / "ROADMAP.md"),
                f"ROADMAP phase {num} has no phase directory",
            ))
    for num, phase_dir in phase_dirs:
        if num not in total_phases:
            findings.append(_finding(
                "phase_dir_without_roadmap_entry", _rel(planning, phase_dir),
                f"phase directory number {num} is absent from ROADMAP.md",
            ))

    plans_total = 0
    plans_done = 0
    for _num, phase_dir in phase_dirs:
        for plan in _plan_files(phase_dir):
            plans_total += 1
            if _summary_partner(plan).is_file():
                plans_done += 1

    req_text = _read_text(planning / "REQUIREMENTS.md")
    req_total, req_checked = count_requirements(req_text) if req_text else (0, 0)

    findings.sort(key=lambda f: (f["code"], f["path"], f["detail"]))
    return {
        "findings": findings,
        "git": parse_commits(commits) if has_commits else None,
        "phases": {
            "total": len(total_phases),
            "complete": len(complete_phases),
            "pending": len(total_phases) - len(complete_phases),
        },
        "plans": {"total": plans_total, "done": plans_done},
        "requirements": {"total": req_total, "checked": req_checked},
        "timeline": _timeline(planning),
    }


def _write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _fixture(tmp, name, clean: bool=True):
    repo = tmp / name
    _write(repo, ".planning/ROADMAP.md",
           "# Roadmap\n\n- [x] Phase 1: Alpha\n- [ ] Phase 2: Beta\n\n"
           "### Phase 1: Alpha\n\n### Phase 2: Beta\n")
    if clean:
        _write(repo, ".planning/STATE.md", "# State\n")
    _write(repo, ".planning/REQUIREMENTS.md",
           "- [x] Req one\n- [ ] Req two\n- [x] Req three\n")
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
        commits = [
            {"sha": "aaa", "date": "2026-01-01", "subject": "first"},
            {"sha": "bbb", "date": "2026-01-03", "subject": "last"},
        ]
        result = compute_stats(clean, commits, has_commits=True)
        expect(result["findings"] == [], "clean: no findings")
        expect(result["phases"] == {"total": 2, "complete": 1, "pending": 1},
               "clean: phase counts")
        expect(result["plans"] == {"total": 2, "done": 1}, "clean: plan counts")
        expect(result["requirements"] == {"total": 3, "checked": 2},
               "clean: requirement counts")
        expect(result["git"] == {"commits": 2, "first": "2026-01-01",
                                 "last": "2026-01-03"}, "clean: git span")
        expect(compute_stats(clean)["git"] is None, "clean: git null absent file")
        timeline = result["timeline"] or {}
        expect(bool(timeline)
               and timeline.get("first") is not None
               and not timeline.get("first", "z") > timeline.get("last", ""),
               "clean: timeline present")
        expect(compute_stats(clean, commits, True) == result,
               "clean: deterministic on re-run")

        dirty = _fixture(tmp, "dirty", clean=False)
        dirty_codes = {f["code"] for f in compute_stats(dirty)["findings"]}
        expect("missing_state" in dirty_codes, "dirty: missing_state fires")

        def run_cli(*args):
            return subprocess.run([sys.executable, str(script), *args],
                                  capture_output=True, text=True, check=False)

        commits_file = tmp / "commits.json"
        commits_file.write_text(json.dumps(commits), encoding="utf-8")
        ok = run_cli("--root", str(clean), "--commits-file", str(commits_file))
        expect(ok.returncode == 0, "cli-clean: exits 0")
        try:
            payload = json.loads(ok.stdout)
            expect(payload["git"]["commits"] == 2
                   and payload["findings"] == [], "cli-clean: JSON shape")
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-clean: JSON shape")
        expect(run_cli("--root", str(dirty)).returncode == 1,
               "cli-dirty: exits 1")
        expect(run_cli("--root", str(tmp / "nope")).returncode == 2,
               "cli-missing-root: exits 2")
        expect(run_cli().returncode == 2, "cli-no-root: exits 2")
        bad = tmp / "bad.json"
        bad.write_text("not json\n", encoding="utf-8")
        expect(run_cli("--root", str(clean), "--commits-file", str(bad)).returncode == 2,
               "cli-malformed-commits: exits 2")
    return 1 if failures else 0


def _usage_error(message) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return 2


def main(argv=None):
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only statistics for a .planning/ tree; "
        "prints JSON counts to stdout.",
        epilog="Exit codes: 0 = counts emitted, 1 = findings, "
        "2 = usage error or malformed --commits-file. "
        "--self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument("--root", default=None,
                        help="repo root containing .planning/ (required)")
    parser.add_argument("--commits-file", default=None,
                        help="optional JSON file with commit-shaped "
                        "entries; git span is null when absent")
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

    commits = None
    if args.commits_file:
        try:
            commits = json.loads(
                Path(args.commits_file).read_text(encoding="utf-8")
            )
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            return _usage_error(f"cannot read commits file: {exc}")
    try:
        result = compute_stats(root, commits, has_commits=bool(args.commits_file))
    except ValueError as exc:
        return _usage_error(f"malformed commits file: {exc}")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
