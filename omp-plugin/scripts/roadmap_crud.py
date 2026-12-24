#!/usr/bin/env python3
"""Parse, list and edit ROADMAP.md phases in their existing format.

Data shape: ``{phases: [{num, name, slug, status, milestone_ref}],
milestones: [{ref, name, slug, phases: [num, ...]}]}``. Commands
``list|add|insert|remove|rename`` operate on that model and re-render
``ROADMAP.md`` in its existing format (``## Milestone`` sections, a
``Progress:`` checklist, ``### Phase N: Name`` sections). Mutations are
dry-run by default (a unified diff is printed); writing requires the
explicit ``--write`` flag. ``remove``/``rename`` refuse to touch a
phase whose directory under ``.planning/phases/`` holds PLAN or
SUMMARY artifacts. On ``--write``, ``insert``/``remove`` also rename
the on-disk directories of renumbered later phases to match their new
ROADMAP numbers (two-phase rename; refused with exit 2 and no writes
when a target directory already exists). Stdlib-only, deterministic,
no network.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from collections.abc import Collection
from pathlib import Path
from typing import Any

MILESTONE_RE = re.compile(r"^## Milestone\s+(.*)$")
PHASE_RE = re.compile(r"^### Phase (\d+):\s?(.*)$")
PROGRESS_ENTRY_RE = re.compile(r"^- \[([ xX])\] Phase (\d+): (.*)$")
# D-GUARD raw Progress scan (design-n5 §3, AC-GUARD-1): case/space
# tolerant over the full file text, unlike the strict entry regex the
# parser uses, so lowercase/extra-space checklist variants cannot
# smuggle Progress-only phases past the guard.
RAW_PROGRESS_RE = re.compile(
    r"^\s*-\s*\[\s*[xX ]\s*\]\s*phase\s+(\d+)\s*:",
    re.IGNORECASE | re.MULTILINE,
)
PHASE_DIR_NUM_RE = re.compile(r"^0*(\d+)(?:-|$)")


class RoadmapError(Exception):
    """User-facing refusal (unknown phase, artifact guard, bad input)."""


class _InvalidPhaseName(RoadmapError, ValueError):
    """Phase-name refusal (bad input): exit 2, before any render/write."""


class _UnmodelledProgressRefused(RoadmapError):
    """D-GUARD refusal (exit 2): Progress lists phases with no heading."""


# F-24: every character Python's str.splitlines() (used by
# parse_roadmap) treats as a line boundary. Rejecting only LF/CR let
# e.g. U+2028 + an injected heading split into a new line on re-parse.
_LINE_BOUNDARY_CHARS = frozenset("\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029")


def _validate_phase_name(name: str) -> None:
    """Reject empty/whitespace-only names and any name containing a
    character ``str.splitlines()`` splits on, which would render
    injected lines on re-parse."""
    if not name.strip() or any(ch in _LINE_BOUNDARY_CHARS for ch in name):
        raise _InvalidPhaseName(f"invalid phase name: {name!r}")


def slugify(name: str) -> str:
    """Deterministic slug: lowercase alphanumerics joined by hyphens."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "phase"


@dataclass
class ProgressEntry:
    num: int
    name: str
    checked: bool


@dataclass
class Phase:
    num: int
    name: str
    status: str  # "complete" (checked) or "pending"
    milestone_ref: str
    body: list[str] = field(default_factory=list)  # lines after the header

    @property
    def slug(self) -> str:
        return slugify(self.name)


@dataclass
class Milestone:
    ref: str
    name: str
    header_line: str | None  # None for the implicit pre-milestone section
    intro_before: list[str] = field(default_factory=list)
    progress: list[ProgressEntry] | None = None
    intro_after: list[str] = field(default_factory=list)
    phases: list[Phase] = field(default_factory=list)

    @property
    def slug(self) -> str:
        return slugify(self.name) if self.name else slugify(self.ref)


@dataclass
class RoadmapDocument:
    prelude: list[str]
    milestones: list[Milestone]
    trailing_newline: bool = True
    # D-GUARD snapshot taken by parse_roadmap: Progress-listed phase
    # numbers with no '### Phase N:' heading in the source text. None
    # for documents not produced by parse_roadmap (the live check in
    # _sync_progress applies then). Parse-time truth, so legitimate
    # renumbering by remove/insert cannot trip it.
    unmodelled_progress_nums: frozenset[int] | None = field(
        default=None, repr=False, compare=False
    )

    def all_phases(self) -> list[Phase]:
        return [phase for milestone in self.milestones for phase in milestone.phases]

    def find_phase(self, num: int) -> Phase | None:
        for phase in self.all_phases():
            if phase.num == num:
                return phase
        return None

    def find_milestone(self, ref: str) -> Milestone | None:
        for milestone in self.milestones:
            if milestone.ref == ref:
                return milestone
        return None


