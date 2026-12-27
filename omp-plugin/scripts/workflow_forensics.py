#!/usr/bin/env python3
"""Read-only workflow forensics over a ``.planning/`` tree + events.

Collects evidence from ``<root>/.planning/`` (ROADMAP.md, STATE.md and
``phases/*/`` artifacts) and, optionally, a JSON events file, and
reports anomalies with stable codes -- never a narrative diagnosis:
``diagnosis`` is always ``[]`` (no speculation without evidence).

Anomaly codes (closed set, sorted by code/path/detail):

``plan_without_summary``
    A ``*PLAN.md`` artifact with no SUMMARY sharing its stem prefix
    (``15-01-PLAN.md`` pairs with ``15-01-SUMMARY.md``; bare ``PLAN.md``
    pairs with ``SUMMARY.md``) in the same phase directory.
``stale_state``
    ``STATE.md`` is missing while phase directories exist, or the
    highest phase number STATE mentions (``Phase N`` headings/lines
    and ``phases/NN-...`` refs) is below the highest phase directory
    (or ROADMAP phase), or STATE references a phase directory that
    does not exist.
``orphan_artifact``
    A file inside a phase directory that matches no known artifact
    suffix, or a SUMMARY/VALIDATION/VERIFICATION/UAT artifact whose
    stem prefix has no PLAN.
``event_gap``
    The events file has a missing or duplicated ``seq`` number.

Events file shape: a JSON list of objects each carrying an integer
``seq`` (or ``id``), or ``{"events": [...]}`` wrapping such a list.
Anything else is malformed input (exit 2).

Output is ``{anomalies, diagnosis}`` with ``diagnosis`` always ``[]``.
Exit codes: 0 = no anomalies, 1 = anomalies listed, 2 = usage error,
missing root, or malformed events file.  ``--self-test`` builds
tempfile fixtures and exits 0 iff its expectations hold.  Stdlib
only, deterministic sorted JSON, no network.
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

CODES = ("event_gap", "orphan_artifact", "plan_without_summary", "stale_state")

PHASE_DIR_RE = re.compile(r"^(\d+)(?:[-_].*)?$")
ROADMAP_PHASE_RE = re.compile(r"(?:###\s+Phase\s+|[-*]\s+\[[ xX]\]\s+Phase\s+)(\d+)")
STATE_PHASE_NUM_RE = re.compile(r"\bPhase\s+(\d+)\b|phases/(\d+)(?:[-_/]|$)")
STATE_PHASE_DIR_RE = re.compile(r"phases/(\d+)[-_][^\s\"'`\)\]\},;>:#]*")

_KNOWN_SUFFIXES = (
    "PLAN.MD",
    "SUMMARY.MD",
    "VALIDATION.MD",
    "VERIFICATION.MD",
    "CONTEXT.MD",
    "REQUIREMENTS.MD",
    "UAT.MD",
    "AUDIT.MD",
    "AUDIT-EVIDENCE.MD",
)
_EVIDENCE_KINDS = ("SUMMARY", "VALIDATION", "VERIFICATION", "UAT")


class ForensicsError(Exception):
    """Malformed events input: exit 2."""


def _rel(path: Path, base: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return path.as_posix()


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _anomaly(code: str, path: str, detail: str) -> dict[str, Any]:
    return {"code": code, "detail": detail, "path": path}


def _stem_kind(name: str) -> tuple[str, str] | None:
    """Split ``15-01-PLAN.md`` into (``15-01``, ``PLAN``); bare names too."""
    upper = name.upper()
    for kind in _EVIDENCE_KINDS + ("PLAN",):
        suffix = f"{kind}.MD"
        if upper == suffix:
            return ("", kind)
        if upper.endswith(f"-{suffix}"):
            return (name[: -(len(suffix) + 1)], kind)
    return None


def _is_known(name: str) -> bool:
    return name.upper().endswith(_KNOWN_SUFFIXES)


def _phase_numbers(roadmap_text: str) -> set[int]:
    return {int(n) for n in ROADMAP_PHASE_RE.findall(roadmap_text)}


def _state_phase_numbers(state_text: str) -> set[int]:
    nums: set[int] = set()
    for group_a, group_b in STATE_PHASE_NUM_RE.findall(state_text):
        nums.add(int(group_a or group_b))
    return nums


def _check_phases(planning: Path, root: Path) -> list[dict[str, Any]]:
    anomalies: list[dict[str, Any]] = []
    if not planning.is_dir():
        return [
            _anomaly(
                "stale_state",
                _rel(planning / "STATE.md", root),
                "planning directory is missing",
            )
        ]
    phases_dir = planning / "phases"
    phase_dirs: dict[int, Path] = {}
    if phases_dir.is_dir():
        for entry in sorted(phases_dir.iterdir(), key=lambda p: p.name):
            match = PHASE_DIR_RE.match(entry.name)
            if match and entry.is_dir():
                phase_dirs[int(match.group(1))] = entry

    # STATE staleness vs. the phase tree / ROADMAP view.
    roadmap_text = _read(planning / "ROADMAP.md")
    tree_max = max(list(phase_dirs) + sorted(_phase_numbers(roadmap_text)), default=None)
    state_path = planning / "STATE.md"
    state_rel = _rel(state_path, root)
    if tree_max is not None and not state_path.is_file():
        anomalies.append(
            _anomaly(
                "stale_state",
                state_rel,
                f"STATE.md missing while phase {tree_max} exists in the tree",
            )
        )
    elif state_path.is_file():
        state_text = _read(state_path)
        mentioned = _state_phase_numbers(state_text)
        dangling = sorted({int(n) for n in STATE_PHASE_DIR_RE.findall(state_text)} - set(phase_dirs))
        if dangling:
            anomalies.append(
                _anomaly(
                    "stale_state",
                    state_rel,
                    "STATE.md references missing phase directories: " + ", ".join(str(n) for n in dangling),
                )
            )
        state_max = max(mentioned, default=None)
        if tree_max is not None and (state_max is None or state_max < tree_max):
            anomalies.append(
                _anomaly(
                    "stale_state",
                    state_rel,
                    f"STATE.md latest phase {state_max} is behind tree phase {tree_max}",
                )
            )

    # Per-phase artifact pairing / orphans.
    for num in sorted(phase_dirs):
        phase_dir = phase_dirs[num]
        files = sorted(
            (p for p in phase_dir.iterdir() if p.is_file()),
            key=lambda p: p.name,
        )
        kinds: dict[tuple[str, str], Path] = {}
        for path in files:
            split = _stem_kind(path.name)
            if split is not None:
                kinds.setdefault(split, path)
            if not _is_known(path.name):
                anomalies.append(
                    _anomaly(
                        "orphan_artifact",
                        _rel(path, root),
                        "file matches no known phase artifact suffix",
                    )
                )
        for (stem, kind), path in sorted(kinds.items()):
            if kind == "PLAN" and (stem, "SUMMARY") not in kinds:
                anomalies.append(
                    _anomaly(
                        "plan_without_summary",
                        _rel(path, root),
                        "PLAN artifact has no matching SUMMARY artifact",
                    )
                )
            elif kind in _EVIDENCE_KINDS and (stem, "PLAN") not in kinds:
                # CONTEXT/REQUIREMENTS-style bare artifacts with no plan
                # stem are not evidence kinds, so they never land here.
                anomalies.append(
                    _anomaly(
                        "orphan_artifact",
                        _rel(path, root),
                        f"{kind} artifact has no matching PLAN artifact",
                    )
                )
    return anomalies


def parse_events(raw: object) -> list[int]:
    """Return the sorted ``seq`` numbers from a parsed events payload."""
    if isinstance(raw, dict):
        raw = raw.get("events")
    if not isinstance(raw, list):
        raise ForensicsError("events payload must be a list or {events: [...]}")
    seqs: list[int] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ForensicsError("each event must be a JSON object")
        seq = item.get("seq", item.get("id"))
        if isinstance(seq, bool) or not isinstance(seq, int):
            raise ForensicsError("each event must carry an integer seq")
        seqs.append(seq)
    return seqs


def _check_events(events_path: Path, label: str) -> list[dict[str, Any]]:
    try:
        raw = json.loads(events_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ForensicsError(f"unreadable events file: {exc}") from exc
    seqs = parse_events(raw)
    anomalies: list[dict[str, Any]] = []
    seen: set[int] = set()
    for seq in sorted(seqs):
        if seq in seen:
            anomalies.append(
                _anomaly(
                    "event_gap",
                    label,
                    f"duplicate event seq {seq}",
                )
            )
        seen.add(seq)
    if seen:
        for missing in range(min(seen), max(seen) + 1):
            if missing not in seen:
                anomalies.append(
                    _anomaly(
                        "event_gap",
                        label,
                        f"missing event seq {missing}",
                    )
                )
    return anomalies


def check_root(root: Path, events_path: Path | None = None, events_label: str | None = None) -> dict[str, Any]:
    """Run all forensic checks; ``diagnosis`` is always empty."""
    anomalies = _check_phases(root / ".planning", root)
    if events_path is not None:
        anomalies.extend(_check_events(events_path, events_label or str(events_path)))
    anomalies.sort(key=lambda a: (a["code"], a["path"], a["detail"]))
    return {"anomalies": anomalies, "diagnosis": []}


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


_CLEAN_FILES = {
    ".planning/ROADMAP.md": "# R\n\n- [x] Phase 1: Alpha\n- [x] Phase 2: Beta\n",
    ".planning/STATE.md": "# State\n\nCurrent: Phase 2 (`.planning/phases/02-beta/`)\n",
    ".planning/phases/01-alpha/01-01-PLAN.md": "plan\n",
    ".planning/phases/01-alpha/01-01-SUMMARY.md": "summary\n",
    ".planning/phases/02-beta/02-01-PLAN.md": "plan\n",
    ".planning/phases/02-beta/02-01-SUMMARY.md": "summary\n",
    ".planning/phases/02-beta/CONTEXT.md": "ctx\n",
}


def _self_test() -> int:
    failures: list[str] = []

    def expect(cond: bool, label: str) -> None:
        if not cond:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)

        clean = base / "clean"
        for rel, text in _CLEAN_FILES.items():
            _write(clean, rel, text)
        events = base / "events.json"
        events.write_text(json.dumps([{"seq": 1}, {"seq": 2}, {"seq": 3}]), encoding="utf-8")
        res = check_root(clean, events, "events.json")
        expect(res == {"anomalies": [], "diagnosis": []}, "clean: no anomalies")

        dirty = base / "dirty"
        for rel, text in _CLEAN_FILES.items():
            _write(dirty, rel, text)
        # Stale STATE (mentions only phase 1), an unpaired PLAN, an orphan.
        _write(dirty, ".planning/STATE.md", "# State\n\nCurrent: Phase 1 (`.planning/phases/01-alpha/`)\n")
        _write(dirty, ".planning/phases/03-gamma/03-01-PLAN.md", "plan\n")
        _write(dirty, ".planning/phases/03-gamma/stray-notes.md", "stray\n")
        _write(
            dirty, ".planning/ROADMAP.md", "# R\n\n- [x] Phase 1: Alpha\n- [x] Phase 2: Beta\n- [ ] Phase 3: Gamma\n"
        )
        bad_events = base / "bad-events.json"
        bad_events.write_text(json.dumps([{"seq": 1}, {"seq": 2}, {"seq": 2}, {"seq": 4}]), encoding="utf-8")
        res = check_root(dirty, bad_events, "bad-events.json")
        codes = [a["code"] for a in res["anomalies"]]
        expect(
            codes == ["event_gap", "event_gap", "orphan_artifact", "plan_without_summary", "stale_state"],
            f"dirty: sorted codes (got {codes})",
        )
        expect(res["diagnosis"] == [], "dirty: diagnosis stays empty")
        expect(
            any(
                a["path"] == ".planning/phases/03-gamma/03-01-PLAN.md" and a["code"] == "plan_without_summary"
                for a in res["anomalies"]
            ),
            "dirty: plan_without_summary path",
        )

        for label, argv, want in (
            ("cli-clean", ["--root", str(clean), "--events-file", str(events)], 0),
            ("cli-dirty", ["--root", str(dirty), "--events-file", str(bad_events)], 1),
            ("cli-missing-root", ["--root", str(base / "nope")], 2),
        ):
            proc = subprocess.run(
                [sys.executable, str(script), *argv],
                capture_output=True,
                text=True,
                check=False,
            )
            expect(proc.returncode == want, f"{label}: exits {want}")
            if want in (0, 1):
                try:
                    payload = json.loads(proc.stdout)
                    expect(set(payload) == {"anomalies", "diagnosis"}, f"{label}: JSON shape")
                except (ValueError, TypeError):
                    expect(False, f"{label}: JSON shape")

        malformed = base / "malformed.json"
        malformed.write_text("{nope", encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(script), "--root", str(clean), "--events-file", str(malformed)],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(proc.returncode == 2, "cli-malformed-events: exits 2")

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only workflow forensics over a .planning/ tree; "
        "prints JSON {anomalies, diagnosis} to stdout.",
        epilog="Exit codes: 0 = no anomalies, 1 = anomalies listed, "
        "2 = usage error or malformed events file. "
        "--self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument(
        "--root",
        default=".",
        help="repository root containing .planning/ (default: cwd)",
    )
    parser.add_argument(
        "--events-file",
        default=None,
        help="optional JSON events file ([{seq, ...}] or {events: [...]})",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    root = Path(args.root)
    if not root.is_dir():
        print(
            json.dumps({"error": f"root '{args.root}' does not exist or is not a readable directory"}),
            file=sys.stderr,
        )
        return 2

    events_path = Path(args.events_file) if args.events_file else None
    if events_path is not None and not events_path.is_file():
        print(
            json.dumps({"error": f"events file '{args.events_file}' does not exist"}),
            file=sys.stderr,
        )
        return 2

    try:
        result = check_root(root, events_path, args.events_file)
    except ForensicsError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2

    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["anomalies"] else 0


if __name__ == "__main__":
    sys.exit(main())
