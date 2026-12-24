#!/usr/bin/env python3
"""Read-only PR reviewability check (v6 pr-tidy-check, row 16).

Mirrors the upstream make-pr-easy-to-review skill as a
host-independent, stdlib-only script: it judges one PR fixture
``{title, body, files: [{path, added, deleted}]}`` and reports
reviewability findings. It never touches git or the network.

Blockers (exit 1 when any fire):

* ``too_many_files`` -- file count above the ceiling
  (default 20, override with ``--max-files``).
* ``diff_too_large`` -- total changed lines (added + deleted)
  above the ceiling (default 400, override with ``--max-diff``).
* ``generated_only_diff`` -- a non-empty diff in which every file
  is generated (lockfiles, ``generated/`` or ``__generated__/``
  trees, ``.generated.`` paths, ``.pb.go`` / ``_pb2.py`` /
  ``.min.js`` / ``.min.css`` / ``.map`` outputs, ``.lock`` files).
* ``missing_test_change`` -- a source-code file changed with no
  test-file change anywhere in the diff.

Warnings (reported, but exit stays 0 while no blocker fires --
mirroring cli_agent_lint's blocker/warning split):

* ``missing_title`` -- blank title.
* ``missing_description`` -- blank body.
* ``missing_tldr`` -- non-blank body with no TL;DR/Summary marker.
* ``missing_test_plan`` -- non-blank body that never mentions
  tests, so reviewers cannot see the coverage story.
* ``empty_diff`` -- no files at all.

Path classification is case-insensitive by lowercasing the path
first and comparing only against lowercase literals.

Output (sorted deterministic JSON on stdout)::

    {"counts": {"added": int, "blockers": int, "deleted": int,
                "diff_lines": int, "files": int,
                "generated_files": int, "max_diff_lines": int,
                "max_files": int, "source_files": int,
                "test_files": int, "total": int, "warnings": int},
     "findings": [{"id": str, "severity": str, "summary": str}]}

Exit codes: 0 = no blocker findings, 1 = blockers listed,
2 = usage error or malformed fixture. Errors go to stderr as
JSON; stdout stays empty on exit 2. ``--self-test`` builds
tempfile fixtures and exits 0 iff every expectation holds.
Read-only: the script writes nothing outside ``--self-test``
temp dirs.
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

DEFAULT_MAX_FILES = 20
DEFAULT_MAX_DIFF_LINES = 400

LOCKFILE_NAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
    "cargo.lock", "poetry.lock", "gemfile.lock", "uv.lock",
}
GENERATED_SUFFIXES = (
    ".pb.go", "_pb2.py", ".min.js", ".min.css", ".map",
)
CODE_SUFFIXES = (
    ".py", ".js", ".ts", ".tsx", ".jsx", ".mjs", ".cjs",
    ".go", ".rs", ".java", ".kt", ".rb", ".php", ".swift",
    ".c", ".h", ".cpp", ".cc", ".sh",
)
TLDR_RE = re.compile(r"tl;?dr|\bsummary\b", re.IGNORECASE)
TEST_WORD_RE = re.compile(r"\btests?\b", re.IGNORECASE)


def _finding(finding_id: str, severity: str, summary: str) -> dict[str, str]:
    return {"id": finding_id, "severity": severity, "summary": summary}


def is_generated(path: str) -> bool:
    """True when a (lowercased) path looks machine-generated."""
    lower = path.lower()
    parts = lower.split("/")
    if any(part in ("generated", "__generated__") for part in parts):
        return True
    base = parts[-1] if parts else ""
    if base in LOCKFILE_NAMES or base.endswith(".lock"):
        return True
    if ".generated." in lower or ".generated" == lower[-10:]:
        return True
    return lower.endswith(GENERATED_SUFFIXES)


def is_test(path: str) -> bool:
    """True when a (lowercased) path looks like a test file."""
    lower = path.lower()
    parts = lower.split("/")
    if any(part in ("test", "tests", "__tests__", "spec", "specs")
           for part in parts):
        return True
    base = parts[-1] if parts else ""
    return (
        base.startswith("test_")
        or "_test." in base
        or ".test." in base
        or ".spec." in base
    )


def is_source(path: str) -> bool:
    """True for non-generated, non-test code files."""
    if is_generated(path) or is_test(path):
        return False
    return path.lower().endswith(CODE_SUFFIXES)


def validate_pr(payload: object) -> tuple[str, str, list[dict[str, Any]]]:
    """Return (title, body, files) or raise ValueError if malformed.

    files is a list of {"path": str, "added": int, "deleted": int}.
    Extra keys are ignored; missing or mistyped required keys, a
    blank path, and negative or non-integer counts are malformed.
    Booleans are rejected where integers are required.
    """
    if not isinstance(payload, dict):
        raise ValueError("fixture must be a JSON object")
    for key in ("title", "body", "files"):
        if key not in payload:
            raise ValueError("fixture is missing %r" % key)
    title, body, files = payload["title"], payload["body"], payload["files"]
    if not isinstance(title, str):
        raise ValueError("title must be a string")
    if not isinstance(body, str):
        raise ValueError("body must be a string")
    if not isinstance(files, list):
        raise ValueError("files must be a list")
    checked: list[dict[str, Any]] = []
    for index, entry in enumerate(files):
        where = "files[%d]" % index
        if not isinstance(entry, dict):
            raise ValueError("%s must be an object" % where)
        for key in ("path", "added", "deleted"):
            if key not in entry:
                raise ValueError("%s is missing %r" % (where, key))
        path = entry["path"]
        if not isinstance(path, str) or not path.strip():
            raise ValueError("%s.path must be a non-empty string" % where)
        for key in ("added", "deleted"):
            value = entry[key]
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError("%s.%s must be an integer" % (where, key))
            if 0 > value:
                raise ValueError("%s.%s must not be negative" % (where, key))
        checked.append({"path": path, "added": entry["added"],
                        "deleted": entry["deleted"]})
    return title, body, checked


def check_pr(payload: object, max_files: int = DEFAULT_MAX_FILES,
             max_diff_lines: int = DEFAULT_MAX_DIFF_LINES) -> dict[str, Any]:
    """Return the pr-tidy-check result for one parsed fixture.

    Raise ValueError when the payload is malformed (see
    validate_pr). Findings are sorted by id; counts are exact.
    """
    title, body, files = validate_pr(payload)
    findings: list[dict[str, str]] = []
    added = sum(entry["added"] for entry in files)
    deleted = sum(entry["deleted"] for entry in files)
    diff_lines = added + deleted
    generated = [entry for entry in files if is_generated(entry["path"])]
    tests = [entry for entry in files if is_test(entry["path"])]
    sources = [entry for entry in files if is_source(entry["path"])]

    if not title.strip():
        findings.append(_finding(
            "missing_title", "warning", "PR title is blank"))
    if not body.strip():
        findings.append(_finding(
            "missing_description", "warning", "PR body is blank"))
    else:
        if not TLDR_RE.search(body):
            findings.append(_finding(
                "missing_tldr", "warning",
                "PR body has no TL;DR/Summary marker"))
        if not TEST_WORD_RE.search(body):
            findings.append(_finding(
                "missing_test_plan", "warning",
                "PR body never mentions tests"))
    if not files:
        findings.append(_finding(
            "empty_diff", "warning", "PR changes no files"))
    if len(files) > max_files:
        findings.append(_finding(
            "too_many_files", "blocker",
            "%d files changed, ceiling is %d; consider splitting "
            "the PR" % (len(files), max_files)))
    if diff_lines > max_diff_lines:
        findings.append(_finding(
            "diff_too_large", "blocker",
            "%d changed lines, ceiling is %d; consider splitting "
            "the PR" % (diff_lines, max_diff_lines)))
    if files and len(generated) == len(files):
        findings.append(_finding(
            "generated_only_diff", "blocker",
            "every changed file is generated; there is no "
            "hand-written change to review"))
    if sources and not tests:
        findings.append(_finding(
            "missing_test_change", "blocker",
            "source files changed with no test-file change "
            "alongside them"))

    findings.sort(key=lambda item: item["id"])
    blockers = sum(1 for item in findings if item["severity"] == "blocker")
    warnings = sum(1 for item in findings if item["severity"] == "warning")
    return {
        "counts": {
            "added": added,
            "blockers": blockers,
            "deleted": deleted,
            "diff_lines": diff_lines,
            "files": len(files),
            "generated_files": len(generated),
            "max_diff_lines": max_diff_lines,
            "max_files": max_files,
            "source_files": len(sources),
            "test_files": len(tests),
            "total": len(findings),
            "warnings": warnings,
        },
        "findings": findings,
    }


def _pr(title: str, body: str, files: list[dict[str, Any]]) -> dict[str, Any]:
    return {"title": title, "body": body, "files": files}


def _ids(result: dict[str, Any]) -> set[str]:
    return {item["id"] for item in result["findings"]}


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: object, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    tidy_body = "TL;DR: Adds the widget.\n\nTests: unit tests pass.\n"
    tidy = _pr("Add widget", tidy_body, [
        {"path": "src/widget.py", "added": 40, "deleted": 10},
        {"path": "tests/test_widget.py", "added": 30, "deleted": 0},
    ])
    result = check_pr(tidy)
    expect(result["findings"] == [], "tidy: no findings")
    expect(result["counts"]["diff_lines"] == 80, "tidy: diff lines")
    expect(result["counts"]["source_files"] == 1
           and result["counts"]["test_files"] == 1
           and result["counts"]["generated_files"] == 0,
           "tidy: classification counts")
    expect(result["counts"]["blockers"] == 0, "tidy: no blockers")
    expect(check_pr(tidy) == result, "tidy: deterministic")

    oversized = _pr("Big regen", tidy_body, [
        {"path": "generated/f%02d_pb2.py" % n, "added": 30, "deleted": 0}
        for n in range(21)
    ])
    big = check_pr(oversized)
    expect({"too_many_files", "diff_too_large",
            "generated_only_diff"}.issubset(_ids(big)),
           "oversized: ceiling and generated blockers")
    expect("missing_test_change" not in _ids(big),
           "oversized: no source, no missing-test blocker")
    expect(big["counts"]["files"] == 21
           and big["counts"]["diff_lines"] == 630
           and big["counts"]["generated_files"] == 21,
           "oversized: exact counts")

    source_only = _pr("Add widget", tidy_body, [
        {"path": "SRC/WIDGET.PY", "added": 40, "deleted": 10},
    ])
    lone = check_pr(source_only)
    expect(_ids(lone) == {"missing_test_change"},
           "source-only: missing test blocker, case-insensitive")

    generated_only = _pr("Regen", tidy_body, [
        {"path": "src/widget_pb2.py", "added": 10, "deleted": 2},
    ])
    expect(_ids(check_pr(generated_only)) == {"generated_only_diff"},
           "generated-only: blocker")

    bare = _pr("", "Change.", [
        {"path": "src/widget.py", "added": 5, "deleted": 1},
        {"path": "tests/test_widget.py", "added": 5, "deleted": 0},
    ])
    bare_ids = _ids(check_pr(bare))
    expect({"missing_title", "missing_tldr",
            "missing_test_plan"}.issubset(bare_ids),
           "bare: description marker warnings")
    expect(check_pr(bare)["counts"]["blockers"] == 0,
           "bare: warnings only, no blockers")

    blank = _pr("Add widget", "", [
        {"path": "src/widget.py", "added": 5, "deleted": 1},
        {"path": "tests/test_widget.py", "added": 5, "deleted": 0},
    ])
    expect(_ids(check_pr(blank)) == {"missing_description"},
           "blank body: only missing_description")

    docs_only = _pr("Docs", tidy_body, [
        {"path": "README.md", "added": 5, "deleted": 1},
    ])
    expect(check_pr(docs_only)["findings"] == [],
           "docs-only: no missing-test blocker")

    raised = False
    try:
        check_pr({"title": "x", "body": "y"})
    except ValueError:
        raised = True
    expect(raised, "malformed payload raises ValueError")

    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)

        def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, str(script), *args],
                capture_output=True, text=True, check=False)

        def fixture(name: str, payload: object) -> Path:
            path = tmp / name
            path.write_text(json.dumps(payload), encoding="utf-8")
            return path

        ok = run_cli("--input", str(fixture("tidy.json", tidy)))
        expect(ok.returncode == 0, "cli-tidy: exits 0")
        try:
            payload = json.loads(ok.stdout)
            expect(payload["findings"] == []
                   and payload["counts"]["blockers"] == 0,
                   "cli-tidy: JSON shape")
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-tidy: JSON shape")
        expect(ok.stdout == json.dumps(
            json.loads(ok.stdout), indent=2, sort_keys=True) + "\n",
            "cli-tidy: sorted deterministic JSON")

        over = run_cli("--input", str(fixture("big.json", oversized)))
        expect(over.returncode == 1, "cli-oversized: exits 1")
        try:
            codes = _ids(json.loads(over.stdout))
            expect("diff_too_large" in codes
                   and "generated_only_diff" in codes,
                   "cli-oversized: blocker ids")
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-oversized: blocker ids")

        warned = run_cli("--input", str(fixture("bare.json", bare)))
        expect(warned.returncode == 0,
               "cli-warnings-only: exits 0")

        bad = tmp / "bad.json"
        bad.write_text("not json\n", encoding="utf-8")
        expect(run_cli("--input", str(bad)).returncode == 2,
               "cli-malformed-json: exits 2")
        expect(run_cli("--input", str(fixture(
            "missing.json", {"title": "x", "body": "y"}))).returncode == 2,
            "cli-missing-files-key: exits 2")
        expect(run_cli("--input", str(fixture("neg.json", _pr(
            "x", tidy_body, [{"path": "a.py", "added": -1,
                              "deleted": 0}])))).returncode == 2,
            "cli-negative-count: exits 2")
        expect(run_cli("--input", str(tmp / "nope.json")).returncode == 2,
               "cli-missing-input: exits 2")
        expect(run_cli().returncode == 2, "cli-no-input: exits 2")
        expect(run_cli("--input", str(fixture("tidy.json", tidy)),
                       "--max-files", "-1").returncode == 2,
               "cli-negative-ceiling: exits 2")
    return 1 if failures else 0


def _usage_error(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True),
          file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only PR reviewability check over a "
        "{title, body, files} fixture; prints JSON findings "
        "to stdout.",
        epilog="Exit codes: 0 = no blocker findings (warnings "
        "allowed), 1 = blockers listed, 2 = usage error or "
        "malformed fixture. --self-test exits 0 on pass, "
        "1 on failure.",
    )
    parser.add_argument("--input", default=None,
                        help="PR fixture JSON file (required)")
    parser.add_argument("--max-files", type=int,
                        default=DEFAULT_MAX_FILES,
                        help="blocker ceiling on changed files "
                        "(default: %(default)s)")
    parser.add_argument("--max-diff", type=int,
                        default=DEFAULT_MAX_DIFF_LINES,
                        help="blocker ceiling on changed lines "
                        "(default: %(default)s)")
    parser.add_argument("--self-test", action="store_true",
                        help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if not args.input:
        parser.error("--input is required")
    if 0 > args.max_files or 0 > args.max_diff:
        return _usage_error("ceilings must not be negative")
    try:
        payload = json.loads(
            Path(args.input).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return _usage_error("cannot read input fixture: %s" % exc)
    try:
        result = check_pr(payload, max_files=args.max_files,
                          max_diff_lines=args.max_diff)
    except ValueError as exc:
        return _usage_error("malformed fixture: %s" % exc)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["counts"]["blockers"] else 0


if __name__ == "__main__":
    sys.exit(main())