def _raw_progress_nums(text: str) -> set[int]:
    """Phase numbers listed by any Progress-style checklist line."""
    return {int(match.group(1)) for match in RAW_PROGRESS_RE.finditer(text)}


def _unmodelled_message(
    missing: Collection[int], parsed_nums: Collection[int], raw_nums: Collection[int]
) -> str:
    parsed = sorted(parsed_nums)
    raw = sorted(raw_nums)
    return (
        "refusing to write ROADMAP (D-GUARD): Progress lists phase(s) "
        f"{sorted(missing)} with no '### Phase N:' heading "
        f"(headings {parsed or 'none'}, parsed max {parsed[-1] if parsed else 0}; "
        f"Progress phases {raw or 'none'}, "
        f"Progress max {raw[-1] if raw else 0}); syncing Progress would "
        "drop them - add the missing headings first"
    )


def _refuse_unmodelled(
    missing: Collection[int], parsed_nums: Collection[int], raw_nums: Collection[int]
) -> None:
    if missing:
        raise _UnmodelledProgressRefused(
            _unmodelled_message(missing, parsed_nums, raw_nums)
        )


def _milestone_ref_name(rest: str) -> tuple[str, str]:
    rest = rest.strip()
    if ":" in rest:
        ref, name = rest.split(":", 1)
        return ref.strip(), name.strip()
    parts = rest.split(None, 1)
    if len(parts) == 2:
        return parts[0], parts[1].strip()
    return rest, ""


def _split_intro(
    lines: list[str],
) -> tuple[list[str], list[ProgressEntry] | None, list[str]]:
    """Split milestone intro lines around an optional Progress: block."""
    for idx, line in enumerate(lines):
        if line.strip() != "Progress:":
            continue
        entries: list[ProgressEntry] = []
        j = idx + 1
        while j != len(lines):
            if lines[j].strip() == "":
                # Blank lines inside the block (after the label or
                # between entries) do not end it; only skip them when
                # another entry follows, else they belong to intro_after.
                k = j + 1
                while k != len(lines) and lines[k].strip() == "":
                    k += 1
                if k != len(lines) and PROGRESS_ENTRY_RE.match(lines[k]):
                    j = k
                    continue
                break
            match = PROGRESS_ENTRY_RE.match(lines[j])
            if match is None:
                break
            entries.append(
                ProgressEntry(int(match.group(2)), match.group(3), match.group(1) in "xX")
            )
            j += 1
        return lines[:idx], entries, lines[j:]
    return list(lines), None, []


def parse_roadmap(text: str) -> RoadmapDocument:
    """Parse ROADMAP.md text; render(parse(text)) is the identity on
    documents already in the canonical format written by render()."""
    lines = text.splitlines()
    trailing = text.endswith("\n") if text else False
    prelude: list[str] = []
    milestones: list[Milestone] = []
    current: Milestone | None = None
    i = 0
    # Prelude: everything before the first milestone or phase header.
    while i != len(lines):
        if MILESTONE_RE.match(lines[i]) or PHASE_RE.match(lines[i]):
            break
        prelude.append(lines[i])
        i += 1
    while i != len(lines):
        milestone_match = MILESTONE_RE.match(lines[i])
        phase_match = PHASE_RE.match(lines[i])
        if milestone_match is not None:
            ref, name = _milestone_ref_name(milestone_match.group(1))
            current = Milestone(ref=ref, name=name, header_line=lines[i])
            milestones.append(current)
            i += 1
            intro: list[str] = []
            while i != len(lines):
                if MILESTONE_RE.match(lines[i]) or PHASE_RE.match(lines[i]):
                    break
                intro.append(lines[i])
                i += 1
            before, progress, after = _split_intro(intro)
            current.intro_before = before
            current.progress = progress
            current.intro_after = after
            continue
        if phase_match is None:  # pragma: no cover - loop guard above
            i += 1
            continue
        if current is None:
            current = Milestone(ref="", name="", header_line=None)
            milestones.append(current)
        num = int(phase_match.group(1))
        name = phase_match.group(2).rstrip()
        status = "pending"
        if current.progress is not None:
            for entry in current.progress:
                if entry.num == num:
                    status = "complete" if entry.checked else "pending"
        phase = Phase(
            num=num, name=name, status=status, milestone_ref=current.ref
        )
        current.phases.append(phase)
        i += 1
        while i != len(lines):
            if MILESTONE_RE.match(lines[i]) or PHASE_RE.match(lines[i]):
                break
            phase.body.append(lines[i])
            i += 1
    heading_nums = {phase.num for milestone in milestones for phase in milestone.phases}
    return RoadmapDocument(
        prelude,
        milestones,
        trailing,
        unmodelled_progress_nums=frozenset(
            _raw_progress_nums(text) - heading_nums
        ),
    )


