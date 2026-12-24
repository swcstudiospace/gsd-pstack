#!/usr/bin/env python3
"""Read-only completeness check for a verification-skill tree (v6 row 18).

Walks ``--root`` (a skills tree) for skill files and reports, per skill,
whether three things a verification skill needs are present in its
``SKILL.md``: a trigger (frontmatter ``description`` or an explicit
use-when/trigger cue), an evidence rule (an evidence section/label or a
capture-evidence/proof rule), and a done check (a done/completion check
or an end-state-proves-it criterion).  Skills missing any of the three
appear in ``gaps``.

Filenames are matched case-insensitively with same-case literals
(``name.lower() == "skill.md"``) so ``SKILL.md``, ``SKILL.MD`` and
``skill.md`` all count.  Output is sorted deterministic JSON:
``{"entries": [{"has_done_check": ..., "has_evidence_rule": ...,
"has_trigger": ..., "skill": ...}], "gaps": [{"missing": [...],
"skill": ...}]}``.
Exit codes: 0 = every entry complete, 1 = gaps listed,
2 = usage/malformed input.  ``--self-test`` runs tempfile fixtures.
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

TRIGGER_PHRASES = (
    "trigger", "when to use", "use when", "use for",
    "when to reach for", "reach for it",
)
EVIDENCE_PHRASES = (
    "evidence rule", "capture evidence", "capture the evidence",
    "proof standard", "proof standards", "what to capture",
    "observable end state",
)
DONE_PHRASES = (
    "done check", "done-check", "definition of done", "done when",
    "end state proves", "observable end state", "exit criteria",
    "completion check", "proves it works", "end state that proves",
)
HEADING_RE = re.compile(r"^#{1,6}\s+(.*)$", re.MULTILINE)
EVIDENCE_LABEL_RE = re.compile(r"(?:^|\n)\s*(?:\*\*)?evidence\s*(?:\*\*)?\s*[:\-]",
                               re.IGNORECASE)
DONE_HEADING_WORDS = ("done", "completion", "prove", "proof")


def _frontmatter_description(text: str) -> str | None:
    """Return the frontmatter ``description:`` value, or ``None``."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            return None
        match = re.match(r"\s*description\s*:\s*(.*)$", line, re.IGNORECASE)
        if match:
            value = match.group(1).strip().strip("'\"")
            return value or None
    return None


def _has_phrase(text_lower: str, phrases: tuple[str, ...]) -> bool:
    return any(phrase in text_lower for phrase in phrases)


def has_trigger(text: str) -> bool:
    if _frontmatter_description(text):
        return True
    return _has_phrase(text.lower(), TRIGGER_PHRASES)


def has_evidence_rule(text: str) -> bool:
    if EVIDENCE_LABEL_RE.search(text):
        return True
    for match in HEADING_RE.finditer(text):
        if "evidence" in match.group(1).lower():
            return True
    return _has_phrase(text.lower(), EVIDENCE_PHRASES)


def has_done_check(text: str) -> bool:
    text_lower = text.lower()
    if _has_phrase(text_lower, DONE_PHRASES):
        return True
    for match in HEADING_RE.finditer(text):
        heading = match.group(1).lower()
        if any(word in heading for word in DONE_HEADING_WORDS):
            return True
    return False


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _skill_files(root: Path) -> list[Path]:
    files = []
    for path in root.rglob("*"):
        # Same-case comparison: lower() against the lower literal.
        if path.is_file() and path.name.lower() == "skill.md":
            files.append(path)
    return sorted(files, key=lambda p: p.relative_to(root).as_posix())


