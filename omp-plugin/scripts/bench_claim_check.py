#!/usr/bin/env python3
"""Read-only vetting of benchmark claims against evidence files (v6 row 17).

Reads a claims document (``--claims``) and checks every claim names an
evidence artifact that exists under ``--root``.  A claim with no evidence
path, or whose evidence path is missing (or escapes ``--root``), is
``unproven`` — a finding, never a pass (mirrors the benchmark-checklist
rule: answer with evidence from a run, not a guess).

Claims document formats:

- JSON (``.json``): a list, or ``{"claims": [...]}``, of strings or
  objects with ``text``/``claim`` plus ``evidence_path``/``evidence``/
  ``path``.
- Markdown/text: bullet (``-``/``*``/``+``), numbered, or ``Claim:``
  lines.  Evidence is taken from, in order: an ``evidence:`` label, a
  markdown link target, a backticked path-like token, a parenthesised
  path-like token, or a bare path-like token.  If a text document has
  no such lines, each non-empty non-heading line is treated as a claim.

Output is sorted deterministic JSON:
``{"claims": [{"evidence_path": ..., "status": ..., "text": ...}],
"counts": {"evidenced": n, "total": n, "unproven": n}}``.
Exit codes: 0 = every claim evidenced, 1 = unproven claims,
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

BULLET_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)(.*)$")
CLAIM_LABEL_RE = re.compile(r"^\s*claim\s*:\s*(.*)$", re.IGNORECASE)
HEADING_RE = re.compile(r"^\s*#")
EVIDENCE_LABEL_RE = re.compile(
    r"\bevidence(?:_path)?\s*[:=]\s*(?:`([^`]+)`|(\S+))", re.IGNORECASE
)
EVIDENCE_PATH_LABEL_RE = re.compile(
    r"\bevidence\s+path\s*[:=]\s*(?:`([^`]+)`|(\S+))", re.IGNORECASE
)
MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
BACKTICK_RE = re.compile(r"`([^`]+)`")
PAREN_PATH_RE = re.compile(r"\(([^()\s]+)\)")
BARE_PATH_RE = re.compile(r"(?:[A-Za-z0-9_.\-]+/)+[A-Za-z0-9_.\-]+")
KNOWN_SUFFIXES = (".md", ".txt", ".json", ".log", ".csv", ".png", ".svg")


def _clean_path(raw: str) -> str:
    return raw.strip().strip("`").rstrip(".,;)")


def _drop_empty_parens(text: str) -> str:
    """Remove empty ``()`` residue left by excising an evidence marker."""
    text = re.sub(r"\s*\(\s*\)\s*", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" \t—–-(,;|")


def _path_like(token: str) -> str | None:
    token = _clean_path(token)
    if not token or token.startswith(("http://", "https://", "#")):
        return None
    if "/" in token:
        return token
    if token.lower().endswith(KNOWN_SUFFIXES):
        return token
    return None


def _extract_markdown_claim(content: str) -> tuple[str, str | None]:
    """Return ``(text, evidence_path|None)`` for one claim line's content."""
    text = content.strip()
    evidence: str | None = None
    for label_re in (EVIDENCE_LABEL_RE, EVIDENCE_PATH_LABEL_RE):
        match = label_re.search(text)
        if match:
            evidence = _clean_path(match.group(1) or match.group(2) or "")
            text = (text[: match.start()] + text[match.end():]).strip()
            text = _drop_empty_parens(text)
            break
    if evidence is None:
        for match in MD_LINK_RE.finditer(text):
            found = _path_like(match.group(1))
            if found:
                evidence = found
                text = (text[: match.start()] + text[match.end():]).strip()
                text = _drop_empty_parens(text)
                break
    if evidence is None:
        for match in BACKTICK_RE.finditer(text):
            evidence = _path_like(match.group(1))
            if evidence:
                break
    if evidence is None:
        for match in PAREN_PATH_RE.finditer(text):
            evidence = _path_like(match.group(1))
            if evidence:
                break
    if evidence is None:
        match = BARE_PATH_RE.search(text)
        if match:
            evidence = _clean_path(match.group(0))
    return text, evidence