def render_roadmap(doc: RoadmapDocument) -> str:
    """Render the model back to ROADMAP.md text in its existing format."""
    out: list[str] = list(doc.prelude)
    for milestone in doc.milestones:
        if milestone.header_line is not None:
            out.append(milestone.header_line)
        out.extend(milestone.intro_before)
        if milestone.progress is not None:
            out.append("Progress:")
            for entry in milestone.progress:
                mark = "x" if entry.checked else " "
                out.append(f"- [{mark}] Phase {entry.num}: {entry.name}")
        out.extend(milestone.intro_after)
        for phase in milestone.phases:
            out.append(f"### Phase {phase.num}: {phase.name}")
            out.extend(phase.body)
    if not out:
        return ""
    text = "\n".join(out)
    return text + "\n" if doc.trailing_newline else text


def to_model(doc: RoadmapDocument) -> dict[str, Any]:
    """The public data shape: phases + milestones, in document order."""
    return {
        "milestones": [
            {
                "name": milestone.name,
                "phases": [phase.num for phase in milestone.phases],
                "ref": milestone.ref,
                "slug": milestone.slug,
            }
            for milestone in doc.milestones
        ],
        "phases": [
            {
                "milestone_ref": phase.milestone_ref,
                "name": phase.name,
                "num": phase.num,
                "slug": phase.slug,
                "status": phase.status,
            }
            for phase in doc.all_phases()
        ],
    }


def _sync_progress(
    doc: RoadmapDocument, synthesize_for: Milestone | None = None
) -> None:
    """Rebuild Progress: entries from phases (milestones that have one,
    plus ``synthesize_for`` when a phase is added to a milestone without).

    D-GUARD: refuse before rebuilding when Progress lists phases with
    no heading in the model — rebuilding would silently drop them.
    Parsed documents carry the parse-time snapshot; other documents
    fall back to the live Progress entries (remove/insert pre-adjust
    those entries for their renumbering so the live check stays true).
    """
    parsed_nums = {phase.num for phase in doc.all_phases()}
    if doc.unmodelled_progress_nums is not None:
        missing = sorted(doc.unmodelled_progress_nums)
        raw_nums = parsed_nums | set(missing)
    else:
        progress_nums = {
            entry.num
            for milestone in doc.milestones
            if milestone.progress
            for entry in milestone.progress
        }
        missing = sorted(progress_nums - parsed_nums)
        raw_nums = progress_nums
    _refuse_unmodelled(missing, parsed_nums, raw_nums)
    for milestone in doc.milestones:
        if milestone.progress is None and milestone is not synthesize_for:
            continue
        milestone.progress = [
            ProgressEntry(
                phase.num, phase.name, phase.status == "complete"
            )
            for phase in milestone.phases
        ]


def _ensure_blank_before(milestone: Milestone, index: int) -> None:
    """Ensure a blank line separates the new phase header from prior text."""
    if index != 0:
        segment = milestone.phases[index - 1].body
    elif milestone.intro_after:
        segment = milestone.intro_after
    elif milestone.progress is not None:
        segment = milestone.intro_after
    else:
        segment = milestone.intro_before
    if not segment or segment[-1] != "":
        segment.append("")


def _default_body(name: str, trailing_blank: bool) -> list[str]:
    body = [
        "",
        f"Goal: TODO: describe the goal of phase: {name}.",
        "",
        "Success criteria:",
        "1. TODO: add a success criterion.",
    ]
    if trailing_blank:
        body.append("")
    return body


def phase_artifact_dir(phases_dir: Path, phase: Phase) -> Path | None:
    """First phase dir (sorted) matching ``phase`` that holds a PLAN or
    SUMMARY artifact, else None. Matches ``NN-slug``, ``NN-`` prefixes
    and a bare slug directory under the phases root."""
    if not phases_dir.is_dir():
        return None
    for child in sorted(phases_dir.iterdir(), key=lambda p: p.name):
        if not child.is_dir():
            continue
        num_match = PHASE_DIR_NUM_RE.match(child.name)
        matches = (
            child.name == phase.slug
            or child.name == f"{phase.num:02d}-{phase.slug}"
            or (
                num_match is not None
                and int(num_match.group(1)) == phase.num
            )
        )
        if not matches:
            continue
        for item in sorted(child.iterdir(), key=lambda p: p.name):
            upper = item.name.upper()
            if item.is_file() and ("PLAN" in upper or "SUMMARY" in upper):
                return child
    return None


