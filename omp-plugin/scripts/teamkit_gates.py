#!/usr/bin/env python3
"""Static teamkit gates for the cursor-team-kit crossovers (E-P4).

Three static legs over caller-supplied input only. This script never
edits files, never runs gh, and never runs a compiler.

Input JSON object:
  changed_files: list of objects with string path and text (whole file text)
  ci_status: caller-supplied gh-shaped CI payload (object, list, or
    string); absent means no CI evidence either way
  done_predicate: the task done predicate, a required non-empty string

Output JSON object:
  findings: list of {id, severity, file, summary}, sorted by
    (file, line, id); line numbers are named inside summary
  gates: {deslop, compiler, verify_this} booleans

Gate semantics:
  deslop is False when any comment-debt finding exists. Deslop
  findings are warn-severity only (the judgement is the fuzziest rule
  in cursor-team-kit), so they never change the exit code.
  compiler is False when ci_status reports a failure.
  verify_this is False when done_predicate is missing or blank.
Exit code is 1 when compiler or verify_this fails, 0 otherwise,
and 2 for invalid input. Output is deterministic: no timestamps.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, TypeGuard

MARKERS = (
    (re.compile(r"\bTODO\b", re.IGNORECASE), "deslop/todo-marker", "TODO"),
    (re.compile(r"\bFIXME\b", re.IGNORECASE), "deslop/fixme-marker", "FIXME"),
    (re.compile(r"\bHACK\b", re.IGNORECASE), "deslop/hack-marker", "HACK"),
    (re.compile(r"\bXXX\b", re.IGNORECASE), "deslop/xxx-marker", "XXX"),
)

_CODE_KEYWORD = re.compile(
    r"^(return|raise|yield|await|import|from|def|class|if|elif|else|for|"
    r"while|with|const|let|var|func|package|go|defer|switch|case|break|"
    r"continue|pass|print|echo|throw|new|delete)\b"
)
_SHORT_IMPORT = re.compile(r"^(import|from)\s+[\w.]+\s*(\bimport\b\s+[\w., ]+)?$")
_ASSIGNMENT = re.compile(r"^[A-Za-z_][\w.\[\]]*\s*[+\-*/%]?=(?![=>])\s*\S")
_CALL = re.compile(r"^[A-Za-z_][\w.]*\s*\(.*\)\s*;?\s*$")
_CLOSER = re.compile(r"^[}\])]+;?\s*$")
_PY_HEADER = re.compile(r"^(if|elif|else|for|while|with|def|class)\b.*:\s*$")
_CODE_PUNCT = frozenset("=;()[]{}")


def _comment_parts(line: str, in_block: bool) -> tuple[list[str], bool]:
    """Comment portions of one line (parts keep block-comment lines split)."""
    if line.lstrip().startswith("#!"):
        return [], in_block
    parts: list[str] = []
    rest = line
    while rest:
        if in_block:
            end = rest.find("*/")
            if end == -1:
                parts.append(rest)
                break
            parts.append(rest[:end])
            rest = rest[end + 2 :]
            in_block = False
            continue
        best_idx = -1
        best_tok = ""
        found: list[tuple[int, str]] = []
        for tok in ("//", "#", "/*", "--"):
            start = 0
            while True:
                idx = rest.find(tok, start)
                if idx == -1:
                    break
                if tok == "//" and idx > 0 and rest[idx - 1] == ":":
                    start = idx + 2
                    continue
                if tok == "--" and idx > 0 and not rest[idx - 1].isspace():
                    start = idx + 2
                    continue
                break
            if idx != -1:
                found.append((idx, tok))
        if not found:
            break
        best_idx, best_tok = min(found)
        after = rest[best_idx + len(best_tok) :]
        if best_tok == "/*":
            in_block = True
            rest = after
            continue
        parts.append(after)
        break
    cleaned: list[str] = []
    for part in parts:
        text = part.strip()
        if text.startswith("*") and not text.startswith("*/"):
            text = text[1:].strip()
        cleaned.append(text)
    return cleaned, in_block


def _looks_like_code(text: str) -> bool:
    """True when a comment body reads as commented-out code, not prose."""
    s = text.strip()
    if not s or s.startswith(("http://", "https://")):
        return False
    if _SHORT_IMPORT.match(s):
        return True
    if _ASSIGNMENT.match(s) or _CALL.match(s):
        return True
    if _CLOSER.match(s) or _PY_HEADER.match(s):
        return True
    if _CODE_KEYWORD.match(s) and not _CODE_PUNCT.isdisjoint(s):
        return True
    return s.endswith(";") and ("(" in s or "=" in s)


def _deslop_findings(changed_files: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Warn-only comment-debt findings over caller-supplied file texts."""
    findings: list[dict[str, Any]] = []
    for entry in changed_files:
        path = entry["path"]
        text = entry["text"]
        in_block = False
        for lineno, line in enumerate(text.splitlines(), 1):
            parts, in_block = _comment_parts(line, in_block)
            if not parts:
                continue
            joined = " ".join(parts)
            hit = False
            for pattern, fid, word in MARKERS:
                if pattern.search(joined):
                    hit = True
                    findings.append(
                        {
                            "id": fid,
                            "severity": "warn",
                            "file": path,
                            "summary": f"line {lineno}: {word} marker in comment",
                            "_line": lineno,
                        }
                    )
            if hit:
                continue
            if any(_looks_like_code(part) for part in parts):
                findings.append(
                    {
                        "id": "deslop/commented-out-code",
                        "severity": "warn",
                        "file": path,
                        "summary": f"line {lineno}: commented-out code in comment",
                        "_line": lineno,
                    }
                )
    return findings


