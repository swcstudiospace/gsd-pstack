#!/usr/bin/env python3
"""Read-only Nyquist validation-gap audit for one phase directory.

Given a phase directory holding PLAN / SUMMARY / VALIDATION / UAT
artifacts (the gsd-validate-phase input state), build the
requirement-id x evidence matrix and classify every requirement id:

* requirement ids are extracted from the *planning* artifacts --
  files whose name ends in ``PLAN.md`` or ``REQUIREMENTS.md`` --
  with a case-sensitive token pattern (hyphenated ids such as
  ``AC-GATE-1`` / ``E-L1``, plus short numeric ids such as ``P12.1``).
* evidence is searched in the *execution* artifacts -- ``SUMMARY``,
  ``UAT``, ``VALIDATION`` and ``VERIFICATION`` files -- by
  word-boundary mention of the id (``REQ-1`` does not match
  ``REQ-10``).

States (closed set):

``covered``
    The id is attested in a ``VALIDATION``/``VERIFICATION`` artifact.
``unproven``
    The id appears in a ``SUMMARY`` and/or ``UAT`` artifact but in no
    validation artifact: execution is claimed, proof is not.
``gap``
    The id appears in no evidence artifact at all.

Output is ``{phase, checks, gaps}``: ``checks`` is
``[{id, state, evidence}]`` sorted by id (``evidence`` = sorted
evidence filenames mentioning the id) and ``gaps`` is the sorted list
of ids whose state is not ``covered``.  A phase directory with no
planning artifacts yields no checks and no gaps, and is a finding
(exit 1): there is nothing proven about it.

Exit codes: 0 = every check covered (and at least one check exists),
1 = gaps/unproven present (or no checks), 2 = usage error or a
missing/non-directory ``--phase-dir``.  ``--self-test`` builds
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

REQ_ID_RE = re.compile(
    r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+(?:\.\d+)?\b"
    r"|\b[A-Z]\d+(?:\.\d+)?\b"
)

STATES = ("covered", "gap", "unproven")

# NOTE: _kind() uppercases the filename before endswith(), so every
# suffix must be fully uppercase too (.MD, not .md) or nothing matches.
_SOURCE_SUFFIXES = ("PLAN.MD", "REQUIREMENTS.MD")
_VALIDATION_SUFFIXES = ("VALIDATION.MD", "VERIFICATION.MD")
_EXECUTION_SUFFIXES = ("SUMMARY.MD", "UAT.MD")


def extract_requirement_ids(text: str) -> list[str]:
    """Return sorted unique requirement ids mentioned in ``text``."""
    return sorted(set(REQ_ID_RE.findall(text)))


def _kind(name: str) -> str | None:
    """Classify an artifact filename: source/validation/execution."""
    upper = name.upper()
    if upper.endswith(_SOURCE_SUFFIXES):
        return "source"
    if upper.endswith(_VALIDATION_SUFFIXES):
        return "validation"
    if upper.endswith(_EXECUTION_SUFFIXES):
        return "execution"
    return None


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def audit_phase(phase_dir: Path) -> dict[str, Any]:
    """Build the requirement x evidence matrix for ``phase_dir``."""
    sources: dict[str, str] = {}
    evidence: dict[str, str] = {}
    validation_names: set[str] = set()
    for path in sorted(phase_dir.iterdir(), key=lambda p: p.name):
        if not path.is_file():
            continue
        kind = _kind(path.name)
        if kind == "source":
            sources[path.name] = _read(path)
        elif kind in ("validation", "execution"):
            evidence[path.name] = _read(path)
            if kind == "validation":
                validation_names.add(path.name)

    wanted: set[str] = set()
    for text in sources.values():
        wanted.update(extract_requirement_ids(text))

    checks: list[dict[str, Any]] = []
    for req_id in sorted(wanted):
        pattern = re.compile(rf"\b{re.escape(req_id)}\b")
        hits = sorted(
            name for name, text in evidence.items() if pattern.search(text)
        )
        if any(name in validation_names for name in hits):
            state = "covered"
        elif hits:
            state = "unproven"
        else:
            state = "gap"
        checks.append({"evidence": hits, "id": req_id, "state": state})

    gaps = [c["id"] for c in checks if c["state"] != "covered"]
    return {"checks": checks, "gaps": gaps, "phase": phase_dir.name}


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _self_test() -> int:
    failures: list[str] = []

    def expect(cond: bool, label: str) -> None:
        if not cond:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)

        clean = base / "01-clean"
        _write(clean, "01-01-PLAN.md", "# Plan\n\nCovers REQ-1 and REQ-2.\n")
        _write(clean, "01-01-SUMMARY.md", "Done REQ-1, REQ-2.\n")
        _write(clean, "01-VALIDATION.md", "Verified REQ-1 and REQ-2.\n")
        res = audit_phase(clean)
        expect(
            res == {
                "checks": [
                    {"evidence": ["01-01-SUMMARY.md", "01-VALIDATION.md"],
                     "id": "REQ-1", "state": "covered"},
                    {"evidence": ["01-01-SUMMARY.md", "01-VALIDATION.md"],
                     "id": "REQ-2", "state": "covered"},
                ],
                "gaps": [],
                "phase": "01-clean",
            },
            "clean: fully-evidenced matrix",
        )

        gap = base / "02-gap"
        _write(gap, "02-01-PLAN.md", "# Plan\n\nCovers REQ-1 and REQ-3.\n")
        _write(gap, "02-01-SUMMARY.md", "Done REQ-1.\n")
        _write(gap, "02-VERIFICATION.md", "Verified REQ-1.\n")
        res = audit_phase(gap)
        by_id = {c["id"]: c for c in res["checks"]}
        expect(by_id["REQ-1"]["state"] == "covered", "gap: REQ-1 covered")
        expect(
            by_id["REQ-3"] == {"evidence": [], "id": "REQ-3", "state": "gap"},
            "gap: REQ-3 is a gap",
        )
        expect(res["gaps"] == ["REQ-3"], "gap: gaps list")

        unproven = base / "03-unproven"
        _write(unproven, "PLAN.md", "# Plan\n\nCovers REQ-4 and REQ-5.\n")
        _write(unproven, "SUMMARY.md", "Claimed REQ-4.\n")
        _write(unproven, "03-UAT.md", "Observed REQ-5.\n")
        res = audit_phase(unproven)
        by_id = {c["id"]: c for c in res["checks"]}
        expect(by_id["REQ-4"]["state"] == "unproven", "unproven: SUMMARY only")
        expect(by_id["REQ-5"]["state"] == "unproven", "unproven: UAT only")
        expect(res["gaps"] == ["REQ-4", "REQ-5"], "unproven: gaps list")

        empty = base / "04-empty"
        empty.mkdir(parents=True)
        _write(empty, "NOTES.md", "REQ-9 mentioned but not planned.\n")
        res = audit_phase(empty)
        expect(res["checks"] == [] and res["gaps"] == [], "empty: no checks")

        for label, target, want in (
            ("cli-clean", clean, 0),
            ("cli-gap", gap, 1),
            ("cli-unproven", unproven, 1),
            ("cli-empty", empty, 1),
        ):
            proc = subprocess.run(
                [sys.executable, str(script), "--phase-dir", str(target)],
                capture_output=True, text=True, check=False,
            )
            expect(proc.returncode == want, f"{label}: exits {want}")
            try:
                payload = json.loads(proc.stdout)
                expect(
                    set(payload) == {"checks", "gaps", "phase"},
                    f"{label}: JSON shape",
                )
            except (ValueError, TypeError):
                expect(False, f"{label}: JSON shape")

        proc = subprocess.run(
            [sys.executable, str(script), "--phase-dir", str(base / "nope")],
            capture_output=True, text=True, check=False,
        )
        expect(proc.returncode == 2, "cli-missing-dir: exits 2")
        expect(proc.stderr.strip() != "", "cli-missing-dir: error on stderr")

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only Nyquist gap audit for one phase directory; "
        "prints JSON {phase, checks, gaps} to stdout.",
        epilog="Exit codes: 0 = all covered, 1 = gaps/unproven (or no "
        "checks), 2 = usage error or missing phase directory. "
        "--self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument(
        "--phase-dir", default=None,
        help="phase directory holding PLAN/SUMMARY/VALIDATION/UAT artifacts",
    )
    parser.add_argument(
        "--self-test", action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    if not args.phase_dir:
        parser.error("--phase-dir is required (or use --self-test)")

    phase_dir = Path(args.phase_dir)
    if not phase_dir.is_dir():
        print(
            json.dumps(
                {"error": f"phase directory '{args.phase_dir}' does not "
                          "exist or is not a readable directory"}
            ),
            file=sys.stderr,
        )
        return 2

    result = audit_phase(phase_dir)
    print(json.dumps(result, indent=2, sort_keys=True))
    if not result["checks"] or result["gaps"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
