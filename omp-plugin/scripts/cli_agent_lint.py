#!/usr/bin/env python3
"""Text-shape lint for agent-friendly CLI help text.

Reads captured ``--help`` text (never executes the target CLI) plus an
optional exit-code summary, and reports findings as deterministic JSON:
``{"findings": [{"id", "severity", "summary"}], "counts": {...}}``.

Inputs are supplied three ways (combinable, in this order):
--input FILE  JSON spec {"argv_help_text": str, "exit_codes": [int, ...]}
              (aliases: "help_text", and "help_texts": [str, ...])
--help-file FILE  plain text holding one captured --help output
stdin         a JSON spec object as above, or plain captured --help text

Rules (text shape only; semantics are never inferred from text):
cli/interactive-default  blocker  help describes an interactive default
                                  (prompts, arrow keys, "interactive by
                                  default") on a non-negated line
cli/no-json-flag         warning  no --json flag / always-JSON output stated
cli/no-dry-run           warning  no --dry-run flag stated
cli/help-no-examples     warning  no Examples section stated
cli/no-stdin             warning  no stdin support stated
cli/no-idempotency-note  warning  idempotency not mentioned; per the E-P3
                                  risk note this stays warning-only, never
                                  a blocker, because help text cannot prove
                                  idempotent behaviour

Only cli/interactive-default blocks: it hard-hangs an agent, while the
others are degradable conveniences. That also keeps this repo's own
scripts (which predate --json/--dry-run on several tools) at zero
blockers under the self-hosting fixture.

Exit codes: 0 = no blocker findings (warnings allowed),
1 = at least one blocker finding, 2 = usage/input error.
Output is always JSON (stdout on success, stderr on input error);
no timestamps, no network, read-only. --dry-run is accepted as a no-op
because the lint never writes anything.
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

_JSON_PATTERNS = (
    re.compile(r"--json\b", re.IGNORECASE),
    re.compile(r"\bjson output\b", re.IGNORECASE),
    re.compile(r"\boutput (?:is )?always json\b", re.IGNORECASE),
    re.compile(r"\balways (?:prints?|outputs?|emits?) json\b", re.IGNORECASE),
    re.compile(r"\bprints?[^.\n]{0,40}\bas json\b", re.IGNORECASE),
)
_DRY_RUN_RE = re.compile(r"--dry[-_]run\b", re.IGNORECASE)
_EXAMPLES_RE = re.compile(r"\bexamples?\b", re.IGNORECASE)
_STDIN_RE = re.compile(r"\bstdin\b|standard input", re.IGNORECASE)
_IDEMPOTENT_RE = re.compile(r"\bidempot", re.IGNORECASE)
_INTERACTIVE_PATTERNS = (
    re.compile(r"interactive(?:ly)? by default", re.IGNORECASE),
    re.compile(r"defaults? (?:to|into) interactive", re.IGNORECASE),
    re.compile(r"prompts? (?:you|the user) for", re.IGNORECASE),
    re.compile(r"prompting interactively", re.IGNORECASE),
    re.compile(r"arrow keys", re.IGNORECASE),
    re.compile(r"press enter to continue", re.IGNORECASE),
)
_NEGATIONS = (
    "non-interactive",
    "noninteractive",
    "never interactive",
    "not interactive",
    "no interactive",
    "--no-interactive",
    "never prompts",
)

# (id, severity, summary) per boolean text-shape rule, in check order.
_RULES = (
    ("cli/no-json-flag", "warning", "help text states no --json flag or always-JSON output"),
    ("cli/no-dry-run", "warning", "help text states no --dry-run flag"),
    ("cli/help-no-examples", "warning", "help text has no Examples section with real invocations"),
    ("cli/no-stdin", "warning", "help text states no stdin support"),
    ("cli/no-idempotency-note", "warning", "help text does not mention idempotency (warning only; text cannot prove it)"),
)


def _has_interactive_default(text: str) -> bool:
    """True when a non-negated line describes an interactive default."""
    for line in text.splitlines():
        lowered = line.lower()
        if any(neg in lowered for neg in _NEGATIONS):
            continue
        if any(p.search(line) for p in _INTERACTIVE_PATTERNS):
            return True
    return False


def lint_text(text: str) -> list[dict[str, Any]]:
    """Return findings for one captured --help text, sorted by id."""
    checks = {
        "cli/no-json-flag": not any(p.search(text) for p in _JSON_PATTERNS),
        "cli/no-dry-run": not _DRY_RUN_RE.search(text),
        "cli/help-no-examples": not _EXAMPLES_RE.search(text),
        "cli/no-stdin": not _STDIN_RE.search(text),
        "cli/no-idempotency-note": not _IDEMPOTENT_RE.search(text),
    }
    findings = [
        {"id": rid, "severity": sev, "summary": summary}
        for rid, sev, summary in _RULES
        if checks[rid]
    ]
    if _has_interactive_default(text):
        findings.append(
            {
                "id": "cli/interactive-default",
                "severity": "blocker",
                "summary": "help text describes an interactive default (prompts or menus an agent cannot answer)",
            }
        )
    findings.sort(key=lambda f: f["id"])
    return findings


def lint_targets(
    targets: list[tuple[str, str]], exit_codes: list[int] | None = None
) -> dict[str, Any]:
    """Lint (name, help_text) pairs; merge findings by id deterministically."""
    grouped: dict[str, dict[str, Any]] = {}
    for name, text in targets:
        for finding in lint_text(text):
            entry = grouped.setdefault(
                finding["id"],
                {"id": finding["id"], "severity": finding["severity"], "summary": finding["summary"], "targets": []},
            )
            entry["targets"].append(name)
    findings = []
    for rid in sorted(grouped):
        entry = grouped[rid]
        names = ", ".join(sorted(set(entry["targets"])))
        findings.append(
            {
                "id": entry["id"],
                "severity": entry["severity"],
                "summary": f"{entry['summary']} (in: {names})",
            }
        )
    blockers = sum(1 for f in findings if f["severity"] == "blocker")
    warnings = sum(1 for f in findings if f["severity"] == "warning")
    return {
        "findings": findings,
        "counts": {
            "targets": len(targets),
            "blockers": blockers,
            "warnings": warnings,
            "total": len(findings),
            "exit_codes": sorted(set(exit_codes or [])),
        },
    }


def _validate_exit_codes(value: object, source: str) -> list[int]:
    if value is None:
        return []
    if not isinstance(value, list) or any(
        not isinstance(v, int) or isinstance(v, bool) or v not in range(256)
        for v in value
    ):
        raise ValueError(f"{source}: exit_codes must be a list of integers in 0..255")
    return value


def _spec_targets(spec: object, source: str) -> tuple[list[tuple[str, str]], list[int]]:
    """Extract (targets, exit_codes) from a parsed JSON spec object."""
    if not isinstance(spec, dict):
        raise ValueError(f"{source}: JSON input must be an object")
    targets: list[tuple[str, str]] = []
    for key in ("argv_help_text", "help_text"):
        value = spec.get(key)
        if value is not None:
            if not isinstance(value, str):
                raise ValueError(f"{source}: {key} must be a string")
            targets.append((source, value))
    many = spec.get("help_texts")
    if many is not None:
        if not isinstance(many, list) or any(not isinstance(t, str) for t in many):
            raise ValueError(f"{source}: help_texts must be a list of strings")
        targets.extend((f"{source}[{i}]", t) for i, t in enumerate(many))
    if not targets:
        raise ValueError(
            f"{source}: JSON input needs argv_help_text, help_text, or help_texts"
        )
    return targets, _validate_exit_codes(spec.get("exit_codes"), source)


def parse_input_text(raw: str, source: str) -> tuple[list[tuple[str, str]], list[int]]:
    """Parse stdin/file content: JSON spec when it looks like one, else plain help text."""
    stripped = raw.strip()
    if stripped.startswith("{"):
        try:
            spec = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{source}: invalid JSON input: {exc}") from exc
        return _spec_targets(spec, source)
    if not stripped:
        raise ValueError(f"{source}: empty input (no help text)")
    return [(source, raw)], []


def _read_file(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _self_test() -> int:
    failures: list[str] = []

    def expect(cond: bool, label: str) -> None:
        print(f"{'PASS' if cond else 'FAIL'}: {label}")
        if not cond:
            failures.append(label)

    script = Path(__file__).resolve()
    good = (
        "usage: mytool run [-h] [--json] [--dry-run] [--stdin]\n"
        "Run the thing non-interactively; every input is a flag.\n"
        "Reading from stdin pipes is idempotent: re-running is a no-op.\n"
        "Examples:\n"
        "  mytool run --json --dry-run\n"
        "  cat plan.json | mytool run --stdin\n"
    )
    expect(lint_text(good) == [], "good-text: fully equipped help yields zero findings")

    missing_flags = (
        "usage: mytool run [-h]\n"
        "Run the thing from stdin; re-runs are idempotent.\n"
        "Examples:\n"
        "  cat plan.json | mytool run --stdin\n"
    )
    ids = {f["id"] for f in lint_text(missing_flags)}
    expect(
        ids == {"cli/no-json-flag", "cli/no-dry-run"},
        "missing-flags: exactly cli/no-json-flag and cli/no-dry-run",
    )

    interactive = good.replace("non-interactively", "interactively")
    interactive += "interactive by default: prompts you for the environment (use arrow keys).\n"
    found = lint_targets([("fixture", interactive)], exit_codes=[2, 0, 1, 1])
    blocker_ids = [f["id"] for f in found["findings"] if f["severity"] == "blocker"]
    expect(
        blocker_ids == ["cli/interactive-default"] and found["counts"]["blockers"] == 1,
        "interactive: interactive default is the sole blocker",
    )
    expect(
        found["counts"]["exit_codes"] == [0, 1, 2],
        "exit-codes: echoed sorted and de-duplicated",
    )
    expect(
        [f for f in lint_text(good) if "interactive" in f["id"]] == [],
        "non-interactive: negated mention is not a blocker",
    )

    with tempfile.TemporaryDirectory() as tmp:
        spec_path = Path(tmp) / "spec.json"
        spec_path.write_text(
            json.dumps({"argv_help_text": missing_flags, "exit_codes": [0, 1, 2]}),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [sys.executable, str(script), "--input", str(spec_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        payload = json.loads(proc.stdout) if proc.stdout else {}
        got = {f["id"] for f in payload.get("findings", [])}
        expect(
            proc.returncode == 0
            and got == {"cli/no-json-flag", "cli/no-dry-run"}
            and payload.get("counts", {}).get("exit_codes") == [0, 1, 2],
            "input-file: --input spec lints with exit 0 (warnings only)",
        )

        proc = subprocess.run(
            [sys.executable, str(script)],
            input=good,
            capture_output=True,
            text=True,
            check=False,
        )
        expect(
            proc.returncode == 0 and json.loads(proc.stdout)["counts"]["total"] == 0,
            "stdin-plain: plain help text on stdin lints clean",
        )

        proc = subprocess.run(
            [sys.executable, str(script)],
            input=interactive,
            capture_output=True,
            text=True,
            check=False,
        )
        expect(proc.returncode == 1, "blocker-exit: blocker findings exit 1")

        bad_path = Path(tmp) / "bad.json"
        bad_path.write_text("{not json", encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(script), "--input", str(bad_path), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(proc.returncode == 2, "bad-json: invalid JSON input exits 2")

        proc = subprocess.run(
            [sys.executable, str(script), "--help-file", str(Path(tmp) / "absent.txt")],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(proc.returncode == 2, "missing-file: absent --help-file exits 2")

    # Self-hosting fixture: this repo's own scripts' --help output (captured
    # via subprocess here, never executed by the lint itself) must yield
    # zero blockers. Our own --help must additionally be finding-free.
    siblings = ("capture_queue.py", "roadmap_crud.py", "memory_bridge.py")
    for name in (script.name, *siblings):
        sibling = script.parent / name
        proc = subprocess.run(
            [sys.executable, str(sibling), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        result = lint_targets([(name, proc.stdout + proc.stderr)])
        expect(
            proc.returncode == 0 and result["counts"]["blockers"] == 0,
            f"self-hosting: {name} --help has zero blockers",
        )
        if name == script.name:
            expect(
                result["counts"]["total"] == 0,
                "self-hosting: cli_agent_lint.py --help is finding-free",
            )

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Text-shape lint over captured CLI --help text; never executes the target.",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "Non-interactive by default and read-only: the lint writes nothing "
            "and is idempotent. Exit codes: 0 = no blockers (warnings allowed), "
            "1 = blocker findings, 2 = usage/input error.\n"
            "Examples:\n"
            "  mytool --help | cli_agent_lint.py --json\n"
            "  cli_agent_lint.py --input spec.json --json\n"
            "  cli_agent_lint.py --help-file captured-help.txt --dry-run\n"
            "  cat spec.json | cli_agent_lint.py --json"
        ),
    )
    parser.add_argument("--input", action="append", default=[], metavar="FILE",
                        help="JSON spec file {argv_help_text, exit_codes}; repeatable (stdin is read when no input file is given)")
    parser.add_argument("--help-file", action="append", default=[], metavar="FILE",
                        help="file holding one captured --help text; repeatable")
    parser.add_argument("--json", action="store_true",
                        help="accepted; output is always JSON")

    parser.add_argument("--dry-run", action="store_true",
                        help="accepted; the lint is read-only and writes nothing")
    parser.add_argument("--self-test", action="store_true",
                        help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    targets: list[tuple[str, str]] = []
    exit_codes: list[int] = []
    try:
        for raw_path in args.input:
            path = Path(raw_path)
            found, codes = parse_input_text(_read_file(path), path.name)
            targets.extend(found)
            exit_codes.extend(codes)
        for raw_path in args.help_file:
            path = Path(raw_path)
            found, codes = parse_input_text(_read_file(path), path.name)
            targets.extend(found)
            exit_codes.extend(codes)
        if not targets:
            if sys.stdin.isatty():
                raise ValueError(
                    "no input: pass --input/--help-file or pipe captured help text on stdin"
                )
            found, codes = parse_input_text(sys.stdin.read(), "stdin")
            targets.extend(found)
            exit_codes.extend(codes)
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc), "findings": [], "counts": {"blockers": 0, "warnings": 0, "total": 0}}, sort_keys=True), file=sys.stderr)
        return 2

    result = lint_targets(targets, exit_codes)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["counts"]["blockers"] else 0


if __name__ == "__main__":
    sys.exit(main())
