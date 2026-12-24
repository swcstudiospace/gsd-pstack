#!/usr/bin/env python3
"""Report inventory drift between the pstack source tree and its harness mirror.

The source of truth for the pstack surface is ``plugins/pstack/`` (its
``skills/*/SKILL.md`` entry points and its ``agents/`` files).  The tree
under ``plugins/harness/pstack/claude-code/`` is a non-canonical Claude
Code harness mirror of that same surface (parallel ``skills/`` and
``agents/`` trees).  This script inventories both sides -- ``SKILL.md``
files under ``skills/`` and every regular file under ``agents/`` -- and
diffs the two inventories by relative path and SHA-256 content hash
(``hashlib``).

It only reports.  A path in ``changed`` means "byte-different", never
"wrong": the mirror may be intentionally divergent, and judging that is
a human review call, not this script's.  The script is read-only, never
executes anything in either tree, uses no network, and its JSON output
is deterministic (sorted lists, no timestamps) so two runs on the same
tree are byte-identical.  The diff run always exits 0 -- drift findings
are data in the JSON, not a failure verdict.

Usage:
    harness_drift.py [--repo ROOT] [--source-root DIR] [--mirror-root DIR]
    harness_drift.py --self-test

With no roots given, ``--repo`` (default: cwd) supplies the live
defaults: source ``plugins/pstack``, mirror
``plugins/harness/pstack/claude-code``.  A root may also be a bare
``skills`` or ``agents`` directory; reported paths are always
normalised to ``skills/...`` / ``agents/...`` relative paths.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_SOURCE_REL = Path("plugins/pstack")
DEFAULT_MIRROR_REL = Path("plugins/harness/pstack/claude-code")


def _sha256(path: Path) -> str:
    """Return the hex SHA-256 of a file's raw bytes."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _subtree(root: Path, name: str) -> Path | None:
    """Resolve one inventory subtree (``skills`` or ``agents``) under a root.

    Accepts a plugin root containing the subtree, or the subtree
    directory itself (recognised by name).  Returns None when neither
    exists, so a missing tree simply inventories as empty.
    """
    nested = root / name
    if nested.is_dir():
        return nested
    if root.is_dir() and root.name == name:
        return root
    return None


def inventory(root: Path) -> dict[str, Path]:
    """Map normalised relative paths to files under one root.

    Included: every ``SKILL.md`` below ``<root>/skills/`` and every
    regular file below ``<root>/agents/``.  Keys are POSIX-style
    ``skills/...`` / ``agents/...`` paths relative to the plugin root,
    regardless of whether ``root`` was the plugin root or a bare
    subtree directory.
    """
    found: dict[str, Path] = {}

    skills = _subtree(root, "skills")
    if skills is not None:
        for path in sorted(skills.rglob("SKILL.md")):
            if path.is_file():
                found[f"skills/{path.relative_to(skills).as_posix()}"] = path

    agents = _subtree(root, "agents")
    if agents is not None:
        for path in sorted(agents.rglob("*")):
            if path.is_file():
                found[f"agents/{path.relative_to(agents).as_posix()}"] = path

    return found