def check_skills_tree(root: Path) -> dict[str, Any]:
    """Return the verification-map payload for one skills tree."""
    entries: list[dict[str, Any]] = []
    for path in _skill_files(root):
        text = _read_text(path)
        rel_dir = path.parent.relative_to(root)
        skill = root.name if rel_dir.as_posix() == "." else rel_dir.as_posix()
        entries.append(
            {
                "has_done_check": has_done_check(text),
                "has_evidence_rule": has_evidence_rule(text),
                "has_trigger": has_trigger(text),
                "skill": skill,
            }
        )
    entries.sort(key=lambda e: e["skill"])
    gaps = []
    for entry in entries:
        missing = []
        if not entry["has_trigger"]:
            missing.append("trigger")
        if not entry["has_evidence_rule"]:
            missing.append("evidence_rule")
        if not entry["has_done_check"]:
            missing.append("done_check")
        if missing:
            gaps.append({"missing": missing, "skill": entry["skill"]})
    return {"entries": entries, "gaps": gaps}


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _skill_text(name: str, trigger: bool = True, evidence: bool = True, done: bool = True) -> str:
    parts = []
    if trigger:
        parts.append(
            "---\n"
            f"name: {name}\n"
            f"description: \"Verify {name}. Use when driving {name} like a user.\"\n"
            "---\n\n"
        )
    parts.append(f"# Verify {name}\n\nDrive the app like a user.\n\n")
    if evidence:
        parts.append("## Evidence\n\nCapture evidence: the action and "
                     "the resulting state, saved as proof artifacts.\n\n")
    if done:
        parts.append("## Done check\n\nReopen the saved item and confirm "
                     "the observable end state proves it works.\n")
    return "".join(parts)


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: object, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)

        def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, str(script), *args],
                capture_output=True, text=True, check=False,
            )

        clean = tmp / "clean-skills"
        _write(clean, "verify-app/SKILL.md", _skill_text("verify-app"))
        # Lowercase filename must also be discovered (same-case match).
        _write(clean, "verify-cli/skill.md", _skill_text("verify-cli"))
        result = check_skills_tree(clean)
        expect(result["gaps"] == [], "clean: no gaps")
        expect([e["skill"] for e in result["entries"]]
               == ["verify-app", "verify-cli"], "clean: entries sorted")
        expect(all(e["has_trigger"] and e["has_evidence_rule"]
                   and e["has_done_check"] for e in result["entries"]),
               "clean: every entry complete")
        expect(check_skills_tree(clean) == result,
               "clean: deterministic on re-run")
        ok = run_cli("--root", str(clean))
        expect(ok.returncode == 0, "cli-clean: exits 0")
        try:
            expect(json.loads(ok.stdout) == result, "cli-clean: JSON shape")
        except ValueError:
            expect(False, "cli-clean: JSON shape")

        dirty = tmp / "dirty-skills"
        _write(dirty, "verify-app/SKILL.md", _skill_text("verify-app"))
        _write(dirty, "verify-broken/SKILL.md",
               _skill_text("verify-broken", evidence=False, done=False))
        _write(dirty, "verify-quiet/SKILL.md",
               _skill_text("verify-quiet", trigger=False))
        dirty_result = check_skills_tree(dirty)
        expect(dirty_result["gaps"] == [
            {"missing": ["evidence_rule", "done_check"],
             "skill": "verify-broken"},
            {"missing": ["trigger"], "skill": "verify-quiet"},
        ], "dirty: gaps list missing pieces")
        quiet = [e for e in dirty_result["entries"]
                 if e["skill"] == "verify-quiet"][0]
        expect(quiet["has_trigger"] is False
               and quiet["has_evidence_rule"] is True
               and quiet["has_done_check"] is True,
               "dirty: quiet entry booleans")
        expect(run_cli("--root", str(dirty)).returncode == 1,
               "cli-dirty: exits 1")

        expect(run_cli("--root", str(tmp / "nope")).returncode == 2,
               "cli-missing-root: exits 2")
        expect(run_cli().returncode == 2, "cli-no-root: exits 2")
        empty = tmp / "empty-skills"
        empty.mkdir()
        expect(run_cli("--root", str(empty)).returncode == 2,
               "cli-empty-root: exits 2")
    return 1 if failures else 0


def _usage_error(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only check that every skill in a tree has a "
        "trigger, an evidence rule and a done check; prints JSON "
        "to stdout.",
        epilog="Exit codes: 0 = every entry complete, 1 = gaps "
        "listed, 2 = usage error or malformed input (no SKILL.md "
        "entries under --root). --self-test exits 0 on pass, "
        "1 on failure.",
    )
    parser.add_argument("--root", default=None,
                        help="skills tree to scan (required)")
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
    result = check_skills_tree(root)
    if not result["entries"]:
        return _usage_error(
            f"no SKILL.md entries found under root '{root.as_posix()}'"
        )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["gaps"] else 0


if __name__ == "__main__":
    sys.exit(main())