def parse_claims_text(text: str) -> list[tuple[str, str | None]]:
    """Parse markdown/text claims into ``(text, evidence_path|None)`` pairs."""
    claims: list[tuple[str, str | None]] = []
    plain = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped in ("---", "***", "___"):
            continue
        bullet = BULLET_RE.match(line)
        labelled = CLAIM_LABEL_RE.match(line)
        if bullet:
            claims.append(_extract_markdown_claim(bullet.group(1)))
        elif labelled:
            claims.append(_extract_markdown_claim(labelled.group(1)))
        elif not HEADING_RE.match(line):
            plain.append(stripped)
    if not claims:
        claims = [_extract_markdown_claim(line) for line in plain]
    return [(t, e) for t, e in claims if t]


def parse_claims_json(raw: object) -> list[tuple[str, str | None]]:
    """Parse a decoded JSON claims payload into ``(text, evidence)`` pairs."""
    if isinstance(raw, dict):
        raw = raw.get("claims")
    if not isinstance(raw, list):
        raise ValueError("claims JSON must be a list or an object with a 'claims' list")
    claims: list[tuple[str, str | None]] = []
    for item in raw:
        if isinstance(item, str):
            claims.append((item.strip(), None))
            continue
        if not isinstance(item, dict):
            raise ValueError("each claim must be a string or an object")
        text = item.get("text", item.get("claim"))
        if not isinstance(text, str) or not text.strip():
            raise ValueError("each claim object needs a non-empty 'text'/'claim' string")
        evidence: str | None = None
        for key in ("evidence_path", "evidence", "path"):
            value = item.get(key)
            if value is None:
                continue
            if not isinstance(value, str):
                raise ValueError(f"claim evidence '{key}' must be a string or null")
            evidence = value.strip() or None
            break
        claims.append((text.strip(), evidence))
    return [(t, e) for t, e in claims if t]


def load_claims(path: Path) -> list[tuple[str, str | None]]:
    """Load claims from ``path`` (JSON by suffix, else markdown/text)."""
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        try:
            raw = json.loads(text)
        except ValueError as exc:
            raise ValueError(f"malformed claims JSON: {exc}") from exc
        return parse_claims_json(raw)
    return parse_claims_text(text)


def _evidenced(root: Path, evidence_path: str | None) -> bool:
    if not evidence_path:
        return False
    candidate = Path(evidence_path)
    if not candidate.is_absolute():
        candidate = root / candidate
    try:
        resolved = candidate.resolve()
        root_resolved = root.resolve()
        resolved.relative_to(root_resolved)
    except (RuntimeError, ValueError):
        return False
    return resolved.is_file()


