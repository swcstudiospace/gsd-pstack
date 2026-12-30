#!/usr/bin/env python3
"""Validate and normalise a canvas packet; never render a canvas.

Canvas packet (E-P9, ``plugins/pr-review-canvas/`` +
``plugins/docs-canvas/``): this script is the portable packet leg only.
Cursor Canvas rendering is host-conditional -- it does not exist in Omp --
so rendering stays host-side and this script emits JSON only; any leg that
requires live canvas state must degrade to refuse-when-absent host-side.

Packet shape (derived strictly from the two SKILL.md bodies):

    {
      "kind": "pr-review" | "docs",
      "files": [{"path": str, "summary": str}],
      "comments": [{"file": str, "line": int | null,
                    "severity": str, "body": str}],
      "verdict": str | null
    }

Field derivation, from the skill bodies (read-only inputs):

* ``plugins/pr-review-canvas/skills/pr-review-canvas/SKILL.md`` gathers a
  PR diff via ``gh pr diff`` (every file's path, additions, deletions and
  hunks), reorganises changes by reviewer value -- core logic first, then
  wiring & integration, then boilerplate & mechanical -- distils dense
  logic to pseudocode, traces tricky behaviour on a concrete example, and
  calls attention to surprising hunks with a short tag (e.g. "Subtle",
  "Breaking", "Race condition", "Perf") plus a one-sentence explanation.
  That maps to ``kind: "pr-review"``, per-file ``path`` + reviewer-facing
  ``summary``, and per-comment ``file`` / ``line`` / ``severity`` (the
  tag) / ``body`` (the explanation).
* ``plugins/docs-canvas/skills/docs-canvas/SKILL.md`` gathers source
  material (headings, code blocks, diagrams, cross-references), plans an
  overview, table of contents, body sections and references, and renders
  with callouts ("Important", "Warning", "Note", "Deprecated").  That
  maps to ``kind: "docs"`` with the same file/comment fields; severity
  strings are carried through (normalised to lower case), never mapped
  onto an invented enum.

Normalisation: paths are POSIX-normalised (``./a.py`` -> ``a.py``),
strings stripped, files sorted by ``path``, comments sorted by
``(file, line, severity, body)`` with a null line last within a file,
exact duplicate files/comments de-duplicated, and unknown keys rejected
at every level so no caller-supplied field is silently dropped.  The
same path with two different summaries is ambiguous and rejected.
A top-level ``findings`` key on input is accepted and recomputed (so a
previously emitted packet round-trips).

Refs resolved: a comment ``file`` must name a ``files[].path`` in the
same packet.  A comment ref to a non-existent packet file is a
``canvas/dangling-ref`` finding (sorted refs listed) and exit 1; the
normalised packet is still emitted.  Malformed input exits 2 with an
error object on stderr and no packet on stdout.

Duplicate surface: two same-named skills exist --
``plugins/pr-review-canvas/skills/pr-review-canvas/SKILL.md`` and
``plugins/cursor-team-kit/skills/pr-review-canvas/SKILL.md``.
``--check-duplicate-surface`` derives each skill's field set *at runtime*
from its SKILL.md (frontmatter keys plus heading slugs -- no hard-coded
winner, no encoded schema), diffs the two sets, and reports a
``canvas/duplicate-surface`` finding naming the shared skill ``name``,
both surfaces, and the fields unique to each side.  Exit 1 when the
duplication finding fires, else 0.

Output is deterministic JSON (sorted keys, indent 2, no timestamps).
``findings`` is present only when non-empty, so a clean packet
round-trips as the same object.  Without ``--out`` the packet goes to
stdout; nothing else is written.  No network.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

KINDS = ("pr-review", "docs")
TOP_KEYS = {"kind", "files", "comments", "verdict", "findings"}
FILE_KEYS = {"path", "summary"}
COMMENT_KEYS = {"file", "line", "severity", "body"}
DANGLING_REF = "canvas/dangling-ref"
DUPLICATE_SURFACE = "canvas/duplicate-surface"

# The two same-named pr-review-canvas surfaces compared by
# --check-duplicate-surface.  Neither is privileged: both are inputs to
# the runtime-derived diff and the finding names both.
SURFACE_PATHS = (
    "plugins/pr-review-canvas/skills/pr-review-canvas/SKILL.md",
    "plugins/cursor-team-kit/skills/pr-review-canvas/SKILL.md",
)

_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")
_SLUG_TRIM_RE = re.compile(r"[^a-z0-9]+")
_FRONTMATTER_KEY_RE = re.compile(r"^([A-Za-z0-9_\-]+)\s*:")


def _norm_path(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    text = value.strip().replace("\\", "/")
    norm = PurePosixPath(text).as_posix()
    if norm in ("", "."):
        raise ValueError(f"{field} must be a non-empty string")
    return norm


def _norm_str(value: object, field: str, *, required: bool = True) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    text = value.strip()
    if required and not text:
        raise ValueError(f"{field} must be a non-empty string")
    return text


def _validate_files(data: object) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        raise ValueError("files must be a list")
    seen: dict[str, str] = {}
    for index, item in enumerate(data):
        where = f"files[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{where} must be an object")
        unknown = sorted(set(item) - FILE_KEYS)
        if unknown:
            raise ValueError(f"{where} has unknown keys: {', '.join(unknown)}")
        path = _norm_path(item.get("path"), f"{where}.path")
        summary = _norm_str(item.get("summary", ""), f"{where}.summary", required=False)
        if path in seen and seen[path] != summary:
            raise ValueError(f"{where}.path duplicates {path!r} with a different summary")
        seen[path] = summary
    return [{"path": path, "summary": seen[path]} for path in sorted(seen)]


def _validate_comments(data: object) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        raise ValueError("comments must be a list")
    comments: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for index, item in enumerate(data):
        where = f"comments[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{where} must be an object")
        unknown = sorted(set(item) - COMMENT_KEYS)
        if unknown:
            raise ValueError(f"{where} has unknown keys: {', '.join(unknown)}")
        file_ref = _norm_path(item.get("file"), f"{where}.file")
        line = item.get("line")
        if line is not None:
            if isinstance(line, bool) or not isinstance(line, int) or line == 0 or abs(line) != line:
                raise ValueError(f"{where}.line must be a positive integer or null")
        severity = _norm_str(item.get("severity"), f"{where}.severity").lower()
        body = _norm_str(item.get("body"), f"{where}.body")
        key = (file_ref, line, severity, body)
        if key not in seen:
            seen.add(key)
            comments.append({"file": file_ref, "line": line, "severity": severity, "body": body})
    comments.sort(key=lambda c: (c["file"], c["line"] is None, c["line"] or 0, c["severity"], c["body"]))
    return comments


def validate_packet(data: object) -> dict[str, Any]:
    """Return the normalised packet (no findings), or raise ValueError."""
    if not isinstance(data, dict):
        raise ValueError("packet must be a JSON object")
    unknown = sorted(set(data) - TOP_KEYS)
    if unknown:
        raise ValueError(f"packet has unknown keys: {', '.join(unknown)}")
    findings_in = data.get("findings", [])
    if not isinstance(findings_in, list) or not all(isinstance(f, dict) for f in findings_in):
        raise ValueError("packet.findings must be a list of objects")
    kind = _norm_str(data.get("kind"), "kind")
    if kind not in KINDS:
        raise ValueError(f"kind must be one of: {', '.join(KINDS)}")
    verdict = data.get("verdict")
    if verdict is not None:
        verdict = _norm_str(verdict, "verdict", required=False)
    return {
        "kind": kind,
        "files": _validate_files(data.get("files", [])),
        "comments": _validate_comments(data.get("comments", [])),
        "verdict": verdict,
    }


# Spelling aliases: US and UK both used by callers.
normalize_packet = validate_packet
normalise_packet = validate_packet


def find_dangling_refs(packet: dict[str, Any]) -> list[str]:
    """Sorted comment files that name no packet file."""
    known = {entry["path"] for entry in packet["files"]}
    return sorted({c["file"] for c in packet["comments"] if c["file"] not in known})


def build_packet(data: object) -> dict[str, Any]:
    """Validated/normalised packet; dangling refs add a finding."""
    packet = validate_packet(data)
    dangling = find_dangling_refs(packet)
    if dangling:
        packet["findings"] = [
            {
                "id": DANGLING_REF,
                "summary": "comment ref does not resolve to a packet file: " + ", ".join(dangling),
                "refs": dangling,
            }
        ]
    return packet


def _slug(heading: str) -> str:
    return _SLUG_TRIM_RE.sub("-", heading.strip().lower().strip("`")).strip("-")


def skill_fields(text: str) -> tuple[str | None, list[str]]:
    """Derive (frontmatter name, sorted field set) from SKILL.md text.

    Field set = frontmatter keys plus heading slugs, read at runtime
    from the file itself -- nothing about either surface is encoded.
    """
    lines = text.splitlines()
    name: str | None = None
    keys: set[str] = set()
    headings: set[str] = set()
    in_frontmatter = False
    seen_fence = False
    in_code_fence = False
    for raw in lines:
        stripped = raw.strip()
        if stripped.startswith("```") and not in_frontmatter:
            in_code_fence = not in_code_fence
            continue
        if in_code_fence and not in_frontmatter:
            continue
        if stripped == "---":
            if not seen_fence:
                seen_fence = True
                in_frontmatter = True
                continue
            in_frontmatter = False
            continue
        if in_frontmatter:
            match = _FRONTMATTER_KEY_RE.match(raw)
            if match:
                keys.add(match.group(1))
                if match.group(1) == "name":
                    name = raw.split(":", 1)[1].strip().strip("'\"") or None
            continue
        match = _HEADING_RE.match(raw)
        if match:
            slug = _slug(match.group(1))
            if slug:
                headings.add(slug)
    return name, sorted(keys | headings)


def check_duplicate_surface(repo: Path) -> list[dict[str, Any]]:
    """Diff the two same-named pr-review-canvas skills under ``repo``.

    Returns a ``canvas/duplicate-surface`` finding when both surfaces
    exist and declare the same frontmatter ``name``; the finding lists
    both surfaces and the runtime-derived fields unique to each side.
    Neither surface is picked as winner.
    """
    repo = Path(repo)
    surfaces: list[dict[str, Any]] = []
    for rel in SURFACE_PATHS:
        path = repo / rel
        if not path.is_file():
            raise ValueError(f"{rel}: skill surface not found under repo")
        name, fields = skill_fields(path.read_text(encoding="utf-8", errors="replace"))
        surfaces.append({"path": rel, "name": name, "fields": fields})
    first, second = surfaces
    if not first["name"] or first["name"] != second["name"]:
        return []
    only_first = sorted(set(first["fields"]) - set(second["fields"]))
    only_second = sorted(set(second["fields"]) - set(first["fields"]))
    common = sorted(set(first["fields"]) & set(second["fields"]))
    return [
        {
            "id": DUPLICATE_SURFACE,
            "summary": (
                f"two skills named {first['name']!r} define overlapping canvas surfaces; neither is picked as winner"
            ),
            "name": first["name"],
            "surfaces": [first["path"], second["path"]],
            "only_in_first": only_first,
            "only_in_second": only_second,
            "common_fields": common,
        }
    ]


def _load_packet(path: Path | None) -> object:
    if path is None:
        text = sys.stdin.read()
    else:
        text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError("packet input is empty")
    return json.loads(text)


def _emit(payload: dict[str, Any], out: str | None) -> None:
    text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if out:
        out_path = Path(out)
        if str(out_path.parent) not in ("", "."):
            out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    clean = {
        "kind": "pr-review",
        "files": [{"path": "b.py", "summary": "second"}, {"path": "a.py", "summary": "first"}],
        "comments": [{"file": "./a.py", "line": 3, "severity": "Warning", "body": "check"}],
        "verdict": "approve",
    }
    packet = build_packet(clean)
    expect("findings" not in packet, "clean: no findings")
    expect([f["path"] for f in packet["files"]] == ["a.py", "b.py"], "clean: files sorted")
    expect(packet["comments"][0]["file"] == "a.py", "clean: ref normalised")
    expect(packet["comments"][0]["severity"] == "warning", "clean: severity normalised")
    expect(build_packet(packet) == packet, "clean: round-trip idempotent")

    dangling = build_packet({**clean, "comments": [{"file": "nope.py", "line": 1, "severity": "info", "body": "x"}]})
    expect(dangling.get("findings", [{}])[0].get("id") == DANGLING_REF, "dangling: canvas/dangling-ref finding")
    expect(dangling["findings"][0]["refs"] == ["nope.py"], "dangling: refs listed")

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        for rel, body in (
            (
                SURFACE_PATHS[0],
                "---\nname: pr-review-canvas\ndescription: a\n---\n# PR Review Canvas\n\n## Gather the diff\n",
            ),
            (
                SURFACE_PATHS[1],
                "---\nname: pr-review-canvas\ndisable-model-invocation: true\ndescription: b\n---\n# PR Review Canvas\n\n### 1. Fetch PR data\n",
            ),
        ):
            target = repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")
        findings = check_duplicate_surface(repo)
        expect(len(findings) == 1 and findings[0]["id"] == DUPLICATE_SURFACE, "duplicate: finding fires")
        expect("gather-the-diff" in findings[0]["only_in_first"], "duplicate: first-only field derived")
        expect("1-fetch-pr-data" in findings[0]["only_in_second"], "duplicate: second-only field derived")
        expect("name" in findings[0]["common_fields"], "duplicate: common fields derived")

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Validate and normalise a canvas packet (JSON in, JSON out; no rendering).",
    )
    parser.add_argument("--repo", default=".", help="repository root for duplicate-surface check (default: cwd)")
    parser.add_argument("--packet-file", default=None, help="packet JSON file (default: stdin)")
    parser.add_argument("--out", default=None, help="write output JSON to this file instead of stdout")
    parser.add_argument(
        "--check-duplicate-surface",
        action="store_true",
        help="diff the two same-named pr-review-canvas SKILL.md surfaces (runtime-derived) and report canvas/duplicate-surface",
    )
    parser.add_argument("--self-test", action="store_true", help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    try:
        if args.check_duplicate_surface:
            findings = check_duplicate_surface(Path(args.repo).resolve())
            _emit({"findings": findings}, args.out)
            return 1 if findings else 0
        source = Path(args.packet_file) if args.packet_file else None
        packet = build_packet(_load_packet(source))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        sys.stderr.write(json.dumps({"error": str(exc), "error_code": "E-INPUT"}, sort_keys=True) + "\n")
        return 2
    _emit(packet, args.out)
    return 1 if packet.get("findings") else 0


if __name__ == "__main__":
    sys.exit(main())