def build_diff(source_root: Path, mirror_root: Path) -> dict[str, Any]:
    """Diff the source and mirror inventories; report, never judge.

    Returns ``{only_in_source, only_in_mirror, changed, counts}`` with
    every list sorted by path.  ``changed`` entries carry both sides'
    hex SHA-256 digests; unchanged paths appear only in ``counts``.
    """
    source = inventory(source_root)
    mirror = inventory(mirror_root)

    only_in_source = sorted(source.keys() - mirror.keys())
    only_in_mirror = sorted(mirror.keys() - source.keys())

    changed: list[dict[str, Any]] = []
    unchanged = 0
    for rel in sorted(source.keys() & mirror.keys()):
        source_sha = _sha256(source[rel])
        mirror_sha = _sha256(mirror[rel])
        if source_sha == mirror_sha:
            unchanged += 1
        else:
            changed.append(
                {
                    "path": rel,
                    "source_sha256": source_sha,
                    "mirror_sha256": mirror_sha,
                }
            )

    return {
        "only_in_source": only_in_source,
        "only_in_mirror": only_in_mirror,
        "changed": changed,
        "counts": {
            "source": len(source),
            "mirror": len(mirror),
            "only_in_source": len(only_in_source),
            "only_in_mirror": len(only_in_mirror),
            "changed": len(changed),
            "unchanged": unchanged,
        },
    }


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()

    def write(root: Path, rel: str, text: str) -> None:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        source = base / "source"
        mirror = base / "mirror"

        # One planted one-line drift, one identical skill, one identical
        # agent, one source-only and one mirror-only skill.
        write(source, "skills/alpha/SKILL.md", "alpha\nsecond line\n")
        write(mirror, "skills/alpha/SKILL.md", "alpha\nDIFFERENT line\n")
        write(source, "skills/beta/SKILL.md", "beta\n")
        write(mirror, "skills/beta/SKILL.md", "beta\n")
        write(source, "agents/helper.md", "helper\n")
        write(mirror, "agents/helper.md", "helper\n")
        write(source, "skills/source-only/SKILL.md", "only here\n")
        write(mirror, "skills/mirror-only/SKILL.md", "only there\n")

        diff = build_diff(source, mirror)
        expect(
            [entry["path"] for entry in diff["changed"]] == ["skills/alpha/SKILL.md"],
            "changed: planted one-line drift reports exactly that path",
        )
        expect(
            diff["only_in_source"] == ["skills/source-only/SKILL.md"]
            and diff["only_in_mirror"] == ["skills/mirror-only/SKILL.md"],
            "only-in: source-only and mirror-only paths listed on their sides",
        )
        entry = diff["changed"][0] if diff["changed"] else {}
        expect(
            entry.get("source_sha256")
            == hashlib.sha256(b"alpha\nsecond line\n").hexdigest()
            and entry.get("mirror_sha256")
            == hashlib.sha256(b"alpha\nDIFFERENT line\n").hexdigest(),
            "changed: entry carries both sha256 digests",
        )
        expect(
            diff["counts"]
            == {
                "source": 4,
                "mirror": 4,
                "only_in_source": 1,
                "only_in_mirror": 1,
                "changed": 1,
                "unchanged": 2,
            },
            "counts: totals and buckets add up",
        )
        expect(build_diff(source, mirror) == diff, "deterministic: second diff identical")

        proc = subprocess.run(
            [
                sys.executable,
                str(script),
                "--source-root",
                str(source),
                "--mirror-root",
                str(mirror),
                "--json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        parsed = None
        try:
            parsed = json.loads(proc.stdout)
        except json.JSONDecodeError:
            parsed = None
        expect(
            proc.returncode == 0
            and parsed == diff,
            "cli: exits 0 regardless of drift and prints the diff JSON",
        )

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description=(
            "Report-only inventory diff of pstack SKILL.md/agent files "
            "between the source tree and the harness mirror."
        ),
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="repository root for the default source/mirror paths (default: cwd)",
    )
    parser.add_argument(
        "--source-root",
        "--source",
        dest="source_root",
        default=None,
        help="source plugin root (default: <repo>/plugins/pstack)",
    )
    parser.add_argument(
        "--mirror-root",
        "--mirror",
        dest="mirror_root",
        default=None,
        help=(
            "mirror plugin root "
            "(default: <repo>/plugins/harness/pstack/claude-code)"
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="output JSON (the only output format; accepted for symmetry)",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    repo = Path(args.repo).resolve()
    source_root = (
        Path(args.source_root).resolve()
        if args.source_root
        else repo / DEFAULT_SOURCE_REL
    )
    mirror_root = (
        Path(args.mirror_root).resolve()
        if args.mirror_root
        else repo / DEFAULT_MIRROR_REL
    )

    diff = build_diff(source_root, mirror_root)
    print(json.dumps(diff, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