def check_claims(root: Path, claims_path: Path) -> dict[str, Any]:
    """Return the bench-claim-check payload for one claims document."""
    pairs = load_claims(claims_path)
    claims = []
    for text, evidence in pairs:
        claims.append(
            {
                "evidence_path": evidence,
                "status": "evidenced" if _evidenced(root, evidence) else "unproven",
                "text": text,
            }
        )
    evidenced = sum(1 for c in claims if c["status"] == "evidenced")
    return {
        "claims": claims,
        "counts": {
            "evidenced": evidenced,
            "total": len(claims),
            "unproven": len(claims) - evidenced,
        },
    }


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _fixture(
    tmp: Path, name: str, claims_text: str, evidence_files: list[str]
) -> tuple[Path, Path]:
    root = tmp / name
    root.mkdir(parents=True, exist_ok=True)
    for rel in evidence_files:
        _write(root, rel, "evidence\n")
    claims = _write(root, "claims.md", claims_text)
    return root, claims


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

        clean_root, clean_claims = _fixture(
            tmp, "clean",
            "# Claims\n\n"
            "- Export is 30% faster at p50 (evidence: `runs/export.log`)\n"
            "- Import median 41 ms over 7 runs [evidence](runs/import.log)\n",
            ["runs/export.log", "runs/import.log"],
        )
        result = check_claims(clean_root, clean_claims)
        expect(result["counts"] == {"evidenced": 2, "total": 2, "unproven": 0},
               "clean: counts")
        expect([c["status"] for c in result["claims"]]
               == ["evidenced", "evidenced"], "clean: statuses")
        expect(result["claims"][0]["evidence_path"] == "runs/export.log",
               "clean: labelled evidence path")
        expect(result["claims"][0]["text"]
               == "Export is 30% faster at p50", "clean: labelled text stripped")
        expect(check_claims(clean_root, clean_claims) == result,
               "clean: deterministic on re-run")
        ok = run_cli("--root", str(clean_root), "--claims", str(clean_claims))
        expect(ok.returncode == 0, "cli-clean: exits 0")
        try:
            expect(json.loads(ok.stdout) == result, "cli-clean: JSON shape")
        except ValueError:
            expect(False, "cli-clean: JSON shape")

        dirty_root, dirty_claims = _fixture(
            tmp, "dirty",
            "- Export is 30% faster (evidence: `runs/missing.log`)\n"
            "- Import got faster\n"
            "- Search p50 12 ms (evidence: `runs/search.log`)\n",
            ["runs/search.log"],
        )
        dirty = check_claims(dirty_root, dirty_claims)
        expect(dirty["counts"] == {"evidenced": 1, "total": 3, "unproven": 2},
               "dirty: counts")
        expect([c["status"] for c in dirty["claims"]]
               == ["unproven", "unproven", "evidenced"], "dirty: statuses")
        expect(dirty["claims"][0]["evidence_path"] == "runs/missing.log",
               "dirty: missing evidence path kept")
        expect(dirty["claims"][1]["evidence_path"] is None,
               "dirty: no evidence path is null")
        expect(run_cli("--root", str(dirty_root),
                       "--claims", str(dirty_claims)).returncode == 1,
               "cli-dirty: exits 1")

        json_claims = _write(
            clean_root, "claims.json",
            json.dumps([
                {"text": "JSON claim", "evidence_path": "runs/export.log"},
                {"claim": "JSON unproven", "evidence": None},
            ]),
        )
        json_result = check_claims(clean_root, json_claims)
        expect(json_result["counts"]
               == {"evidenced": 1, "total": 2, "unproven": 1},
               "json: counts")

        expect(run_cli("--root", str(clean_root),
                       "--claims", str(tmp / "nope.md")).returncode == 2,
               "cli-missing-claims: exits 2")
        expect(run_cli("--root", str(tmp / "nope"),
                       "--claims", str(clean_claims)).returncode == 2,
               "cli-missing-root: exits 2")
        expect(run_cli("--root", str(clean_root)).returncode == 2,
               "cli-no-claims: exits 2")
        bad = _write(clean_root, "bad.json", "not json\n")
        expect(run_cli("--root", str(clean_root),
                       "--claims", str(bad)).returncode == 2,
               "cli-malformed-json: exits 2")
        empty = _write(clean_root, "empty.md", "# Claims\n")
        expect(run_cli("--root", str(clean_root),
                       "--claims", str(empty)).returncode == 2,
               "cli-empty-claims: exits 2")
    return 1 if failures else 0


def _usage_error(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only check that every benchmark claim names "
        "evidence that exists under --root; prints JSON to stdout.",
        epilog="Exit codes: 0 = every claim evidenced, 1 = unproven "
        "claims, 2 = usage error or malformed claims file. "
        "--self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument("--claims", default=None,
                        help="benchmark claims document (required)")
    parser.add_argument("--root", default=None,
                        help="repo root evidence paths resolve under (required)")
    parser.add_argument("--self-test", action="store_true",
                        help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if not args.claims:
        parser.error("--claims is required")
    if not args.root:
        parser.error("--root is required")
    root = Path(args.root)
    if not root.is_dir():
        return _usage_error(
            f"--root '{root.as_posix()}' does not exist or is not a directory"
        )
    claims_path = Path(args.claims)
    if not claims_path.is_file():
        return _usage_error(
            f"claims file '{claims_path.as_posix()}' does not exist"
        )
    try:
        result = check_claims(root, claims_path)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return _usage_error(f"cannot read claims: {exc}")
    if result["counts"]["total"] == 0:
        return _usage_error("claims file contains no claims")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["counts"]["unproven"] else 0


if __name__ == "__main__":
    sys.exit(main())