_FAILURE_WORDS = (
    "fail",
    "error",
    "cancel",
    "timed_out",
    "timed out",
    "action_required",
    "startup_failure",
    "negative",
)


def _is_failure_text(value: object) -> TypeGuard[str]:
    if not isinstance(value, str):
        return False
    lowered = value.strip().lower()
    return any(word in lowered for word in _FAILURE_WORDS)


def _node_name(node: dict[str, Any]) -> str:
    for key in ("name", "workflow", "check", "job"):
        value = node.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    context = node.get("context")
    if isinstance(context, dict):
        return _node_name(context)
    return ""


def _fail_summary(name: str, indicator: str) -> str:
    if name:
        return f"CI check '{name}' failed ({indicator})"
    return f"CI status reports failure ({indicator})"


def _ci_failures(node: object) -> list[str]:
    """Failure summaries from a gh-shaped ci_status value, in input order."""
    if isinstance(node, str):
        text = node.strip()
        return [f"CI status reports failure ({text})"] if _is_failure_text(text) else []
    if isinstance(node, list):
        out: list[str] = []
        for item in node:
            out.extend(_ci_failures(item))
        return out
    if not isinstance(node, dict):
        return []
    name = _node_name(node)
    for key in ("conclusion", "bucket", "result"):
        value = node.get(key)
        if isinstance(value, str) and value.strip():
            if _is_failure_text(value):
                return [_fail_summary(name, f"{key}={value.strip()}")]
            return []
    if node.get("failed") is True:
        return [_fail_summary(name, "failed=true")]
    if node.get("success") is False:
        return [_fail_summary(name, "success=false")]
    for key in ("state", "status"):
        value = node.get(key)
        if _is_failure_text(value):
            return [_fail_summary(name, f"{key}={value.strip()}")]
    out = []
    child_keys = ("jobs", "checks", "steps", "statusCheckRollup", "suites", "nodes")
    for key in child_keys:
        if key in node:
            out.extend(_ci_failures(node[key]))
    for key in sorted(node):
        if key not in child_keys and isinstance(node[key], (dict, list)):
            out.extend(_ci_failures(node[key]))
    return out