def _guard_no_artifacts(phases_dir: Path, phase: Phase, action: str) -> None:
    found = phase_artifact_dir(phases_dir, phase)
    if found is not None:
        raise RoadmapError(
            f"refusing to {action} phase {phase.num} ({phase.name}): "
            f"phase directory {found} contains PLAN/SUMMARY artifacts"
        )


class _DirRenameRefused(RoadmapError):
    """Phase-directory renumbering cannot proceed safely (exit 2)."""


def _rename_source_dir(
    phases_dir: Path, phase: Phase, known_slugs: set[str]
) -> Path | None:
    """The on-disk dir belonging to ``phase`` for renumbering.

    A dir whose numeric prefix and slug suffix both match the phase
    wins; a bare slug dir counts next. Numeric-only matching is a
    fallback for drifted slugs, but never claims a dir whose suffix
    is another phase's slug (that dir is a stray or a future target,
    so the collision check can refuse it instead of renaming it)."""
    if not phases_dir.is_dir():
        return None
    children = [
        child
        for child in sorted(phases_dir.iterdir(), key=lambda p: p.name)
        if child.is_dir()
    ]

    def parse(child: Path) -> tuple[int | None, str]:
        match = re.match(r"^0*(\d+)(?:-(.*))?$", child.name)
        if match:
            return int(match.group(1)), match.group(2) or ""
        return None, child.name

    for child in children:
        dir_num, suffix = parse(child)
        if suffix == phase.slug and (dir_num is None or dir_num == phase.num):
            return child
    for child in children:
        dir_num, suffix = parse(child)
        if dir_num == phase.num and suffix not in known_slugs:
            return child
    return None


def _repo_display(path: Path, repo: Path) -> str:
    try:
        return path.relative_to(repo).as_posix()
    except ValueError:
        return path.as_posix()


def _renumbered_dir_name(old_name: str, new_num: int) -> str:
    """Same dir name with its numeric prefix replaced by ``new_num``."""
    match = re.match(r"^0*\d+", old_name)
    if match:
        return f"{new_num:02d}{old_name[match.end():]}"
    return f"{new_num:02d}-{old_name}"


def phase_dir_temp_name(source: Path, index: int) -> str:
    """Temp dir name the executor uses for ``plans[index]``.

    The planner must collision-check exactly this name (derived from
    the plan's source and index), not a target-derived variant."""
    return f".{source.name}.renumber-tmp-{index}"


def plan_phase_dir_renames(
    phases_dir: Path,
    changes: list[tuple[int, str, str, int]],
    known_slugs: set[str] | None = None,
) -> list[tuple[Path, Path]]:
    """Plan renames keeping phase dirs in sync with renumbered phases.

    ``changes`` holds (old_num, name, old_status, new_num) snapshots
    taken before the ROADMAP mutation. A renumbered phase with no
    on-disk directory needs no rename, unless it is already complete
    (an executed phase must have a directory). Refuses when a target
    directory already exists outside the plan, or targets collide."""
    if not phases_dir.is_dir():
        return []
    if known_slugs is None:
        known_slugs = {slugify(name) for _num, name, _status, _new in changes}
    plans: list[tuple[Path, Path]] = []
    for old_num, name, status, new_num in changes:
        phase = Phase(num=old_num, name=name, status=status, milestone_ref="")
        source = _rename_source_dir(phases_dir, phase, known_slugs)
        if source is None:
            if status == "complete":
                raise _DirRenameRefused(
                    f"refusing to renumber phase {old_num} ({name}): "
                    f"executed phase directory is missing under {phases_dir}"
                )
            continue
        target = phases_dir / _renumbered_dir_name(source.name, new_num)
        if target == source:
            continue
        plans.append((source, target))
    sources = {source for source, _target in plans}
    seen_targets: set[Path] = set()
    for index, (source, target) in enumerate(plans):
        if target in seen_targets:
            raise _DirRenameRefused(
                f"refusing to renumber phases: duplicate target directory {target}"
            )
        seen_targets.add(target)
        if target.exists() and target not in sources:
            raise _DirRenameRefused(
                f"refusing to renumber phases: target directory {target} already exists"
            )
        temp = source.with_name(phase_dir_temp_name(source, index))
        if temp.exists() and temp not in sources:
            raise _DirRenameRefused(
                f"refusing to renumber phases: temporary directory {temp} already exists"
            )
    return plans


