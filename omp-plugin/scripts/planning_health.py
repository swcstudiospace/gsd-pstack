#!/usr/bin/env python3
"""Read-only health check for a ``.planning/`` tree (E-G1 planning-health).

Inputs and checks
-----------------
The input is a ``.planning/`` tree under a repository root (or an explicit
planning directory).  An explicit planning directory (``--planning``) is
the planning directory itself, whatever its basename (e.g. ``myplan/``):
``ROADMAP.md``, ``STATE.md`` and ``phases/`` are looked up directly inside
it, never under an appended ``.planning/``.  Its parent is the base issue
paths are relative to.  The containment root for STATE references
(below) is the repo root in repo mode, and the planning directory
itself when the supplied root (positional/``--root``/``--repo``) or
an explicit ``--planning`` directory *is* the ``.planning``
directory (F-12/F-14; F-8 for ``--planning``).  The script
cross-checks three views of the same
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
  ``.planning/``), then normalised with ``Path.resolve()``.  A bare
  ``.planning`` -- what trailing-strip normalisation in
  ``parse_state_refs`` yields for ``.planning/``/``.planning/.`` --
  likewise denotes the planning directory itself (F-15).  A
  referenced path that does not exist, or whose resolved path escapes
  the containment root (the repo root in repo mode; the planning
  directory itself when the supplied root or an explicit
  ``--planning`` directory is the ``.planning`` directory itself --
  e.g. via ``..`` segments), is a dangling reference, even if a file
  exists at the escaped location outside the containment root.

Issue codes (closed set)
------------------------
``roadmap_phase_without_dir``
    ROADMAP names a phase number with no matching numbered phase dir.
``phase_dir_without_roadmap_entry``
    A numbered phase dir whose number is absent from ROADMAP.
``missing_state_ref``
    STATE.md references a ``.planning/...`` path that does not exist
    under the containment root, or whose resolved path escapes the
    containment root (also emitted, once, when STATE.md itself is
    missing).  ``detail`` names the reference as written in STATE.md.
``orphan_artifact``
    A loose file directly under ``.planning/phases/``, or a file inside
    a numbered phase dir whose leading number belongs to a different
    phase (e.g. ``02-01-PLAN.md`` inside the phase-1 dir).  A broken
    symlink directly under ``phases/`` or inside a phase dir is also
    an orphan artifact (F-9): neither ``is_file()`` nor ``is_dir()``,
    so it must not be silently ignored.  A broken symlink fails
    ``Path.exists()``, so it is reported against its parent directory
    (which exists) with the entry name and symlink target in
    ``detail`` (F-7 invariant).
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
``missing_phases_dir``
    The ``phases`` entry is entirely absent (no file, directory or
    symlink), reported when ROADMAP.md parses with at least one phase
    or is missing/unreadable (``unparseable_roadmap``) -- in either
    case an absent ``phases/`` cannot be a clean empty template, and
    the unparseable case would otherwise hide it behind the skipped
    cross-checks (F-10).  When ROADMAP.md is readable but yields zero
    phases, no ``missing_phases_dir`` issue fires (an empty template
    stays clean of this code).  Reported against the planning
    directory (which exists; the ``phases`` path does not, F-7) and
    the ROADMAP<->phase-dir cross-checks are skipped, as with
    ``phases_not_a_directory``.
``duplicate_phase_number``
    Two or more numbered phase dirs share one phase number
    (e.g. ``01-alpha/`` and ``01-beta/``); one issue per
    duplicated number, naming the number and the dirs.

Consolidation map (H5)
----------------------
A milestone may land several ROADMAP phases through per-phase PRs
while keeping a single owning phase directory (e.g. v5 phases
17--19 under the phase-16 dir).  ``run-ledger/consolidation-map.json``
under the planning directory records phase -> owning directory for
such phases; it is GENERATED by ``--write-consolidation-map`` from
the consolidation decisions in STATE.md (never hand-maintained;
regeneration is byte-identical while STATE is unchanged).  When the
map is present and a mapped phase's owning directory exists in the
tree being checked, that phase does not emit
``roadmap_phase_without_dir``.  A missing, malformed, or
dangling-target map suppresses nothing -- behaviour is exactly as
before the map existed (fail-closed suppression).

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
2 -- usage error (argparse), unreadable explicit input path, or a
``--write-consolidation-map`` generation failure (STATE anchor
missing, owning directory missing/duplicate, mapped phase absent
from ROADMAP).

Otherwise read-only: the sole write is the generated consolidation
map under ``--write-consolidation-map``.  ``--repair`` is out of scope.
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
    "missing_phases_dir",
    "duplicate_phase_number",
)

# --- Consolidation map (H5 checker_map) --------------------------------
# The mapping table below is STATE-cited data, not a free-hand parse:
# STATE never literally says "phase 18 lives in the phase-16 dir".
# What decisions 25--27 do record is (a) the per-phase PR evidence
# naming each consolidated phase, and (b) the owning programme's
# criteria source inside its single phase directory.  The generator
# therefore encodes the table as data, verifies every cited anchor
# and owner anchor is still present in STATE.md, and resolves the
# owning directory from the tree -- a stale anchor, a missing owner
# dir, or a duplicate owner number fails generation naming the
# phase and the defect instead of writing a rot-prone map.
# ``state_line`` is the STATE.md line at the P33 freeze, kept for
# human citation; verification is by anchor substring, so errata
# edits that shift lines do not churn the generated map.
# Rows: (phase, owning_phase, pr_or_None, STATE decision, state_line, anchor).
_CONSOLIDATION_TABLE = (
    (17, 16, 51, 25, 391, "PR #51 (phases 16+17)"),
    (18, 16, 52, 25, 393, "PR #52 (phase 18)"),
    (19, 16, 53, 25, 396, "(phase 19) merged"),
    (22, 21, 57, 26, 447, "(phase 22, wave 1)"),
    (23, 21, 58, 26, 453, "(phase 23, wave 2)"),
    (26, 25, None, 27, 495, "Phase 26 (capture + protocol freeze) is BLOCKED"),
    (27, 25, None, 27, 501, "must not guess around the freeze"),
    (28, 25, None, 27, 501, "must not guess around the freeze"),
)
_CONSOLIDATION_OWNER_ANCHORS = {
    16: "Criteria source: `.planning/phases/16-core-v5/REQUIREMENTS.md`",
    21: "`.planning/phases/21-core-v6-subcommands/REQUIREMENTS.md`",
    25: "`.planning/phases/25-muse-provider/CONTEXT.md`",
}
CONSOLIDATION_MAP_PARTS = ("run-ledger", "consolidation-map.json")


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


def consolidation_map_path(planning: Path) -> Path:
    """Path of the generated consolidation map under ``planning``."""
    return planning.joinpath(*CONSOLIDATION_MAP_PARTS)


def _consolidated_phase_numbers(
    planning: Path, phase_dirs: list[tuple[int, Path]]
) -> set[int]:
    """Effective mapped phases from the consolidation map, if any.

    A phase counts only when its map entry names an owning directory
    (or owning phase number) that exists among ``phase_dirs``; a
    missing/malformed map, or an entry pointing at a missing dir,
    suppresses nothing (fail-closed -- the caller then emits
    ``roadmap_phase_without_dir`` exactly as before H5).
    """
    path = consolidation_map_path(planning)
    if not path.is_file():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if not isinstance(data, dict) or not isinstance(data.get("phases"), dict):
        return set()
    dir_number_by_name = {dir_path.name: num for num, dir_path in phase_dirs}
    dir_numbers = {num for num, _ in phase_dirs}
    effective: set[int] = set()
    for key, value in data["phases"].items():
        try:
            phase = int(key)
        except (TypeError, ValueError):
            continue
        target_dir = None
        target_phase = None
        if isinstance(value, str):
            target_dir = value
        elif isinstance(value, int) and not isinstance(value, bool):
            target_phase = value
        elif isinstance(value, dict):
            target_dir = value.get("planning_dir") or value.get("dir")
            target_phase = (
                value.get("consolidated_into_phase")
                or value.get("consolidated_into")
                or value.get("owner_phase")
            )
        owner_ok = (
            isinstance(target_phase, int)
            and not isinstance(target_phase, bool)
            and target_phase in dir_numbers
        )
        if isinstance(target_dir, str):
            # A named dir must exist and agree with any owner phase
            # also named -- a stale half-entry suppresses nothing.
            name = Path(target_dir).name
            if name in dir_number_by_name and (
                not isinstance(target_phase, int)
                or isinstance(target_phase, bool)
                or dir_number_by_name[name] == target_phase
            ):
                effective.add(phase)
        elif owner_ok:
            effective.add(phase)
    return effective


def build_consolidation_map(planning: Path) -> dict[str, Any]:
    """Build the consolidation map for ``planning`` from STATE.md.

    Raises ``ValueError`` naming the phase and defect when a cited
    STATE anchor is absent, an owning directory is missing or
    duplicated, or a mapped phase no longer appears in ROADMAP.md.
    """
    state_path = planning / "STATE.md"
    roadmap_path = planning / "ROADMAP.md"
    phases_dir = planning / "phases"
    try:
        state_text = state_path.read_text(encoding="utf-8", errors="strict")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"STATE.md cannot be read: {exc}") from exc
    try:
        roadmap_text = roadmap_path.read_text(encoding="utf-8", errors="strict")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"ROADMAP.md cannot be read: {exc}") from exc
    if not phases_dir.is_dir():
        raise ValueError("phases directory is missing under the planning directory")
    roadmap_phases = parse_roadmap_phases(roadmap_text)
    by_number: dict[int, list[str]] = {}
    for entry in sorted(phases_dir.iterdir(), key=lambda p: p.name):
        if entry.is_dir():
            match = PHASE_DIR_RE.match(entry.name)
            if match:
                by_number.setdefault(int(match.group(1)), []).append(entry.name)
    for owner, anchor in sorted(_CONSOLIDATION_OWNER_ANCHORS.items()):
        if anchor not in state_text:
            raise ValueError(
                f"phase {owner} (owning programme): STATE owner anchor "
                f"not found: {anchor!r}"
            )
    phases: dict[str, dict[str, Any]] = {}
    for phase, owner, pr, decision, _line, anchor in _CONSOLIDATION_TABLE:
        if anchor not in state_text:
            raise ValueError(
                f"phase {phase}: STATE consolidation anchor not found "
                f"(decision {decision}): {anchor!r}"
            )
        if phase not in roadmap_phases:
            raise ValueError(
                f"phase {phase}: mapped phase absent from ROADMAP.md "
                f"(decision {decision})"
            )
        owners = sorted(by_number.get(owner, []))
        if not owners:
            raise ValueError(
                f"phase {phase}: owning phase {owner} directory missing "
                f"under phases/ (decision {decision})"
            )
        if len(owners) > 1:
            raise ValueError(
                f"phase {phase}: owning phase {owner} directory is "
                f"duplicate: {', '.join(owners)} (decision {decision})"
            )
        phases[str(phase)] = {
            "anchor": anchor,
            "consolidated_into_phase": owner,
            "decision": decision,
            "planning_dir": owners[0],
            "pr": pr,
        }
    return {
        "phases": phases,
        "source": (
            "Generated by planning_health.py --write-consolidation-map "
            "from STATE.md consolidation decisions 25-27; do not hand-edit."
        ),
        "version": 1,
    }


def write_consolidation_map(planning: Path) -> tuple[Path, dict[str, Any]]:
    """Generate and write the consolidation map; return (path, data).

    Serialisation is sorted-key JSON with a trailing newline, so
    regeneration over an unchanged STATE.md is byte-identical.
    """
    data = build_consolidation_map(planning)
    path = consolidation_map_path(planning)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return path, data


def _rel(path: Path, base: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return path.as_posix()


def _issue(code: str, path: str, detail: str) -> dict[str, Any]:
    return {"code": code, "path": path, "detail": detail}


def _symlink_target(path: Path) -> str:
    try:
        return path.readlink().as_posix()
    except OSError:
        return "<unreadable target>"


def check_planning_dir(planning: Path, containment_root: Path | None = None) -> dict[str, Any]:
    """Check one planning directory, whatever its basename.

    ``planning`` itself holds ROADMAP.md/STATE.md/phases/ (never an
    appended ``.planning``); ``planning.parent`` is the base that
    issue paths are relative to.  STATE refs (leading ``.planning/``
    denotes ``planning`` itself) must stay inside the containment
    root: ``planning.parent`` when the basename is ``.planning``
    (repo mode -- the parent is the repo root), ``planning`` itself
    for any other basename, and ``planning`` itself whenever an
    explicit ``--planning`` directory is passed via
    ``containment_root`` (F-8), so a nested explicit
    ``<base>/subdir/.planning`` cannot escape into parent-wide paths.
    """
    base = planning.parent if str(planning.parent) else Path(".")
    if str(base) == "":
        base = Path(".")
    issues: list[dict[str, Any]] = []

    roadmap = planning / "ROADMAP.md"
    state = planning / "STATE.md"
    phases_dir = planning / "phases"
    if containment_root is None:
        containment_root = (
            planning.parent if planning.name == ".planning" else planning
        )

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
    roadmap_readable = False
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
            roadmap_readable = True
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
            target = _symlink_target(phases_dir)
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
    else:
        # F-10: 'phases' is entirely absent (no file/dir/symlink).
        # Fire when ROADMAP names >=1 phase, or when ROADMAP is
        # missing/unreadable (not readable at all) -- the latter was
        # previously hidden by the suppressed cross-checks.  A
        # readable ROADMAP with zero phases is an empty template:
        # no issue here.  Report against the planning dir (exists).
        if not roadmap_readable or roadmap_phases:
            phases_unreadable = True
            issues.append(
                _issue(
                    "missing_phases_dir",
                    planning_rel,
                    "expected a 'phases' directory under the planning "
                    "directory but 'phases' is absent",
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
        consolidated = _consolidated_phase_numbers(planning, phase_dirs)
        for num in sorted(roadmap_phases):
            if num not in phase_dir_numbers and num not in consolidated:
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
            if entry.is_symlink() and not entry.exists():
                # F-9/F-7: broken symlink -- report parent dir
                # (exists), naming the entry and its target.
                issues.append(
                    _issue(
                        "orphan_artifact",
                        _rel(phases_dir, base),
                        f"broken symlink '{entry.name}' -> "
                        f"'{_symlink_target(entry)}' directly under "
                        "phases/ is not inside a numbered phase "
                        "directory",
                    )
                )
            elif entry.is_file():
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
            if entry.is_symlink() and not entry.exists():
                # F-9/F-7: broken symlink -- report the phase dir
                # (exists), naming the entry and its target.
                issues.append(
                    _issue(
                        "orphan_artifact",
                        _rel(dir_path, base),
                        f"broken symlink '{entry.name}' -> "
                        f"'{_symlink_target(entry)}' inside phase dir "
                        f"'{dir_path.name}' (phase {num})",
                    )
                )
                continue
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
            try:
                containment_resolved = containment_root.resolve()
            except RuntimeError:
                containment_resolved = None
            for ref in parse_state_refs(state_text):
                remainder = (
                    ref[len(".planning/"):]
                    if ref.startswith(".planning/")
                    else ref
                )
                # F-16: a doubled slash (``.planning//ROADMAP.md``)
                # leaves a remainder starting with ``/``, which
                # pathlib treats as absolute -- ``planning /
                # remainder`` would discard ``planning`` entirely,
                # misresolving the ref (and letting a file at that
                # absolute path satisfy it).  Strip leading slashes
                # so the remainder stays relative to ``planning``;
                # containment/existence checks below still apply.
                remainder = remainder.lstrip("/")
                # F-15: a bare ``.planning`` ref (trailing-strip
                # normalisation turns ``.planning/``/``.planning/.``
                # into ``.planning``), or an empty/``.`` remainder
                # after the leading ``.planning/``, denotes the
                # planning directory itself -- not
                # ``planning / ".planning"``.  Resolve it to
                # ``planning`` itself; the containment/existence
                # checks below still apply, so a nonexistent or
                # escaping planning directory remains dangling.
                if ref == ".planning" or remainder in ("", "."):
                    remainder = "."
                if containment_resolved is None:
                    dangling += 1
                    issues.append(
                        _issue(
                            "missing_state_ref",
                            _rel(state, base),
                            f"STATE.md references '{ref}' which "
                            "does not exist",
                        )
                    )
                    continue
                try:
                    resolved = (planning / remainder).resolve()
                except RuntimeError:
                    # F-13: Path.resolve() raises RuntimeError on a
                    # symlink loop; a looping ref is dangling, not a
                    # crash. Report the ref as written in STATE.md.
                    dangling += 1
                    issues.append(
                        _issue(
                            "missing_state_ref",
                            _rel(state, base),
                            f"STATE.md references '{ref}' which "
                            "does not exist",
                        )
                    )
                    continue
                try:
                    resolved.relative_to(containment_resolved)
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
                            "escapes the containment root",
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


def _repo_target(repo_root: Path) -> tuple[Path, Path]:
    """Return ``(planning, containment_root)`` for a repo-root argument.

    When ``repo_root`` itself is named ``.planning`` it *is* the
    planning directory, so it is also its own containment root
    (F-12): a ref such as ``.planning/../outside.txt`` escapes it
    and is dangling even if the file exists in the parent.
    Otherwise the planning dir is ``<repo_root>/.planning`` and the
    containment root is ``repo_root`` (F-8).  Shared by
    ``check_repo`` and CLI root resolution in ``main`` so the two
    cannot drift apart (F-14).
    """
    if repo_root.name == ".planning":
        return repo_root, repo_root
    return repo_root / ".planning", repo_root


def check_repo(repo_root: Path) -> dict[str, Any]:
    """Check ``<repo_root>/.planning`` (or ``repo_root`` itself if named so).

    Repo mode: the containment root for STATE refs is ``repo_root``
    itself (for a standard ``.planning`` child this is exactly the
    planning dir's parent, as before -- F-8).  When ``repo_root``
    itself IS the ``.planning`` directory, the containment root is
    the planning directory itself (F-12), consistent with the
    positional/``--root`` handling in ``main`` (F-14).
    """
    planning, containment_root = _repo_target(repo_root)
    return check_planning_dir(planning, containment_root=containment_root)


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fixture(tmp: Path, name: str, roadmap: str, state: str, files: dict[str, Any]) -> Path:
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

        # F-14: the CLI naming <repo>/.planning itself (positional,
        # --root, or --planning) must agree with
        # check_repo(<repo>/.planning): containment is the planning
        # dir, so an escaping ref is dangling even though the file
        # exists in the parent, and a clean tree stays clean.
        esc = _fixture(
            tmp, "cli-planning-root", _CLEAN_ROADMAP,
            "# State\n\n"
            "- `.planning/ROADMAP.md`\n"
            "- `.planning/../outside.txt`\n",
            dict(_CLEAN_FILES),
        )
        _write(esc, "outside.txt", "outside\n")
        api = check_repo(esc / ".planning")
        expect(
            api["summary"]["dangling_refs"] == 1,
            "cli-planning-root: check_repo dangling for escaping ref",
        )
        for label, argv in (
            ("positional", [str(esc / ".planning")]),
            ("--root", ["--root", str(esc / ".planning")]),
            ("--planning", ["--planning", str(esc / ".planning")]),
        ):
            proc = subprocess.run(
                [sys.executable, str(script), *argv],
                capture_output=True, text=True, check=False,
            )
            try:
                payload = json.loads(proc.stdout)
                agrees = payload == api
            except (ValueError, TypeError):
                agrees = False
            expect(
                proc.returncode == 1 and agrees,
                f"cli-planning-root-{label}: agrees with check_repo",
            )
        clean_root_proc = subprocess.run(
            [sys.executable, str(script), str(clean / ".planning")],
            capture_output=True, text=True, check=False,
        )
        expect(
            clean_root_proc.returncode == 0,
            "cli-planning-root-clean: exits 0",
        )

    return 1 if failures else 0


def _resolve_target(args: argparse.Namespace) -> tuple[Path, Path]:
    """Return ``(planning, containment_root)`` for CLI arguments.

    ``--planning`` is the planning dir itself (any basename) and is
    self-contained (F-8).  ``--root``/``--repo``/path are repo roots
    resolved through ``_repo_target`` -- the same helper
    ``check_repo`` uses -- so naming the ``.planning`` dir itself
    makes it its own containment root, exactly as in ``check_repo``
    (F-12/F-14), instead of falling back to the planning dir's
    parent in ``check_planning_dir``'s default.
    """
    if args.planning:
        planning = Path(args.planning)
        return planning, planning
    chosen = args.path or args.root or args.repo or "."
    return _repo_target(Path(chosen))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only health check for a .planning/ tree; "
        "prints JSON {root, issues, summary} to stdout.",
        epilog="Exit codes: 0 = no issues, 1 = issues found, "
        "2 = usage error or unreadable explicit input path. "
        "--self-test exits 0 on pass, 1 on failure. "
        "--write-consolidation-map exits 0 on generation, "
        "2 on generation failure.",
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
        "--write-consolidation-map", action="store_true",
        help="generate run-ledger/consolidation-map.json under the "
        "planning directory from STATE.md consolidation decisions "
        "and exit (no health check)",
    )
    parser.add_argument(
        "--self-test", action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    planning, containment_root = _resolve_target(args)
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
    if args.write_consolidation_map:
        try:
            map_path, data = write_consolidation_map(planning)
        except ValueError as exc:
            print(json.dumps({"error": str(exc)}), file=sys.stderr)
            return 2
        print(json.dumps(
            {
                "consolidated_phases": sorted(
                    int(k) for k in data["phases"]
                ),
                "map": _rel(map_path, containment_root),
                "version": data["version"],
            },
            indent=2,
            sort_keys=True,
        ))
        return 0
    # Containment comes from _resolve_target/_repo_target (F-14):
    # --planning is self-contained (F-8), a repo root is its own
    # containment root, and a root that *is* ``.planning`` is its
    # own -- identical to check_repo in every case.
    result = check_planning_dir(planning, containment_root=containment_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["issues"] else 0


if __name__ == "__main__":
    sys.exit(main())
