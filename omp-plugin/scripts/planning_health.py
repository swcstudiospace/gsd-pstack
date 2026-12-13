#!/usr/bin/env python3
"""Read-only health check for a ``.planning/`` tree (E-G1 planning-health).

Inputs and checks
-----------------
The input is a ``.planning/`` tree under a repository root (or an explicit
planning directory).  An explicit planning directory (``--planning``) is
the planning directory itself, whatever its basename (e.g. ``myplan/``):
``ROADMAP.md``, ``STATE.md`` and ``phases/`` are looked up directly inside
it, never under an appended ``.planning/``.  Its parent is the base issue
paths are relative to and the containment root for STATE references
(below).  The script cross-checks three views of the same
record and reports every disagreement as one issue:

* ``ROADMAP.md`` phase entries -- ``### Phase N: ...`` headings and
  ``- [x] Phase N: ...`` checklist/bullet lines (distinct numbers win).
* Phase directories under ``.planning/phases/`` -- subdirectories whose
  name starts with a number (``01-repo-foundation``, ``12-v4-...``).
  Non-numeric entries are ignored.
* ``.planning/...`` references in ``STATE.md`` -- bare or backticked
  ``.planning/...`` path tokens (glob/placeholder tokens are skipped;
  other path-like prose is ignored so ordinary STATE text cannot false
  positive).  The leading ``.planning/`` segment denotes the planning
  directory itself, whatever its actual basename, so a reference is
  resolved against the planning directory (replacing the leading
  ``.planning/``), then normalised with ``Path.resolve()``.  A
  referenced path that does not exist, or whose resolved path escapes
  the repo root (the planning directory's parent -- e.g. via ``..``
  segments), is a dangling reference, even if a file exists at the
  escaped location outside the repo.

Issue codes (closed set)
------------------------
``roadmap_phase_without_dir``
    ROADMAP names a phase number with no matching numbered phase dir.
``phase_dir_without_roadmap_entry``
    A numbered phase dir whose number is absent from ROADMAP.
``missing_state_ref``
    STATE.md references a ``.planning/...`` path that does not exist
    under the repo root, or whose resolved path escapes the repo root
    (also emitted, once, when STATE.md itself is missing).  ``detail``
    names the reference as written in STATE.md.
``orphan_artifact``
    A loose file directly under ``.planning/phases/``, or a file inside
    a numbered phase dir whose leading number belongs to a different
    phase (e.g. ``02-01-PLAN.md`` inside the phase-1 dir).
``unreadable_dir``
    A directory that must be listed (``phases/`` or a numbered phase
    dir) cannot be read (``OSError`` on ``iterdir()``), or an existing
    ``STATE.md`` cannot be read (``OSError`` on ``read_text()``);
    ``detail`` is the OS error string. Reported as an issue instead
    of crashing or silently skipping the STATE-reference checks.
``unparseable_roadmap``
    ROADMAP.md is missing, unreadable, or yields no phase entries.
    When this fires, the ROADMAP<->phase-dir cross-checks are skipped
    (an empty parse cannot be trusted as "zero phases").
``phases_not_a_directory``
    The ``phases`` entry exists (regular file, symlink to a file, or
    broken symlink) but is not a directory, so no phase dirs can be
    found under it.  The ROADMAP-phase cross-checks are skipped.
    A broken symlink fails ``Path.exists()``, so that case is
    reported against the planning directory (which exists) with the
    symlink target named in ``detail`` (F-7).
``duplicate_phase_number``
    Two or more numbered phase dirs share one phase number
    (e.g. ``01-alpha/`` and ``01-beta/``); one issue per
    duplicated number, naming the number and the dirs.

Output and paths
----------------
JSON on stdout: ``{root, issues: [{code, path, detail}], summary:
{phase_dirs, roadmap_phases, dangling_refs}}`` with issues sorted by
``(code, path, detail)`` -- deterministic, no timestamps.  ``root`` is
the planning directory as passed/resolved (``<root>/.planning``).
Every issue ``path`` is repo-relative and exists on disk: it points at
the existing evidence file (ROADMAP.md, STATE.md, the phase dir, or the
planning dir), and the missing/expected target is named in ``detail``.

``summary.dangling_refs`` is the number of ``missing_state_ref`` issues.

Exit codes
----------
0 -- no issues (or a passing ``--self-test``).
1 -- issues found (or a failing ``--self-test``).
2 -- usage error (argparse) or unreadable explicit input path.

Read-only: the script writes nothing.  ``--repair`` is out of scope.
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
PHASE_DIR_RE = re.compile(r"^(\d+)(?:[-_].*)?$")
ARTIFACT_NUM_RE = re.compile(r"^(\d+)(?:[-_.].*)?$")
# ``>`` terminates a token so an angle-bracket link destination such as
# ``<.planning/ROADMAP.md>`` captures cleanly (the leading ``<`` is a
# delimiter before the match, never part of it). ``<`` is deliberately
# *not* excluded: a ``<`` mid-path marks a placeholder token, which
# ``parse_state_refs`` still skips (F-12). ``:`` and ``#`` also
# terminate a token (F-6), so line-suffixed refs such as
# ``.planning/ROADMAP.md:12`` and anchored refs such as
# ``.planning/ROADMAP.md#section`` capture as the bare path.
STATE_REF_RE = re.compile(r"\.planning/[^\s\"'`\)\]\},;>:#]+")

CODES = (
    "roadmap_phase_without_dir",
    "phase_dir_without_roadmap_entry",
    "missing_state_ref",
    "orphan_artifact",
    "unreadable_dir",
    "unparseable_roadmap",
    "phases_not_a_directory",
    "duplicate_phase_number",
)


def parse_roadmap_phases(text: str) -> set[int]:
    """Return distinct phase numbers named by ROADMAP headings/checklists."""
    phases: set[int] = set()
    for line in text.splitlines():
        match = ROADMAP_PHASE_RE.search(line)
        if match:
            num = match.group(1) or match.group(2)
            phases.add(int(num))
    return phases


def parse_state_refs(text: str) -> list[str]:
    """Return sorted unique ``.planning/...`` refs in STATE text.

    Glob/placeholder tokens (containing ``*`` or a mid-path ``<``) are
    skipped and trailing punctuation (``.``, ``,``, ``;``, ``:``, ``>``,
    ``!``, ``?`` and ``/``) is stripped, so angle-bracket destinations
    such as ``<.planning/ROADMAP.md>`` yield ``.planning/ROADMAP.md``.
    ``:``/``#`` terminate the token in ``STATE_REF_RE`` (F-6), so a
    ``:<line>`` or ``#anchor`` suffix never becomes part of the ref.
    """
    refs: set[str] = set()
    for match in STATE_REF_RE.finditer(text):
        ref = match.group(0).rstrip(".,;:>!?/")
        if not ref or "*" in ref or "<" in ref:
            continue
        refs.add(ref)
    return sorted(refs)


def _rel(path: Path, base: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return path.as_posix()


def _issue(code: str, path: str, detail: str) -> dict:
    return {"code": code, "path": path, "detail": detail}


def check_planning_dir(planning: Path) -> dict:
    """Check one planning directory, whatever its basename.

    ``planning`` itself holds ROADMAP.md/STATE.md/phases/ (never an
    appended ``.planning``); ``planning.parent`` is the base that
    issue paths are relative to and the containment root for STATE
    refs, whose leading ``.planning/`` denotes ``planning`` itself.
    """
    base = planning.parent if str(planning.parent) else Path(".")
    if str(base) == "":
        base = Path(".")
    issues: list[dict] = []

    roadmap = planning / "ROADMAP.md"
    state = planning / "STATE.md"
    phases_dir = planning / "phases"

    if not planning.is_dir():
        issues.append(
            _issue(
                "unparseable_roadmap",
                ".",
                f"planning directory '{planning.as_posix()}' does not exist",
            )
        )
        return {
            "root": planning.as_posix(),
            "issues": issues,
            "summary": {"phase_dirs": 0, "roadmap_phases": 0, "dangling_refs": 0},
        }

    planning_rel = _rel(planning, base)

    # --- ROADMAP -------------------------------------------------------
    roadmap_phases: set[int] = set()
    roadmap_unparseable = False
    if not roadmap.is_file():
        roadmap_unparseable = True
        issues.append(
            _issue(
                "unparseable_roadmap",
                planning_rel,
                "ROADMAP.md is missing under the planning directory",
            )
        )
    else:
        try:
            roadmap_text = roadmap.read_text(encoding="utf-8", errors="strict")
        except (OSError, UnicodeDecodeError) as exc:
            roadmap_unparseable = True
            issues.append(
                _issue(
                    "unparseable_roadmap",
                    _rel(roadmap, base),
                    f"ROADMAP.md cannot be read as UTF-8: {exc}",
                )
            )
        else:
            roadmap_phases = parse_roadmap_phases(roadmap_text)
            if not roadmap_phases:
                roadmap_unparseable = True
                issues.append(
                    _issue(
                        "unparseable_roadmap",
                        _rel(roadmap, base),
                        "ROADMAP.md yields no phase entries "
                        "(expected 'Phase N:' headings or checklist lines)",
                    )
                )

    # --- Phase directories ---------------------------------------------
    phase_dirs: list[tuple[int, Path]] = []  # (number, dir path)
    phases_entries: list[Path] | None = None
    phases_unreadable = False
    if phases_dir.is_dir():
        try:
            phases_entries = sorted(
                phases_dir.iterdir(), key=lambda p: p.name
            )
        except OSError as exc:
            phases_unreadable = True
            issues.append(
                _issue(
                    "unreadable_dir",
                    _rel(phases_dir, base),
                    exc.strerror or str(exc),
                )
            )
        else:
            for entry in phases_entries:
                if not entry.is_dir():
                    continue
                match = PHASE_DIR_RE.match(entry.name)
                if match:
                    phase_dirs.append((int(match.group(1)), entry))
    elif phases_dir.exists() or phases_dir.is_symlink():
        phases_unreadable = True
        if phases_dir.is_symlink() and not phases_dir.exists():
            # F-7: a broken symlink fails Path.exists(), so reporting
            # '.planning/phases' would violate the invariant that
            # every reported path exists. Report against the planning
            # directory (which exists) and name the symlink target.
            try:
                target = phases_dir.readlink().as_posix()
            except OSError:
                target = "<unreadable target>"
            issues.append(
                _issue(
                    "phases_not_a_directory",
                    planning_rel,
                    "expected a directory but 'phases' -> "
                    f"'{target}' is a broken symlink",
                )
            )
        else:
            issues.append(
                _issue(
                    "phases_not_a_directory",
                    _rel(phases_dir, base),
                    "expected a directory but 'phases' exists and is "
                    "not a directory",
                )
            )
    phase_dir_numbers = {num for num, _ in phase_dirs}

    by_number: dict[int, list[str]] = {}
    for num, dir_path in phase_dirs:
        by_number.setdefault(num, []).append(dir_path.name)
    for num in sorted(by_number):
        names = sorted(by_number[num])
        if len(names) > 1:
            issues.append(
                _issue(
                    "duplicate_phase_number",
                    _rel(phases_dir, base),
                    f"phase number {num} is used by multiple "
                    f"phase directories: {', '.join(names)}",
                )
            )

    if not roadmap_unparseable and not phases_unreadable:
        for num in sorted(roadmap_phases):
            if num not in phase_dir_numbers:
                issues.append(
                    _issue(
                        "roadmap_phase_without_dir",
                        _rel(roadmap, base),
                        f"ROADMAP phase {num} has no matching directory "
                        f"under {planning_rel}/phases/",
                    )
                )
        for num, dir_path in phase_dirs:
            if num not in roadmap_phases:
                issues.append(
                    _issue(
                        "phase_dir_without_roadmap_entry",
                        _rel(dir_path, base),
                        f"phase directory '{dir_path.name}' (phase {num}) "
                        "has no entry in ROADMAP.md",
                    )
                )

    # --- Orphan artifacts ------------------------------------------------
    if phases_entries is not None:
        for entry in phases_entries:
            if entry.is_file():
                issues.append(
                    _issue(
                        "orphan_artifact",
                        _rel(entry, base),
                        "loose file directly under phases/ is not inside "
                        "a numbered phase directory",
                    )
                )
    for num, dir_path in phase_dirs:
        try:
            phase_entries = sorted(
                dir_path.iterdir(), key=lambda p: p.name
            )
        except OSError as exc:
            issues.append(
                _issue(
                    "unreadable_dir",
                    _rel(dir_path, base),
                    exc.strerror or str(exc),
                )
            )
            continue
        for entry in phase_entries:
            if not entry.is_file():
                continue
            match = ARTIFACT_NUM_RE.match(entry.name)
            if match and int(match.group(1)) != num:
                issues.append(
                    _issue(
                        "orphan_artifact",
                        _rel(entry, base),
                        f"artifact '{entry.name}' is numbered for phase "
                        f"{int(match.group(1))} but sits in phase dir "
                        f"'{dir_path.name}' (phase {num})",
                    )
                )

    # --- STATE references ------------------------------------------------
    dangling = 0
    if not state.is_file():
        dangling += 1
        issues.append(
            _issue(
                "missing_state_ref",
                planning_rel,
                "STATE.md is missing; state references cannot be verified",
            )
        )
    else:
        try:
            state_text = state.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            issues.append(
                _issue(
                    "unreadable_dir",
                    _rel(state, base),
                    exc.strerror or str(exc),
                )
            )
        else:
            base_resolved = base.resolve()
            for ref in parse_state_refs(state_text):
                remainder = (
                    ref[len(".planning/"):]
                    if ref.startswith(".planning/")
                    else ref
                )
                resolved = (planning / remainder).resolve()
                try:
                    resolved.relative_to(base_resolved)
                    contained = True
                except ValueError:
                    contained = False
                if not contained:
                    dangling += 1
                    issues.append(
                        _issue(
                            "missing_state_ref",
                            _rel(state, base),
                            f"STATE.md references '{ref}' which "
                            "escapes the repository root",
                        )
                    )
                elif not resolved.exists():
                    dangling += 1
                    issues.append(
                        _issue(
                            "missing_state_ref",
                            _rel(state, base),
                            f"STATE.md references '{ref}' which does not exist",
                        )
                    )

    issues.sort(key=lambda i: (i["code"], i["path"], i["detail"]))
    return {
        "root": planning.as_posix(),
        "issues": issues,
        "summary": {
            "phase_dirs": len(phase_dirs),
            "roadmap_phases": len(roadmap_phases),
            "dangling_refs": dangling,
        },
    }


def check_repo(repo_root: Path) -> dict:
    """Check ``<repo_root>/.planning`` (or ``repo_root`` itself if named so)."""
    planning = repo_root if repo_root.name == ".planning" else repo_root / ".planning"
    return check_planning_dir(planning)


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fixture(tmp: Path, name: str, roadmap: str, state: str, files: dict) -> Path:
    repo = tmp / name
    _write(repo, ".planning/ROADMAP.md", roadmap)
    _write(repo, ".planning/STATE.md", state)
    for rel, text in files.items():
        _write(repo, rel, text)
    return repo


_CLEAN_ROADMAP = "# Roadmap\n\n- [x] Phase 1: Alpha\n- [ ] Phase 2: Beta\n"
_CLEAN_STATE = "# State\n\n- `.planning/phases/01-alpha/`\n- `.planning/ROADMAP.md`\n"
_CLEAN_FILES = {
    ".planning/phases/01-alpha/01-01-PLAN.md": "plan\n",
    ".planning/phases/01-alpha/CONTEXT.md": "ctx\n",
    ".planning/phases/02-beta/02-01-PLAN.md": "plan\n",
}


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)

        clean = _fixture(tmp, "clean", _CLEAN_ROADMAP, _CLEAN_STATE, dict(_CLEAN_FILES))
        result = check_repo(clean)
        expect(result["issues"] == [], "clean: no issues")
        expect(
            result["summary"]
            == {"phase_dirs": 2, "roadmap_phases": 2, "dangling_refs": 0},
            "clean: summary counts",
        )
        expect(
            check_repo(clean) == result, "clean: deterministic on re-run"
        )

        cases: dict[str, tuple[Path, str]] = {}

        repo = _fixture(
            tmp, "no-dir", _CLEAN_ROADMAP, _CLEAN_STATE,
            {k: v for k, v in _CLEAN_FILES.items() if "02-beta" not in k},
        )
        cases["roadmap_phase_without_dir"] = (repo, "roadmap_phase_without_dir")

        repo = _fixture(
            tmp, "extra-dir", "# Roadmap\n\n- [x] Phase 1: Alpha\n",
            "# State\n", dict(_CLEAN_FILES),
        )
        cases["phase_dir_without_roadmap_entry"] = (
            repo, "phase_dir_without_roadmap_entry",
        )

        repo = _fixture(
            tmp, "dangling", _CLEAN_ROADMAP,
            "# State\n\n- `.planning/phases/99-ghost/`\n", dict(_CLEAN_FILES),
        )
        cases["missing_state_ref"] = (repo, "missing_state_ref")

        repo = _fixture(
            tmp, "orphan", _CLEAN_ROADMAP, _CLEAN_STATE,
            {**_CLEAN_FILES, ".planning/phases/stray.md": "stray\n"},
        )
        cases["orphan_artifact"] = (repo, "orphan_artifact")

        repo = _fixture(
            tmp, "unparseable", "# Roadmap\n\nno phases here\n", "# State\n",
            {".planning/phases/01-alpha/01-01-PLAN.md": "plan\n"},
        )
        cases["unparseable_roadmap"] = (repo, "unparseable_roadmap")

        for label, (repo, code) in sorted(cases.items()):
            res = check_repo(repo)
            codes = {i["code"] for i in res["issues"]}
            expect(code in codes, f"{label}: code fires")
            expect(
                all((repo / i["path"]).exists() for i in res["issues"]),
                f"{label}: every reported path exists",
            )

        ok_proc = subprocess.run(
            [sys.executable, str(script), "--root", str(clean)],
            capture_output=True, text=True, check=False,
        )
        expect(ok_proc.returncode == 0, "cli-clean: exits 0")
        try:
            payload = json.loads(ok_proc.stdout)
            expect(
                payload["summary"]["dangling_refs"] == 0
                and payload["issues"] == [],
                "cli-clean: JSON shape",
            )
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-clean: JSON shape")

        dirty = cases["missing_state_ref"][0]
        dirty_proc = subprocess.run(
            [sys.executable, str(script), "--root", str(dirty)],
            capture_output=True, text=True, check=False,
        )
        expect(dirty_proc.returncode == 1, "cli-dirty: exits 1")

    return 1 if failures else 0


def _resolve_planning(args: argparse.Namespace) -> Path:
    """``--planning`` is the planning dir itself (any basename);
    ``--root``/``--repo``/path are repo roots (``.planning`` under
    them, unless the root itself is named ``.planning``)."""
    if args.planning:
        return Path(args.planning)
    chosen = args.path or args.root or args.repo or "."
    path = Path(chosen)
    return path if path.name == ".planning" else path / ".planning"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only health check for a .planning/ tree; "
        "prints JSON {root, issues, summary} to stdout.",
        epilog="Exit codes: 0 = no issues, 1 = issues found, "
        "2 = usage error or unreadable explicit input path. "
        "--self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument(
        "path", nargs="?", default=None,
        help="repo root (or a .planning directory itself)",
    )
    parser.add_argument(
        "--root", default=None,
        help="repo root containing .planning/ (default: cwd)",
    )
    parser.add_argument(
        "--repo", default=None,
        help="alias for --root (memory_bridge.py convention)",
    )
    parser.add_argument(
        "--planning", default=None,
        help="explicit planning directory itself, any basename "
        "(overrides --root/--repo/path)",
    )
    parser.add_argument(
        "--self-test", action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    planning = _resolve_planning(args)
    explicit = bool(args.planning or args.path or args.root or args.repo)
    if explicit and not planning.is_dir():
        print(
            json.dumps(
                {"error": f"explicit planning directory "
                          f"'{planning.as_posix()}' does not exist or is "
                          "not a readable directory"}
            ),
            file=sys.stderr,
        )
        return 2
    result = check_planning_dir(planning)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["issues"] else 0


if __name__ == "__main__":
    sys.exit(main())
