#!/usr/bin/env python3
"""Read-only scan for named ``@cursor/sdk`` traps in TS/JS sources.

Pattern (from ``memory_bridge.py``): stdlib-only, deterministic sorted JSON
output, ``--self-test`` with an internal tempfile fixture, argparse with
``allow_abbrev=False``.  This scanner never executes target code and never
contacts the network; it is a regex / AST-lite pass over source text.

Input
-----
Either ``--root DIR`` (recursively scan ``.ts`` / ``.js`` / ``.mjs`` files
under DIR, skipping ``.git`` and ``node_modules``) or ``--input FILE``
(a JSON array of ``{"path": str, "text": str}`` objects, or an object with
a ``"sources"`` array; ``--input -`` reads stdin).  With neither flag the
sources are read as JSON from stdin.

Output
------
One JSON object on stdout, mirroring the catalog-lint finding shape::

    {"findings": [{"id", "severity", "file", "line", "summary"}, ...],
     "counts": {"by_id": {"sdk/auth-missing": 1, ...}}}

Findings are sorted by (file, line, id); ``counts.by_id`` keys are sorted.
No timestamps appear in the output.

Findings fire only in files that import ``@cursor/sdk`` (an ``import`` /
``from`` / ``require()`` / dynamic ``import()`` of the package, in code --
not in a comment or a string literal).  Requiring the import in-file is
the mitigation for false positives on non-SDK ``Agent`` identifiers
named in the E-P1 spec (``plugins/cursor-sdk/`` skill).

Rules (ids are the skill's named traps, per E-P1):

* ``sdk/auth-missing`` (error) -- an ``Agent.prompt`` / ``Agent.create``
  / ``Agent.resume`` call whose options object carries no ``apiKey`` and
  whose file never references the ``CURSOR_API_KEY`` env fallback (the
  SDK reads that env var when ``apiKey`` is not passed).  Options passed
  as a bare identifier are resolved against a ``name = { ... }``
  definition in the same file when one exists; a top-level spread or
  other unresolvable expression is not provable by this lite scan and
  is left alone.
* ``sdk/resume-without-id`` (error) -- ``Agent.resume`` called with no
  first argument, an empty/null/undefined literal, or an options object
  in the id position.
* ``sdk/unhandled-stream-error`` (warning) -- a ``.stream()`` call that
  is not inside a ``try`` block with a ``catch`` clause (a bare
  ``try``/``finally`` does not handle the error) and has no chained
  ``.catch(...)`` in the same statement.
* ``sdk/cloud-without-workspace`` (error) -- a ``cloud:`` option that
  specifies no workspace: neither ``repos`` nor ``workspace`` inside the
  ``cloud: { ... }`` object (cloud agents clone ``cloud.repos[].url``).

Exit codes: 0 = scan completed (findings are reported in JSON, they do
not fail the scan; see the E-P1 verification leg), 2 = input error
(missing root, malformed JSON, malformed source entries).  ``--self-test``
exits 0/1 on its internal fixture expectations.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ALLOWED_SUFFIXES = {".ts", ".js", ".mjs"}
SKIP_DIRS = {".git", "node_modules"}

_AGENT_CALL_RE = re.compile(r"\bAgent\s*\??\.\s*(prompt|create|resume)\s*\(")
_STREAM_RE = re.compile(r"\.stream\s*\(")
_TRY_RE = re.compile(r"\btry\b\s*\{")
_APIKEY_RE = re.compile(r"\bapiKey\b")
_ENV_KEY = "CURSOR_API_KEY"
_CLOUD_KEY_RE = re.compile(r"\bcloud\b\s*:")
_WORKSPACE_RE = re.compile(r"\b(?:repos|workspace)\b(?=\s*:|\s*[,}])")
_SDK_IMPORT_RE = re.compile(
    r"""(?:\bimport\b|\bfrom\b|\brequire\s*\()\s*["'`][^"'`]*@cursor/sdk(?:/[^"'`]*)?["'`]"""
    r"""|\bimport\s*\(\s*["'][^"']*@cursor/sdk(?:/[^"']*)?["']\s*\)"""
)
_IDENT_RE = re.compile(r"[A-Za-z_$][\w$]*")


def _mask_code(text: str) -> str:
    """Blank out strings and comments, preserving offsets and newlines.

    Code (including ``${ ... }`` expressions inside template literals)
    is copied verbatim; every other character inside a string/comment
    becomes a space except newlines.  The result has the same length as
    ``text``, so bracket matching and regex hits on the masked text map
    straight back to original offsets, and trap-shaped text inside a
    string or comment cannot fire a finding.
    """
    out: list[str] = []
    i = 0
    n = len(text)
    mode = "code"
    expr_depths: list[int] = []  # brace depth inside each open ${ ... }

    def emit(ch: str) -> None:
        out.append(ch if ch == "\n" else " ")

    while i != n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 != n else ""
        if mode == "code":
            if expr_depths and expr_depths[-1] == 0 and ch == "}":
                emit(ch)
                expr_depths.pop()
                mode = "template"
                i += 1
            elif ch == "/" and nxt == "/":
                emit(ch)
                emit(nxt)
                mode = "line_comment"
                i += 2
            elif ch == "/" and nxt == "*":
                emit(ch)
                emit(nxt)
                mode = "block_comment"
                i += 2
            elif ch == "'":
                emit(ch)
                mode = "single"
                i += 1
            elif ch == '"':
                emit(ch)
                mode = "double"
                i += 1
            elif ch == "`":
                emit(ch)
                mode = "template"
                i += 1
            elif expr_depths and ch == "{":
                expr_depths[-1] += 1
                out.append(ch)
                i += 1
            elif expr_depths and ch == "}":
                expr_depths[-1] -= 1
                out.append(ch)
                i += 1
            else:
                out.append(ch)
                i += 1
        elif mode == "line_comment":
            emit(ch)
            i += 1
            if ch == "\n":
                mode = "code"
        elif mode == "block_comment":
            emit(ch)
            i += 1
            if ch == "*" and nxt == "/":
                emit(nxt)
                i += 1
                mode = "code"
        elif mode in ("single", "double"):
            emit(ch)
            i += 1
            quote = "'" if mode == "single" else '"'
            if ch == "\\" and i != n:
                emit(text[i])
                i += 1
            elif ch == quote or ch == "\n":
                mode = "code"
        else:
            emit(ch)
            i += 1
            if ch == "\\" and i != n:
                emit(text[i])
                i += 1
            elif ch == "`":
                mode = "code"
            elif ch == "$" and nxt == "{":
                emit(nxt)
                i += 1
                expr_depths.append(0)
                mode = "code"
    return "".join(out)


def _find_matching(masked: str, start: int, open_ch: str, close_ch: str) -> int | None:
    """Index of the bracket matching masked[start], or None."""
    depth = 0
    for idx in range(start, len(masked)):
        ch = masked[idx]
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return idx
    return None


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _split_args(masked: str, start: int, end: int) -> list[tuple[int, int]]:
    """Top-level comma spans inside masked[start:end] (an arg list body)."""
    if masked[start:end].strip() == "":
        return []
    spans: list[tuple[int, int]] = []
    depth = 0
    span_start = start
    closers = {")": "(", "]": "[", "}": "{"}
    for idx in range(start, end):
        ch = masked[idx]
        if ch in "([{":
            depth += 1
        elif ch in closers:
            depth -= 1
        elif ch == "," and depth == 0:
            spans.append((span_start, idx))
            span_start = idx + 1
    spans.append((span_start, end))
    return spans


def _has_sdk_import(text: str, masked: str) -> bool:
    """True when a real ``@cursor/sdk`` import appears in code.

    The match is located in the original text (the package name lives in
    a string), but the match must start in code: masked[start] equals
    the original char there, whereas comment/string content is blanked.
    """
    for match in _SDK_IMPORT_RE.finditer(text):
        if masked[match.start()] == text[match.start()]:
            return True
    return False


def _resolve_identifier_object(masked: str, name: str) -> str | None:
    """Masked inner text of a ``name = { ... }`` definition, or None."""
    match = re.search(rf"\b{re.escape(name)}\b\s*=\s*\{{", masked)
    if match is None:
        return None
    brace = match.end() - 1
    end = _find_matching(masked, brace, "{", "}")
    if end is None:
        return None
    return masked[brace + 1 : end]


def _has_top_level_spread(body: str) -> bool:
    """True when a masked object body has ``...`` at its top level."""
    depth = 0
    idx = 0
    while idx != len(body):
        ch = body[idx]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and body.startswith("...", idx):
            return True
        idx += 1
    return False


def _auth_missing(masked: str, opts_span: tuple[int, int] | None) -> bool:
    """True when an options span provably carries no ``apiKey``."""
    if _ENV_KEY in masked:
        return False
    if opts_span is None:
        return True
    body = masked[opts_span[0] : opts_span[1]]
    if _APIKEY_RE.search(body):
        return False
    stripped = body.strip()
    if stripped == "":
        return True
    if _IDENT_RE.fullmatch(stripped):
        resolved = _resolve_identifier_object(masked, stripped)
        if resolved is None:
            return False
        return _APIKEY_RE.search(resolved) is None
    if stripped.startswith("{"):
        brace = masked.index("{", opts_span[0], opts_span[1])
        end = _find_matching(masked, brace, "{", "}")
        inner = masked[brace + 1 : end] if end is not None else body
        if _has_top_level_spread(inner):
            return False
        return True
    return False


def _cloud_without_workspace(masked: str, opts_span: tuple[int, int] | None, text: str | None = None) -> bool:
    """True when a ``cloud:`` option specifies no repos/workspace."""
    if opts_span is None:
        return False
    body = masked[opts_span[0] : opts_span[1]]
    match = _CLOUD_KEY_RE.search(body)
    if match is None:
        return False
    if text is not None:
        # String literals are blanked in ``masked`` (quotes included), so
        # an empty '' / "" / `` is indistinguishable from whitespace there;
        # inspect the original text at the same offset for the value kind.
        value_pos = opts_span[0] + match.end()
        while value_pos != len(text) and text[value_pos] in " \t\r\n":
            value_pos += 1
        if value_pos != len(text) and text[value_pos] in ("'", '"', "`"):
            return not (value_pos + 1 != len(text) and text[value_pos + 1] == text[value_pos])
    pos = opts_span[0] + match.end()
    while pos != len(masked) and masked[pos] in " \t\r\n":
        pos += 1
    if pos == len(masked):
        return True
    if masked[pos] == "{":
        end = _find_matching(masked, pos, "{", "}")
        inner = masked[pos + 1 : end] if end is not None else masked[pos + 1 :]
        return _WORKSPACE_RE.search(inner) is None
    if masked[pos].isdigit():
        number = re.match(r"\d+(?:\.\d*)?(?:[eE][+-]?\d+)?", masked[pos:])
        if number is not None:
            try:
                return float(number.group(0)) != 0
            except ValueError:
                return True
        return True
    ident = _IDENT_RE.match(masked, pos)
    if ident is not None:
        if ident.group(0) == "true":
            return True
        if ident.group(0) in ("false", "null", "undefined"):
            return False
        resolved = _resolve_identifier_object(masked, ident.group(0))
        if resolved is None:
            return False
        return _WORKSPACE_RE.search(resolved) is None
    return True


def _resume_without_id(text: str, args: list[tuple[int, int]]) -> bool:
    if not args:
        return True
    raw = text[args[0][0] : args[0][1]].strip()
    if raw == "" or raw in ("null", "undefined"):
        return True
    if raw[0] in "\"'`" and len(raw) > 1 and raw.endswith(raw[0]):
        return raw[1:-1].strip() == ""
    return raw[0] in "{["


def _try_catch_ranges(masked: str) -> list[tuple[int, int]]:
    """(start, block_end) ranges of try blocks that have a catch clause."""
    ranges: list[tuple[int, int]] = []
    for match in _TRY_RE.finditer(masked):
        brace = match.end() - 1
        end = _find_matching(masked, brace, "{", "}")
        if end is None:
            continue
        pos = end + 1
        while pos != len(masked) and masked[pos] in " \t\r\n":
            pos += 1
        if masked.startswith("catch", pos):
            after = pos + 5
            if after == len(masked) or not (masked[after].isalnum() or masked[after] in "_$"):
                ranges.append((match.start(), end))
    return ranges


def _finding(finding_id: str, severity: str, path: str, line: int, summary: str) -> dict[str, Any]:
    return {
        "id": finding_id,
        "severity": severity,
        "file": path,
        "line": line,
        "summary": summary,
    }


def scan_source(path: str, text: str) -> list[dict[str, Any]]:
    """Findings for one source; empty unless it imports ``@cursor/sdk``."""
    if Path(path).suffix.lower() not in ALLOWED_SUFFIXES:
        return []
    masked = _mask_code(text)
    if not _has_sdk_import(text, masked):
        return []
    findings: list[dict[str, Any]] = []
    for match in _AGENT_CALL_RE.finditer(masked):
        method = match.group(1)
        paren = match.end() - 1
        close = _find_matching(masked, paren, "(", ")")
        if close is None:
            continue
        args = _split_args(masked, paren + 1, close)
        line = _line_of(text, match.start())
        if method == "prompt":
            opts_span = args[1] if len(args) > 1 else None
        elif method == "resume":
            opts_span = args[1] if len(args) > 1 else None
        else:
            opts_span = args[0] if args else None
        if _auth_missing(masked, opts_span):
            findings.append(
                _finding(
                    "sdk/auth-missing",
                    "error",
                    path,
                    line,
                    "Agent.%s call passes no apiKey and the file never references "
                    "CURSOR_API_KEY; pass apiKey explicitly (or the env fallback)." % method,
                )
            )
        if method == "resume" and _resume_without_id(text, args):
            findings.append(
                _finding(
                    "sdk/resume-without-id",
                    "error",
                    path,
                    line,
                    "Agent.resume called without a non-empty agent id in the first argument position.",
                )
            )
        if _cloud_without_workspace(masked, opts_span, text):
            findings.append(
                _finding(
                    "sdk/cloud-without-workspace",
                    "error",
                    path,
                    line,
                    "cloud option specifies no repos/workspace; cloud agents "
                    "clone cloud.repos[].url, so name the workspace explicitly.",
                )
            )
    catch_ranges = _try_catch_ranges(masked)
    for match in _STREAM_RE.finditer(masked):
        handled = any((match.start() - start) >= 0 and (end - match.start()) >= 0 for start, end in catch_ranges)
        if not handled:
            stmt_end = masked.find(";", match.end())
            segment_end = stmt_end if stmt_end != -1 else len(masked)
            if ".catch(" in masked[match.start() : segment_end]:
                handled = True
        if not handled:
            findings.append(
                _finding(
                    "sdk/unhandled-stream-error",
                    "warning",
                    path,
                    _line_of(text, match.start()),
                    "run.stream() consumed outside any try/catch; a stream "
                    "error propagates unhandled. Wrap the consumer in "
                    "try/catch (distinct from run.wait() status errors).",
                )
            )
    findings.sort(key=lambda item: (item["line"], item["id"], item["summary"]))
    return findings


def scan_sources(sources: list[Any]) -> dict[str, Any]:
    """Scan ``[{path, text}, ...]`` into the deterministic report shape."""
    findings: list[dict[str, Any]] = []
    for source in sources:
        if not isinstance(source, dict):
            raise ValueError("each source must be an object with path and text")
        path = source.get("path")
        text = source.get("text")
        if not isinstance(path, str) or not isinstance(text, str):
            raise ValueError("each source needs string path and text")
        findings.extend(scan_source(path, text))
    findings.sort(key=lambda item: (item["file"], item["line"], item["id"], item["summary"]))
    by_id: dict[str, int] = {}
    for finding in findings:
        by_id[finding["id"]] = by_id.get(finding["id"], 0) + 1
    counts = {"by_id": {key: by_id[key] for key in sorted(by_id)}}
    return {"findings": findings, "counts": counts}


def collect_root(root: Path) -> list[dict[str, Any]]:
    """Sources under a root (or the root file itself), in sorted order."""
    if root.is_file():
        text = root.read_bytes().decode("utf-8", errors="replace")
        return [{"path": root.as_posix(), "text": text}]
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(name for name in dirnames if name not in SKIP_DIRS)
        for name in sorted(filenames):
            if Path(name).suffix.lower() in ALLOWED_SUFFIXES:
                found.append(Path(dirpath) / name)
    found.sort(key=lambda item: item.relative_to(root).as_posix())
    sources: list[dict[str, Any]] = []
    for path in found:
        text = path.read_bytes().decode("utf-8", errors="replace")
        sources.append({"path": path.relative_to(root).as_posix(), "text": text})
    return sources


_CLEAN = (
    'import { Agent } from "@cursor/sdk";\n'
    "export async function clean() {\n"
    "  const agent = Agent.create({\n"
    "    apiKey: process.env.CURSOR_API_KEY!,\n"
    '    model: { id: "composer-2" },\n'
    '    cloud: { repos: [{ url: "https://github.com/x/y" }] },\n'
    "  });\n"
    "  try {\n"
    '    const run = await agent.send("hi");\n'
    "    for await (const event of run.stream()) { console.log(event.type); }\n"
    "    await run.wait();\n"
    "  } catch (err) { console.error(err); }\n"
    '  const again = Agent.resume("bc-123", { apiKey: process.env.CURSOR_API_KEY! });\n'
    "  return [agent, again];\n"
    "}\n"
)

_TRAPS = (
    'import { Agent } from "@cursor/sdk";\n'
    "export async function traps() {\n"
    "  const agent = Agent.create({\n"
    '    model: { id: "composer-2" },\n'
    "    cloud: { autoCreatePR: true },\n"
    "  });\n"
    '  const resumed = Agent.resume("", { apiKey: "k" });\n'
    '  const run = await agent.send("hi");\n'
    "  for await (const event of run.stream()) { console.log(event.type); }\n"
    "  return [agent, resumed, run];\n"
    "}\n"
)

_EXPECTED_TRAP_IDS = {
    "sdk/auth-missing",
    "sdk/cloud-without-workspace",
    "sdk/resume-without-id",
    "sdk/unhandled-stream-error",
}


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()

    clean = scan_sources([{"path": "src/clean.ts", "text": _CLEAN}])
    expect(clean["findings"] == [], "clean: canonical SDK usage yields zero findings")

    trapped = scan_sources([{"path": "src/traps.ts", "text": _TRAPS}])
    trap_ids = {finding["id"] for finding in trapped["findings"]}
    expect(trap_ids == _EXPECTED_TRAP_IDS, "traps: planted traps yield expected ids")
    expect(
        trapped["counts"] == {"by_id": dict.fromkeys(sorted(_EXPECTED_TRAP_IDS), 1)},
        "traps: counts.by_id tallies each id once",
    )
    lines = {finding["id"]: finding["line"] for finding in trapped["findings"]}
    expect(
        lines.get("sdk/auth-missing") == 3 and lines.get("sdk/resume-without-id") == 7,
        "traps: finding lines point at the call sites",
    )

    no_import = _TRAPS.replace('import { Agent } from "@cursor/sdk";\n', "")
    plain = scan_sources([{"path": "src/plain.ts", "text": no_import}])
    expect(plain["findings"] == [], "no-import: same code without the sdk import yields zero findings")

    again = scan_sources([{"path": "src/traps.ts", "text": _TRAPS}])
    expect(
        json.dumps(trapped, sort_keys=True) == json.dumps(again, sort_keys=True),
        "deterministic: rescanning the same input is byte-identical",
    )

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "tree"
        (root / "src").mkdir(parents=True)
        (root / "src" / "traps.ts").write_text(_TRAPS, encoding="utf-8")
        (root / "src" / "clean.mjs").write_text(_CLEAN, encoding="utf-8")
        (root / "src" / "ignored.py").write_text(_TRAPS, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(script), "--root", str(root)],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(proc.returncode == 0, "cli-root: exits 0 on a completed scan")
        try:
            report = json.loads(proc.stdout)
            root_ids = {finding["id"] for finding in report["findings"]}
            root_files = {finding["file"] for finding in report["findings"]}
        except (ValueError, KeyError, TypeError):
            root_ids, root_files = set(), set()
        expect(root_ids == _EXPECTED_TRAP_IDS, "cli-root: fixture tree yields expected ids")
        expect(root_files == {"src/traps.ts"}, "cli-root: only .ts/.js/.mjs are scanned")

        stdin_proc = subprocess.run(
            [sys.executable, str(script), "--input", "-"],
            input=json.dumps([{"path": "a.ts", "text": _TRAPS}]),
            capture_output=True,
            text=True,
            check=False,
        )
        expect(stdin_proc.returncode == 0, "cli-stdin: exits 0 on input-array mode")
        try:
            stdin_report = json.loads(stdin_proc.stdout)
            stdin_ids = {finding["id"] for finding in stdin_report["findings"]}
        except (ValueError, TypeError):
            stdin_ids = set()
        expect(stdin_ids == _EXPECTED_TRAP_IDS, "cli-stdin: [{path,text}] input yields expected ids")

    return 1 if failures else 0


def _sources_from_parsed(parsed: object) -> list[Any]:
    """Sources list from a parsed JSON payload, or raise ValueError.

    Accepted shapes: a top-level array of sources, or an object with a
    ``"sources"`` array.  Any other valid JSON (number, string, null,
    bool) is an input error, not an attribute access on a non-dict.
    """
    if isinstance(parsed, list):
        return parsed
    if isinstance(parsed, dict):
        sources = parsed.get("sources")
        if isinstance(sources, list):
            return sources
    raise ValueError("input must be a JSON array of {path, text} sources")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only scan for named @cursor/sdk traps in .ts/.js/.mjs sources.",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="directory (or single source file) to scan recursively",
    )
    parser.add_argument(
        "--input",
        default=None,
        help='JSON [{path, text}] sources file, or "-" for stdin',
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
        if args.input is not None:
            raw = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
            parsed = json.loads(raw)
            sources = _sources_from_parsed(parsed)
            report = scan_sources(sources)
        elif args.root is not None:
            root = Path(args.root)
            if not root.exists():
                print("cursor_sdk_scan: root not found: %s" % root, file=sys.stderr)
                return 2
            report = scan_sources(collect_root(root))
        elif sys.stdin.isatty():
            print("cursor_sdk_scan: pass --root DIR or --input FILE (JSON [{path, text}])", file=sys.stderr)
            return 2
        else:
            parsed = json.loads(sys.stdin.read())
            sources = _sources_from_parsed(parsed)
            report = scan_sources(sources)
    except (OSError, ValueError) as exc:
        print("cursor_sdk_scan: %s" % exc, file=sys.stderr)
        return 2

    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