def _rollback_phase_dir_renames(plans: list[tuple[Path, Path]]) -> None:
    """Undo executed renames target->source, in reverse passes.

    A single reverse pass is not enough for a chain (A->B, B->C):
    B's rename is blocked while B still holds A's directory, so it
    must wait until a later pass frees B. Loop reverse passes until
    no renames remain, bounded at ``len(plans) + 1`` passes (each
    productive pass restores at least one directory). If a full pass
    makes no progress with renames remaining, refuse loudly naming
    the stuck renames instead of silently leaving a half-renamed tree."""
    remaining = [
        (source, target)
        for source, target in plans
        if source != target and target.is_dir()
    ]
    for _pass in range(len(remaining) + 1):
        if not remaining:
            return
        stuck: list[tuple[Path, Path]] = []
        progress = False
        for source, target in reversed(remaining):
            if not target.is_dir():
                progress = True
                continue
            if not source.exists():
                target.rename(source)
                progress = True
            else:
                stuck.append((source, target))
        stuck.reverse()
        remaining = stuck
        if remaining and not progress:
            break
    if remaining:
        names = ", ".join(
            f"{target} -> {source}" for source, target in remaining
        )
        raise _DirRenameRefused(
            f"refusing to roll back phase directory renames: "
            f"stuck renames remain: {names}"
        )


def execute_phase_dir_renames(plans: list[tuple[Path, Path]]) -> None:
    """Two-phase rename via temp names so chains cannot clobber, and a
    failure rolls every moved directory back to its source name."""
    moved_to_temp: list[tuple[Path, Path, Path]] = []
    moved_to_target: list[tuple[Path, Path]] = []
    try:
        for index, (source, target) in enumerate(plans):
            temp = source.with_name(phase_dir_temp_name(source, index))
            if temp.exists():
                raise _DirRenameRefused(
                    f"refusing to renumber phases: temporary directory {temp} already exists"
                )
            if not source.is_dir():
                raise _DirRenameRefused(
                    f"refusing to renumber phases: source directory {source} is missing"
                )
            source.rename(temp)
            moved_to_temp.append((source, temp, target))
        for source, temp, target in moved_to_temp:
            if target.exists():
                raise _DirRenameRefused(
                    f"refusing to renumber phases: target directory {target} already exists"
                )
            temp.rename(target)
            moved_to_target.append((source, target))
    except BaseException:
        _rollback_phase_dir_renames(moved_to_target)
        for source, temp, _target in reversed(moved_to_temp):
            if temp.is_dir() and not source.exists():
                temp.rename(source)
        raise


def _new_milestone(doc: RoadmapDocument) -> Milestone:
    if doc.prelude and doc.prelude[-1] != "":
        doc.prelude.append("")
    milestone = Milestone(
        ref="v1",
        name="Untitled",
        header_line="## Milestone v1: Untitled",
        intro_before=[""],
        intro_after=[""],
    )
    doc.milestones.append(milestone)
    return milestone


def add_phase(
    doc: RoadmapDocument,
    name: str,
    milestone_ref: str | None = None,
    status: str = "pending",
) -> Phase:
    """Append a phase to ``milestone_ref`` (default: the last milestone)."""
    _validate_phase_name(name)
    if milestone_ref is not None:
        target = doc.find_milestone(milestone_ref)
        if target is None:
            raise RoadmapError(f"unknown milestone ref: {milestone_ref}")
    elif doc.milestones:
        target = doc.milestones[-1]
    else:
        target = _new_milestone(doc)
    existing = [phase.num for phase in doc.all_phases()]
    num = max(existing) + 1 if existing else 1
    is_doc_last = target is doc.milestones[-1]
    _ensure_blank_before(target, len(target.phases))
    phase = Phase(
        num=num,
        name=name,
        status=status,
        milestone_ref=target.ref,
        body=_default_body(name, trailing_blank=not is_doc_last),
    )
    target.phases.append(phase)
    _sync_progress(doc, synthesize_for=target)
    return phase


def insert_phase(
    doc: RoadmapDocument,
    num: int,
    name: str,
    status: str = "pending",
) -> Phase:
    """Insert a phase as ``num``; phases numbered >= num renumber +1
    (the dry-run diff shows every renumbering before any write)."""
    _validate_phase_name(name)
    existing = doc.all_phases()
    max_num = max((phase.num for phase in existing), default=0)
    if num == 0 or num != abs(num) or num > max_num + 1:
        raise RoadmapError(
            f"insert num {num} out of range 1..{max_num + 1}"
        )
    if num == max_num + 1:
        phase = add_phase(doc, name, status=status)
        phase.num = num
        _sync_progress(doc, synthesize_for=doc.find_milestone(phase.milestone_ref))
        return phase
    target = None
    index = 0
    for milestone in doc.milestones:
        if target is not None:
            break
        for pos, phase in enumerate(milestone.phases):
            if phase.num >= num:
                target = milestone
                index = pos
                break
    if target is None:
        raise RoadmapError(f"insert num {num} not found in any milestone")
    for phase in existing:
        if phase.num >= num:
            phase.num += 1
    for milestone in doc.milestones:
        if milestone.progress:
            for entry in milestone.progress:
                if entry.num >= num:
                    entry.num += 1
    _ensure_blank_before(target, index)
    phase = Phase(
        num=num,
        name=name,
        status=status,
        milestone_ref=target.ref,
        body=_default_body(name, trailing_blank=True),
    )
    target.phases.insert(index, phase)
    _sync_progress(doc, synthesize_for=target)
    return phase


