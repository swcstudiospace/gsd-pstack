#!/usr/bin/env python3
"""Read-only merge-conflict scan (v6 merge-conflict-scan, row 15).

Mirrors the upstream fix-merge-conflicts skill's detection step as a
host-independent, stdlib-only script. Two legs feed one result:

* fixture leg (proven in CI, no git required): ``--porcelain-file``
  names a captured ``git status --porcelain`` (v1) fixture. Unmerged
  paths are the XY pairs DD, AU, UD, UA, DU, AA and UU.
* live leg (host-side): without ``--porcelain-file`` the script runs
  ``git status --porcelain`` itself under ``--root``. When that leg
  is absent -- git missing, ``--root`` not a git repository, git
  failing or timing out -- it is recorded honestly as unavailable
  (a JSON error on stderr mentioning "unavailable", exit 2); it
  never crashes with a traceback and never fakes a pass. The
  fixture leg above is the proven leg; the live leg is host-side.

Either way the working tree under ``--root`` (default ``.``) is
scanned for Git conflict markers: lines beginning with seven
less-than signs at column 0. ``.git`` directories (at any depth)
and symlinked directories/files are not descended/read; binary
files (containing a NUL byte) are skipped.

Output (sorted deterministic JSON on stdout)::

    {"conflict_markers": [{"line": int, "path": str}, ...],
     "counts": {"conflict_markers": int, "files_scanned": int,
                "live_leg": "fixture"|"ok", "unmerged": int},
     "unmerged": [str, ...]}

Exit codes: 0 = no unmerged paths and no markers, 1 = any unmerged
path or marker, 2 = usage error (missing/non-directory ``--root``),
unreadable/malformed porcelain fixture, or an unavailable live git
leg. Errors go to stderr as JSON; stdout stays empty on exit 2.
``--self-test`` builds tempfile fixtures (including the live-leg-
absent path, simulated by pointing ``--root`` at a non-repository)
and exits 0 iff every expectation holds. Read-only: the script
writes nothing outside ``--self-test`` temp dirs.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

LT = chr(60)
MARKER_RE = re.compile(r"^" + LT * 7 + r"(?!" + LT + r")(?:\s.*)?$")
UNMERGED_XY = {
    ("D", "D"), ("A", "U"), ("U", "D"), ("U", "A"),
    ("D", "U"), ("A", "A"), ("U", "U"),
}
GIT_TIMEOUT_S = 30


class LiveLegUnavailable(Exception):
    """The host-side live git leg could not produce porcelain output."""


def _printable(path: str) -> str:
    """A git or filesystem path for output: non-UTF-8 bytes as ``\\xNN``."""
    return path.encode("utf-8", "surrogateescape").decode(
        "utf-8", "backslashreplace")


def _unquote_path(raw: str) -> str:
    path = raw.strip()
    if len(path) >= 2 and path.startswith('"') and path.endswith('"'):
        path = path[1:-1]
    return path


def parse_porcelain(text: str) -> list[str]:
    """Return sorted unmerged paths from porcelain v1 text.

    Text containing NUL is ``--porcelain -z`` output: paths are verbatim
    and a rename or copy is followed by its original path.
    Blank lines are ignored. Any other line shorter than four
    characters, or whose third character is not a space, is
    malformed and raises ValueError.
    """
    unmerged = []
    nul = "\0" in text
    fields = iter(text.split("\0") if nul else text.splitlines())
    for line in fields:
        if not line.strip():
            continue
        if 4 > len(line) or line[2] != " ":
            raise ValueError("malformed porcelain line: %r" % line)
        xy = (line[0], line[1])
        if nul and ("R" in xy or "C" in xy):
            next(fields, None)
        if xy not in UNMERGED_XY and "U" not in xy:
            continue
        if nul:
            path = line[3:]
        else:
            path = _unquote_path(line[3:])
            if xy[0] in "RC" and " -> " in path:
                path = _unquote_path(path.rsplit(" -> ", 1)[-1])
        if path:
            unmerged.append(path)
    # Deduplicated before rendering: distinct byte names must stay distinct.
    return sorted(map(_printable, set(unmerged)))


def scan_markers(root: Path) -> tuple[list[dict[str, Any]], int]:
    """Return (markers, files_scanned) for the tree under root."""
    markers: list[dict[str, Any]] = []
    scanned = 0
    for dirpath, dirnames, filenames in os.walk(root):
        keep = []
        for name in sorted(dirnames):
            if name == ".git":
                continue
            full = Path(dirpath) / name
            if full.is_symlink():
                continue
            keep.append(name)
        dirnames[:] = keep
        for name in sorted(filenames):
            full = Path(dirpath) / name
            if full.is_symlink() or not full.is_file():
                continue
            try:
                data = full.read_bytes()
            except OSError:
                continue
            scanned += 1
            if b"\x00" in data:
                continue
            text = data.decode("utf-8", errors="ignore")
            rel = _printable(full.relative_to(root).as_posix())
            for number, line in enumerate(text.splitlines(), 1):
                if MARKER_RE.match(line):
                    markers.append({"line": number, "path": rel})
    markers.sort(key=lambda m: (m["path"], m["line"]))
    return markers, scanned


def live_porcelain(root: Path) -> str:
    """Return live ``git status --porcelain -z`` text for root.

    Raise LiveLegUnavailable whenever the host leg cannot run:
    git missing, non-zero exit (not a repository, dubious
    ownership, ...), or timeout. Never raises anything else.
    """
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "-z"],
            capture_output=True,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"},
            timeout=GIT_TIMEOUT_S, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LiveLegUnavailable(
            "live git leg unavailable: %s" % exc) from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).decode(
            "utf-8", "replace").strip()
        detail = detail.splitlines()[-1] if detail else "git failed"
        raise LiveLegUnavailable(
            "live git leg unavailable: %s" % detail)
    return proc.stdout.decode("utf-8", "surrogateescape")


def build_result(root: Path, unmerged: list[str], live_leg: str) -> dict[str, Any]:
    markers, scanned = scan_markers(root)
    return {
        "conflict_markers": markers,
        "counts": {
            "conflict_markers": len(markers),
            "files_scanned": scanned,
            "live_leg": live_leg,
            "unmerged": len(unmerged),
        },
        "unmerged": list(unmerged),
    }

def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _fixture(tmp: Path, name: str, seeded: bool=False) -> Path:
    repo = tmp / name
    _write(repo, "a.txt", "hello\n")
    if seeded:
        _write(repo, "src.py",
               "ok = 1\n" + LT * 7 + " HEAD\nx = 2\n")
    else:
        _write(repo, "src.py", "ok = 1\nx = 2\n")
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
        clean = _fixture(tmp, "clean")
        clean_porc = tmp / "clean.porc"
        clean_porc.write_text(" M a.txt\n?? src.py\n", encoding="utf-8")
        result = build_result(clean, parse_porcelain(
            clean_porc.read_text(encoding="utf-8")), "fixture")
        expect(result["unmerged"] == [], "clean: no unmerged")
        expect(result["conflict_markers"] == [], "clean: no markers")
        expect(result["counts"]["files_scanned"] == 2,
               "clean: files_scanned")
        expect(result["counts"]["live_leg"] == "fixture",
               "clean: live_leg fixture")

        seeded = _fixture(tmp, "seeded", seeded=True)
        seeded_porc = tmp / "seeded.porc"
        seeded_porc.write_text(
            "UU src.py\n M a.txt\n", encoding="utf-8")
        dirty = build_result(seeded, parse_porcelain(
            seeded_porc.read_text(encoding="utf-8")), "fixture")
        expect(dirty["unmerged"] == ["src.py"], "seeded: unmerged")
        expect(dirty["conflict_markers"] == [
            {"line": 2, "path": "src.py"}], "seeded: marker line")

        def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, str(script), *args],
                capture_output=True, text=True, check=False)

        ok = run_cli("--root", str(clean),
                     "--porcelain-file", str(clean_porc))
        expect(ok.returncode == 0, "cli-clean: exits 0")
        try:
            payload = json.loads(ok.stdout)
            expect(payload["unmerged"] == []
                   and payload["conflict_markers"] == []
                   and payload["counts"]["live_leg"] == "fixture",
                   "cli-clean: JSON shape")
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-clean: JSON shape")
        expect(ok.stdout == json.dumps(
            json.loads(ok.stdout), indent=2, sort_keys=True) + "\n",
            "cli-clean: sorted deterministic JSON")
        again = run_cli("--root", str(clean),
                        "--porcelain-file", str(clean_porc))
        expect(again.stdout == ok.stdout, "cli-clean: deterministic")

        bad = run_cli("--root", str(seeded),
                      "--porcelain-file", str(seeded_porc))
        expect(bad.returncode == 1, "cli-seeded: exits 1")
        try:
            payload = json.loads(bad.stdout)
            expect(payload["unmerged"] == ["src.py"]
                   and payload["conflict_markers"] == [
                       {"line": 2, "path": "src.py"}]
                   and payload["counts"] == {
                       "conflict_markers": 1, "files_scanned": 2,
                       "live_leg": "fixture", "unmerged": 1},
                   "cli-seeded: exact JSON")
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-seeded: exact JSON")

        notrepo = tmp / "notrepo"
        notrepo.mkdir()
        _write(notrepo, "a.txt", "hello\n")
        live = run_cli("--root", str(notrepo))
        expect(live.returncode == 2, "live-absent: exits 2")
        expect(live.stdout == "", "live-absent: stdout empty")
        expect("unavailable" in live.stderr.lower(),
               "live-absent: unavailable recorded")
        expect("Traceback" not in live.stderr,
               "live-absent: never crashes")

        malformed = tmp / "bad.porc"
        malformed.write_text("x\n", encoding="utf-8")
        expect(run_cli("--root", str(clean), "--porcelain-file",
                       str(malformed)).returncode == 2,
               "cli-malformed-porcelain: exits 2")
        expect(run_cli("--root", str(clean), "--porcelain-file",
                       str(tmp / "nope.porc")).returncode == 2,
               "cli-missing-porcelain: exits 2")
        expect(run_cli("--root", str(tmp / "nope")).returncode == 2,
               "cli-missing-root: exits 2")
        expect(run_cli("--root", str(tmp / "nope"), "--porcelain-file",
                       str(clean_porc)).returncode == 2,
               "cli-missing-root-fixture: exits 2")
    return 1 if failures else 0


def _usage_error(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True),
          file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only merge-conflict scan: unmerged paths "
        "(porcelain fixture or live git) plus conflict-marker scan "
        "of the working tree; prints JSON to stdout.",
        epilog="Exit codes: 0 = no unmerged paths and no markers, "
        "1 = unmerged paths or markers, 2 = usage error, malformed "
        "porcelain fixture, or unavailable live git leg. "
        "--self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument(
        "--root", default=None,
        help="working tree to scan (default: current directory)")
    parser.add_argument(
        "--porcelain-file", default=None,
        help="captured git status --porcelain fixture; when given, "
        "the host-side live git leg is not run (live_leg=fixture)")
    parser.add_argument(
        "--self-test", action="store_true",
        help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    root = Path(args.root) if args.root else Path(".")
    if args.root and not root.is_dir():
        return _usage_error(
            "root '%s' does not exist or is not a directory"
            % root.as_posix())
    if args.porcelain_file:
        try:
            text = Path(args.porcelain_file).read_text(
                encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return _usage_error(
                "cannot read porcelain file: %s" % exc)
        live_leg = "fixture"
    else:
        try:
            text = live_porcelain(root)
        except LiveLegUnavailable as exc:
            return _usage_error(str(exc))
        live_leg = "ok"
    try:
        unmerged = parse_porcelain(text)
    except ValueError as exc:
        return _usage_error("malformed porcelain input: %s" % exc)
    result = build_result(root, unmerged, live_leg)
    print(json.dumps(result, indent=2, sort_keys=True))
    if result["unmerged"] or result["conflict_markers"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())