def evaluate(payload: object) -> dict[str, Any]:
    """Run all three static gates over one caller-supplied input object."""
    if not isinstance(payload, dict):
        raise ValueError("input must be a JSON object")
    changed = payload.get("changed_files")
    if changed is None:
        changed = []
    if not isinstance(changed, list) or any(
        not isinstance(e, dict) or not isinstance(e.get("path"), str) or not isinstance(e.get("text"), str)
        for e in changed
    ):
        raise ValueError("changed_files must be a list of {path, text} objects")
    deslop = _deslop_findings(changed)
    findings = list(deslop)
    failures = _ci_failures(payload.get("ci_status"))
    for summary in failures:
        findings.append(
            {
                "id": "compiler/ci-failure",
                "severity": "error",
                "file": "",
                "summary": summary,
                "_line": 0,
            }
        )
    predicate = payload.get("done_predicate")
    verify_ok = isinstance(predicate, str) and bool(predicate.strip())
    if not verify_ok:
        findings.append(
            {
                "id": "verify-this/missing-done-predicate",
                "severity": "error",
                "file": "",
                "summary": "done_predicate is missing or empty; verify_this requires a non-empty done predicate",
                "_line": 0,
            }
        )
    gates = {
        "deslop": not deslop,
        "compiler": not failures,
        "verify_this": verify_ok,
    }
    ordered = sorted(
        findings,
        key=lambda f: (f["file"], f["_line"], f["id"], f["summary"]),
    )
    seen: set[tuple[str, str, str, str]] = set()
    clean: list[dict[str, str]] = []
    for finding in ordered:
        key = (finding["id"], finding["severity"], finding["file"], finding["summary"])
        if key in seen:
            continue
        seen.add(key)
        clean.append(
            {
                "id": finding["id"],
                "severity": finding["severity"],
                "file": finding["file"],
                "summary": finding["summary"],
            }
        )
    return {"findings": clean, "gates": gates}


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    dirty = {
        "changed_files": [
            {"path": "src/a.py", "text": "# TODO: remove this\nx = 1\n# y = old_value\n"},
            {"path": "src/b.js", "text": "// FIXME: broken\n// const total = compute();\n/* HACK: shim */\n"},
        ],
        "ci_status": {"conclusion": "success"},
        "done_predicate": "focused tests pass",
    }
    result = evaluate(dirty)
    ids = {f["id"] for f in result["findings"]}
    expect(
        {"deslop/todo-marker", "deslop/fixme-marker", "deslop/hack-marker", "deslop/commented-out-code"}.issubset(ids),
        "planted comment-debt yields named deslop ids",
    )
    expect(
        all(f["severity"] == "warn" for f in result["findings"])
        and result["gates"] == {"deslop": False, "compiler": True, "verify_this": True},
        "deslop findings are warn-only and fail only the deslop gate",
    )
    expect(evaluate(dirty) == result, "deterministic: evaluate twice is identical")

    clean_payload = {
        "changed_files": [
            {
                "path": "src/a.py",
                "text": "# Compute the total for display.\ndef total(items):\n    return sum(items)\n",
            },
        ],
        "ci_status": [{"name": "build", "state": "COMPLETED", "conclusion": "SUCCESS"}],
        "done_predicate": "focused tests pass",
    }
    clean_result = evaluate(clean_payload)
    expect(
        clean_result["findings"] == []
        and clean_result["gates"] == {"deslop": True, "compiler": True, "verify_this": True},
        "clean fixture passes all gates with no findings",
    )
    bad_ci = dict(clean_payload)
    bad_ci["ci_status"] = [
        {"name": "build", "conclusion": "FAILURE"},
        {"name": "lint", "conclusion": "SUCCESS"},
    ]
    ci_result = evaluate(bad_ci)
    expect(
        ci_result["gates"]["compiler"] is False
        and [f["id"] for f in ci_result["findings"]] == ["compiler/ci-failure"]
        and ci_result["findings"][0]["severity"] == "error"
        and "'build'" in ci_result["findings"][0]["summary"],
        "gh CI-failure payload yields compiler/ci-failure error",
    )

    no_pred = dict(clean_payload, done_predicate="  ")
    pred_result = evaluate(no_pred)
    expect(
        pred_result["gates"]["verify_this"] is False
        and [f["id"] for f in pred_result["findings"]] == ["verify-this/missing-done-predicate"],
        "empty done_predicate fails verify_this gate with named finding",
    )
    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp:

        def run_payload(payload: dict[str, Any], name: str) -> tuple[int, dict[str, Any]]:
            path = Path(tmp) / name
            path.write_text(json.dumps(payload), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(script), "--input", str(path), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            try:
                parsed = json.loads(proc.stdout)
            except ValueError:
                parsed = {}
            return proc.returncode, parsed

        code, parsed = run_payload(clean_payload, "clean.json")
        expect(
            code == 0 and parsed.get("gates", {}).get("deslop") is True,
            "cli clean input exits 0",
        )
        code, parsed = run_payload(dirty, "dirty.json")
        expect(
            code == 0 and parsed.get("gates", {}).get("deslop") is False,
            "cli warn-only deslop debt does not block exit",
        )
        code, parsed = run_payload(bad_ci, "badci.json")
        expect(
            code == 1 and parsed.get("gates", {}).get("compiler") is False,
            "cli compiler failure exits 1",
        )

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Static teamkit gates over caller-supplied JSON input.",
    )
    parser.add_argument(
        "--input",
        default="-",
        help="input JSON file path; - reads stdin (default: -)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="emit JSON output (the default output shape)",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    try:
        raw = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
        result = evaluate(json.loads(raw))
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    gates = result["gates"]
    if not gates["compiler"] or not gates["verify_this"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