def remove_phase(
    doc: RoadmapDocument, num: int, phases_dir: Path
) -> Phase:
    """Remove phase ``num`` (phases after it renumber -1). Refuses when
    the phase directory holds PLAN/SUMMARY artifacts."""
    phase = doc.find_phase(num)
    if phase is None:
        raise RoadmapError(f"unknown phase num: {num}")
    _guard_no_artifacts(phases_dir, phase, "remove")
    for milestone in doc.milestones:
        if phase in milestone.phases:
            milestone.phases.remove(phase)
            break
    for other in doc.all_phases():
        if other.num > num:
            other.num -= 1
    for milestone in doc.milestones:
        if milestone.progress:
            milestone.progress = [
                entry
                for entry in milestone.progress
                if entry.num != num
            ]
            for entry in milestone.progress:
                if entry.num > num:
                    entry.num -= 1
    remaining = doc.all_phases()
    if remaining:
        last_body = remaining[-1].body
        while last_body and last_body[-1] == "":
            last_body.pop()
    _sync_progress(doc)
    return phase


def rename_phase(
    doc: RoadmapDocument, num: int, new_name: str, phases_dir: Path
) -> Phase:
    """Rename phase ``num``. Refuses when the phase directory holds
    PLAN/SUMMARY artifacts (the directory name would no longer match)."""
    _validate_phase_name(new_name)
    phase = doc.find_phase(num)
    if phase is None:
        raise RoadmapError(f"unknown phase num: {num}")
    _guard_no_artifacts(phases_dir, phase, "rename")
    phase.name = new_name
    _sync_progress(doc)
    return phase


