#!/usr/bin/env python3
"""Read-only work digest over commit-shaped events (v6 work-digest).

Mirrors the upstream what-did-i-get-done skill as a host-independent,
stdlib-only script. The proven leg is --events-file: a JSON list of
commit-shaped objects ``{"sha", "date", "subject", "files": [...]}``
(or a mapping with an ``events``/``commits`` list). Without that
file the live ``git log`` leg runs behind the same shape against
--root (merge commits excluded, upstream-style); when git is absent
or --root is not a git repository the digest is honestly reported
as ``source: "unavailable"`` with a ``git_log_unavailable`` finding
(exit 1) -- never a faked pass. Tests/CI use the fixture leg.

Digest (sorted, deterministic)
------------------------------
completed: normalized events sorted by (date, sha, subject), each
  ``{"date", "files", "sha", "subject"}`` with files sorted-unique;
  duplicate shas keep the first occurrence.
changed_files: sorted union of every event's files.
by_day: ``{day: [subjects in completed order]}``.
findings: ``empty_range`` when no events fall in the range,
  ``git_log_unavailable`` when the live leg cannot run.

Exit codes
----------
0 -- digest emitted over a non-empty range (or passing --self-test).
1 -- findings listed (empty range / unavailable live leg), or a
     failing --self-test.
2 -- usage error (argparse, nonexistent --root) or an unreadable /
     malformed --events-file. Errors go to stderr as JSON.

Read-only: the script writes nothing outside --self-test temp dirs.
Fixture events are taken as the host supplied them (a host-side
``git log`` leg already excludes merges via --no-merges).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DATE_SHAPE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

CODES = (
    "empty_range",
    "git_log_unavailable",
)


def _finding(code: str, path: str, detail: str) -> dict[str, str]:
    return {"code": code, "path": path, "detail": detail}


def _day(value: object) -> str:
    """Return the YYYY-MM-DD day for an event date value.

    Accepts a date string, an ISO datetime string (the date part
    before a ``T``/space separator), or epoch seconds. Raises
    ValueError on anything else or on a non-existent calendar date.
    """
    if isinstance(value, bool):
        raise ValueError("date must be a string or epoch seconds")
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc).date().isoformat()
    if not isinstance(value, str):
        raise ValueError("date must be a string or epoch seconds")
    text = value.strip()
    day = text[:10]
    if not DATE_SHAPE_RE.match(day):
        raise ValueError(f"date {value!r} is not YYYY-MM-DD shaped")
    if len(text) > 10 and text[10] not in "T ":
        raise ValueError(f"date {value!r} is not YYYY-MM-DD shaped")
    datetime.strptime(day, "%Y-%m-%d")  # noqa: DTZ007  reject e.g. 2026-02-30; a date, no zone
    return day


def parse_events(raw: object) -> list[dict[str, Any]]:
    """Return normalized events for a parsed events-file payload.

    Each event must be an object with non-empty string ``sha`` and
    ``subject``, a parseable ``date``, and (when present) a ``files``
    list of strings. Raises ValueError on malformed input.
    """
    if isinstance(raw, dict):
        for key in ("events", "commits"):
            if key in raw:
                raw = raw[key]
                break
        else:
            raise ValueError(
                "events payload must be a list of events or a mapping "
                "with an 'events'/'commits' list"
            )
    if not isinstance(raw, list):
        raise ValueError("events payload must be a list of events")

    events: list[dict[str, Any]] = []
    seen_shas: set[str] = set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"event {index} is not an object")
        sha = item.get("sha")
        if not isinstance(sha, str) or not sha.strip():
            raise ValueError(f"event {index} is missing a sha")
        sha = sha.strip()
        subject = item.get("subject")
        if not isinstance(subject, str) or not subject.strip():
            raise ValueError(f"event {index} is missing a subject")
        try:
            day = _day(item.get("date"))
        except (TypeError, ValueError, OverflowError, OSError) as exc:
            raise ValueError(f"event {index} has a bad date: {exc}") from exc
        files = item.get("files", [])
        if not isinstance(files, list):
            raise ValueError(f"event {index} files must be a list")
        cleaned_files: list[str] = []
        for entry in files:
            if not isinstance(entry, str):
                raise ValueError(f"event {index} files must be strings")
            entry = entry.strip()
            while entry.startswith("./"):
                entry = entry[2:]
            if entry:
                cleaned_files.append(entry)
        if sha in seen_shas:
            continue
        seen_shas.add(sha)
        events.append({
            "date": day,
            "files": cleaned_files,
            "sha": sha,
            "subject": subject.strip(),
        })
    return events


def build_digest(events: list[dict[str, Any]], source: str) -> dict[str, Any]:
    """Return the digest payload for normalized events."""
    completed = [
        {
            "date": event["date"],
            "files": sorted(set(event["files"])),
            "sha": event["sha"],
            "subject": event["subject"],
        }
        for event in sorted(
            events, key=lambda e: (e["date"], e["sha"], e["subject"])
        )
    ]
    by_day: dict[str, list[str]] = {}
    for entry in completed:
        by_day.setdefault(entry["date"], []).append(entry["subject"])
    changed_files = sorted({
        path for entry in completed for path in entry["files"]
    })
    findings: list[dict[str, str]] = []
    if not completed:
        findings.append(_finding(
            "empty_range", "", "no events in range to digest"))
    return {
        "by_day": {day: by_day[day] for day in sorted(by_day)},
        "changed_files": changed_files,
        "completed": completed,
        "findings": findings,
        "source": source,
    }


def _git_events(root: Path) -> list[dict[str, Any]] | None:
    """Return normalized events from live ``git log``, or None.

    One ``git log --no-merges --name-only`` run; records are
    RS-separated ``sha<US>cs<US>subject`` headers followed by the
    files that commit touched. None means the leg is unavailable
    (no git executable, not a repository, git failure) -- the
    caller reports that honestly instead of faking a digest.
    """
    git = shutil.which("git")
    if git is None:
        return None
    try:
        proc = subprocess.run(
            [git, "-C", str(root), "log", "--no-merges",
             "--pretty=format:%x1e%H%x1f%cs%x1f%s", "--name-only"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=60, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    raw_events: list[dict[str, Any]] = []
    for record in proc.stdout.split("\x1e"):
        lines = [line for line in record.splitlines() if line.strip()]
        if not lines:
            continue
        fields = lines[0].split("\x1f")
        if len(fields) != 3:
            return None
        sha, day, subject = fields
        raw_events.append({
            "sha": sha,
            "date": day,
            "subject": subject,
            "files": lines[1:],
        })
    try:
        return parse_events(raw_events)
    except ValueError:
        return None


def _fixture(tmp: Path, name: str, events: object) -> Path:
    path = tmp / name
    path.write_text(json.dumps(events), encoding="utf-8")
    return path


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: object, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)
        events = [
            {"sha": "bbb", "date": "2026-01-02", "subject": "second",
             "files": ["src/b.py", "src/a.py", "src/b.py"]},
            {"sha": "aaa", "date": "2026-01-01T10:00:00Z",
             "subject": "first",
             "files": ["src/a.py", "README.md"]},
            {"sha": "aaa", "date": "2026-01-01", "subject": "duplicate",
             "files": ["ignored.py"]},
        ]
        normalized = parse_events(events)
        expect(len(normalized) == 2, "clean: duplicate sha dropped")
        digest = build_digest(normalized, "events-file")
        expected_completed = [
            {"date": "2026-01-01", "files": ["README.md", "src/a.py"],
             "sha": "aaa", "subject": "first"},
            {"date": "2026-01-02", "files": ["src/a.py", "src/b.py"],
             "sha": "bbb", "subject": "second"},
        ]
        expect(digest["completed"] == expected_completed,
               "clean: exact completed contents")
        expect(digest["by_day"] == {
            "2026-01-01": ["first"], "2026-01-02": ["second"]},
            "clean: exact by_day contents")
        expect(digest["changed_files"] == ["README.md", "src/a.py", "src/b.py"],
               "clean: exact changed_files")
        expect(digest["findings"] == [], "clean: no findings")
        expect(build_digest(normalized, "events-file") == digest,
               "clean: deterministic on re-run")

        empty = build_digest([], "events-file")
        expect([f["code"] for f in empty["findings"]] == ["empty_range"],
               "empty: empty_range finding")

        def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run([sys.executable, str(script), *args],
                                  capture_output=True, text=True, check=False)

        events_file = _fixture(tmp, "events.json", events)
        ok = run_cli("--events-file", str(events_file))
        expect(ok.returncode == 0, "cli-clean: exits 0")
        try:
            payload = json.loads(ok.stdout)
            expect(payload["completed"] == expected_completed
                   and payload["source"] == "events-file"
                   and payload["findings"] == [], "cli-clean: JSON shape")
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-clean: JSON shape")

        empty_file = _fixture(tmp, "empty.json", [])
        expect(run_cli("--events-file", str(empty_file)).returncode == 1,
               "cli-empty: exits 1")
        expect(run_cli("--root", str(tmp)).returncode == 1,
               "cli-unavailable: exits 1 outside a git repo")

        bad_date = _fixture(tmp, "baddate.json", [
            {"sha": "x", "date": "2026-02-30", "subject": "nope",
             "files": []}])
        expect(run_cli("--events-file", str(bad_date)).returncode == 2,
               "cli-bad-date: exits 2")
        no_sha = _fixture(tmp, "nosha.json", [
            {"date": "2026-01-01", "subject": "nope", "files": []}])
        expect(run_cli("--events-file", str(no_sha)).returncode == 2,
               "cli-missing-sha: exits 2")
        not_json = tmp / "notjson.json"
        not_json.write_text("not json\n", encoding="utf-8")
        expect(run_cli("--events-file", str(not_json)).returncode == 2,
               "cli-malformed-events: exits 2")
        expect(run_cli("--events-file", str(tmp / "nope.json")).returncode == 2,
               "cli-missing-events-file: exits 2")
        expect(run_cli("--root", str(tmp / "nope")).returncode == 2,
               "cli-missing-root: exits 2")
    return 1 if failures else 0


def _usage_error(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only work digest over commit-shaped events; "
        "prints sorted JSON to stdout.",
        epilog="Exit codes: 0 = digest over a non-empty range, "
        "1 = findings (empty range, or live git leg unavailable), "
        "2 = usage error or malformed --events-file. "
        "--self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument("--events-file", default=None,
                        help="JSON fixture of commit-shaped events "
                        "{sha,date,subject,files}; when absent the "
                        "live git log leg runs against --root")
    parser.add_argument("--root", default=None,
                        help="repo root for the live git log leg "
                        "(default: current directory)")
    parser.add_argument("--self-test", action="store_true",
                        help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    events: list[dict[str, Any]] | None
    root = Path(args.root) if args.root else Path(".")
    if args.root and not root.is_dir():
        return _usage_error(
            f"root '{root.as_posix()}' does not exist or is not a directory"
        )

    if args.events_file:
        try:
            raw = json.loads(
                Path(args.events_file).read_text(encoding="utf-8")
            )
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            return _usage_error(f"cannot read events file: {exc}")
        try:
            events = parse_events(raw)
        except ValueError as exc:
            return _usage_error(f"malformed events file: {exc}")
        result = build_digest(events, "events-file")
    else:
        events = _git_events(root)
        if events is None:
            result = build_digest([], "unavailable")
            result["findings"] = [_finding(
                "git_log_unavailable", root.as_posix(),
                "live git log leg unavailable: no git executable or "
                "root is not a git repository",
            )]
        else:
            result = build_digest(events, "git-log")

    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