def _add_common(parser: argparse.ArgumentParser, suppress: bool) -> None:
    default = argparse.SUPPRESS if suppress else None
    parser.add_argument(
        "--repo",
        default="." if not suppress else default,
        help="repository root (default: cwd)",
    )
    parser.add_argument(
        "--roadmap",
        "--file",
        dest="roadmap",
        default=".planning/ROADMAP.md" if not suppress else default,
        help="ROADMAP.md path, relative to --repo (default: .planning/ROADMAP.md)",
    )
    parser.add_argument(
        "--phases-dir",
        default=default,
        help="phase artifacts root (default: REPO/.planning/phases)",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        default=False if not suppress else default,
        help="write mutations to ROADMAP.md (default: dry-run diff)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False if not suppress else default,
        help="print the unified diff only (the default for mutations)",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="List and edit ROADMAP.md phases (dry-run by default).",
    )
    _add_common(parser, suppress=False)
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("list", help="print the parsed model as JSON")
    add_p = sub.add_parser("add", help="append a phase")
    add_p.add_argument("--name", required=True)
    add_p.add_argument("--milestone", default=None)
    add_p.add_argument("--status", choices=["pending", "complete"], default="pending")
    ins_p = sub.add_parser("insert", help="insert a phase, renumbering later phases")
    ins_p.add_argument("--num", "--phase", dest="num", type=int, required=True)
    ins_p.add_argument("--name", required=True)
    ins_p.add_argument("--status", choices=["pending", "complete"], default="pending")
    rem_p = sub.add_parser("remove", help="remove a phase (refuses with PLAN/SUMMARY artifacts)")
    rem_p.add_argument("--num", "--phase", dest="num", type=int, required=True)
    ren_p = sub.add_parser("rename", help="rename a phase (refuses with PLAN/SUMMARY artifacts)")
    ren_p.add_argument("--num", "--phase", dest="num", type=int, required=True)
    ren_p.add_argument("--name", required=True)
    for sub_parser in list(sub.choices.values()):
        _add_common(sub_parser, suppress=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.command:
        parser.error("a command is required: list|add|insert|remove|rename")
    write = getattr(args, "write", False)
    dry_run = getattr(args, "dry_run", False)
    if write and dry_run:
        parser.error("--write and --dry-run are mutually exclusive")
    repo = Path(getattr(args, "repo", ".") or ".").resolve()
    roadmap_arg = Path(getattr(args, "roadmap", ".planning/ROADMAP.md"))
    roadmap_path = (
        roadmap_arg if roadmap_arg.is_absolute() else repo / roadmap_arg
    )
    phases_arg = getattr(args, "phases_dir", None)
    if phases_arg:
        phases_path = Path(phases_arg)
        if not phases_path.is_absolute():
            phases_path = repo / phases_path
    else:
        phases_path = repo / ".planning" / "phases"
    try:
        rel = roadmap_path.relative_to(repo).as_posix()
    except ValueError:
        rel = roadmap_path.name
    try:
        old_text = roadmap_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        print(
            json.dumps({"error": f"roadmap not found: {roadmap_path}"}, sort_keys=True),
            file=sys.stderr,
        )
        return 1
    doc = parse_roadmap(old_text)
    dir_renames: list[tuple[Path, Path]] = []
    try:
        if args.command in ("add", "insert", "rename"):
            _validate_phase_name(args.name)
        if args.command != "list":
            # D-GUARD entrypoint: raw Progress set over the full file
            # vs the heading-parsed set, before any mutation/render.
            parsed_nums = {phase.num for phase in doc.all_phases()}
            raw_nums = _raw_progress_nums(old_text)
            _refuse_unmodelled(
                sorted(raw_nums - parsed_nums), parsed_nums, raw_nums
            )
        if args.command == "list":
            print(json.dumps(to_model(doc), indent=2, sort_keys=True))
            return 0
        if args.command == "add":
            phase = add_phase(doc, args.name, args.milestone, args.status)
        elif args.command == "insert":
            max_num = max((p.num for p in doc.all_phases()), default=0)
            if args.num >= 1 and max_num >= args.num:
                changes = [
                    (p.num, p.name, p.status, p.num + 1)
                    for p in doc.all_phases()
                    if p.num >= args.num
                ]
                known_slugs = {p.slug for p in doc.all_phases()}
                dir_renames = plan_phase_dir_renames(
                    phases_path, changes, known_slugs
                )
            phase = insert_phase(doc, args.num, args.name, args.status)
        elif args.command == "remove":
            changes = [
                (p.num, p.name, p.status, p.num - 1)
                for p in doc.all_phases()
                if p.num > args.num
            ]
            known_slugs = {p.slug for p in doc.all_phases()}
            dir_renames = plan_phase_dir_renames(phases_path, changes, known_slugs)
            phase = remove_phase(doc, args.num, phases_path)
        else:
            phase = rename_phase(doc, args.num, args.name, phases_path)
    except _DirRenameRefused as exc:
        print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    except _UnmodelledProgressRefused as exc:
        print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    except _InvalidPhaseName as exc:
        print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    except RoadmapError as exc:
        print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 1
    new_text = render_roadmap(doc)
    renamed_dirs = [
        {"from": _repo_display(source, repo), "to": _repo_display(target, repo)}
        for source, target in dir_renames
    ]
    if write:
        try:
            execute_phase_dir_renames(dir_renames)
        except _DirRenameRefused as exc:
            print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
            return 2
        except OSError as exc:
            print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
            return 2
        try:
            roadmap_path.write_text(new_text, encoding="utf-8", newline="\n")
        except OSError as exc:
            _rollback_phase_dir_renames(dir_renames)
            print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
            return 2
        print(
            json.dumps(
                {
                    "command": args.command,
                    "num": phase.num,
                    "renamed_dirs": renamed_dirs,
                    "roadmap": rel,
                    "written": True,
                },
                sort_keys=True,
            )
        )
        return 0
    diff = difflib.unified_diff(
        old_text.splitlines(),
        new_text.splitlines(),
        fromfile=f"a/{rel}",
        tofile=f"b/{rel}",
        lineterm="",
    )
    diff_text = "\n".join(diff)
    if diff_text:
        sys.stdout.write(diff_text + "\n")
    for entry in renamed_dirs:
        sys.stdout.write(f"dir rename: {entry['from']} -> {entry['to']}\n")
    return 0


_FIXTURE = """# ROADMAP — sample (milestone v1)

## Milestone v1: Foundation

Intro paragraph for v1.

Progress:
- [x] Phase 1: Alpha setup
- [ ] Phase 2: Beta build

### Phase 1: Alpha setup

Goal: Alpha goal.

Success criteria:
1. Alpha criterion one.
2. Alpha criterion two.

### Phase 2: Beta build

Goal: Beta goal.

Success criteria:
1. Beta criterion one.

## Milestone v2: Second wave

Intro paragraph for v2.

Progress:
- [ ] Phase 3: Gamma ship

### Phase 3: Gamma ship

Goal: Gamma goal.

Success criteria:
1. Gamma criterion one.
"""


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    expect(
        render_roadmap(parse_roadmap(_FIXTURE)) == _FIXTURE,
        "round-trip: parse/render identity on fixture",
    )
    model = to_model(parse_roadmap(_FIXTURE))
    expect(
        [phase["num"] for phase in model["phases"]] == [1, 2, 3]
        and model["phases"][0]["slug"] == "alpha-setup"
        and model["phases"][0]["status"] == "complete"
        and model["phases"][1]["status"] == "pending"
        and model["phases"][2]["milestone_ref"] == "v2",
        "model: nums, slugs, statuses, milestone refs",
    )

    doc = parse_roadmap(_FIXTURE)
    insert_phase(doc, 2, "Inserted middle")
    rendered = render_roadmap(doc)
    expect(
        [phase.num for phase in doc.all_phases()] == [1, 2, 3, 4]
        and [phase.name for phase in doc.all_phases()]
        == ["Alpha setup", "Inserted middle", "Beta build", "Gamma ship"]
        and "- [ ] Phase 3: Beta build" in rendered
        and "- [ ] Phase 4: Gamma ship" in rendered,
        "insert: renumbers later phases and their Progress entries",
    )

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        phases_dir = root / ".planning" / "phases" / "02-beta-build"
        phases_dir.mkdir(parents=True)
        (phases_dir / "02-01-PLAN.md").write_text("# plan\n", encoding="utf-8")
        doc2 = parse_roadmap(_FIXTURE)
        refused = False
        try:
            remove_phase(doc2, 2, root / ".planning" / "phases")
        except RoadmapError:
            refused = True
        expect(refused, "guard: remove refuses phase with PLAN artifact")
        refused = False
        try:
            rename_phase(doc2, 2, "Beta renamed", root / ".planning" / "phases")
        except RoadmapError:
            refused = True
        expect(refused, "guard: rename refuses phase with PLAN artifact")

        roadmap = root / ".planning" / "ROADMAP.md"
        roadmap.parent.mkdir(parents=True, exist_ok=True)
        roadmap.write_text(_FIXTURE, encoding="utf-8")
        before = roadmap.read_bytes()
        proc = subprocess.run(
            [
                sys.executable,
                str(script),
                "--repo",
                str(root),
                "insert",
                "--num",
                "2",
                "--name",
                "Inserted middle",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(
            proc.returncode == 0
            and roadmap.read_bytes() == before
            and "### Phase 2: Inserted middle" in proc.stdout
            and "--- a/.planning/ROADMAP.md" in proc.stdout
            and "02-beta-build" in proc.stdout
            and "03-beta-build" in proc.stdout,
            "dry-run: default prints diff and writes nothing",
        )
        proc = subprocess.run(
            [
                sys.executable,
                str(script),
                "--repo",
                str(root),
                "insert",
                "--num",
                "2",
                "--name",
                "Inserted middle",
                "--write",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(
            proc.returncode == 0
            and (phases_dir.parent / "03-beta-build" / "02-01-PLAN.md").is_file()
            and not phases_dir.exists(),
            "write: insert renames later executed phase dir with its number",
        )
        collision_root = Path(tmp) / "collision"
        collision_roadmap = collision_root / ".planning" / "ROADMAP.md"
        collision_roadmap.parent.mkdir(parents=True, exist_ok=True)
        collision_roadmap.write_text(_FIXTURE, encoding="utf-8")
        for dirname in ("02-beta-build", "03-beta-build"):
            stray = collision_root / ".planning" / "phases" / dirname
            stray.mkdir(parents=True, exist_ok=True)
            (stray / "02-01-PLAN.md").write_text("# plan\n", encoding="utf-8")
        collision_before = collision_roadmap.read_bytes()
        proc = subprocess.run(
            [
                sys.executable,
                str(script),
                "--repo",
                str(collision_root),
                "insert",
                "--num",
                "2",
                "--name",
                "Inserted middle",
                "--write",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(
            proc.returncode == 2
            and collision_roadmap.read_bytes() == collision_before
            and (collision_root / ".planning" / "phases" / "02-beta-build").is_dir()
            and (collision_root / ".planning" / "phases" / "03-beta-build").is_dir(),
            "write: insert refuses existing target dir with exit 2 and no writes",
        )
        add_doc = parse_roadmap(_FIXTURE)
        added = add_phase(add_doc, "Delta followup")
        expect(
            added.num == 4 and added.milestone_ref == "v2",
            "add: appends at max+1 in the last milestone",
        )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())