#!/usr/bin/env python3
"""Core contract spine for /gsd-poteto Core modules (v20, stdlib only).

Shared by the Core modules introduced in v17..v20: the frozen exit-code
taxonomy, the outcome/failure-class routing table, the structured result
envelope and the secret-scan harness.

* Exit codes: every Core tool exits 0 (ok), 1 (findings) or 2 (usage) and,
  where a task-specific class exists, a dedicated code. ``MODULE_EXITS`` is
  the golden table (a test pins it); codes are additive and never reused for
  a different class inside one module.
* Failure classes: a worker or step failure is classified ``transient``
  (retry with bounded attempts), ``deterministic`` (escalate with evidence),
  ``blocked_on_human`` (route to HITL) or ``config`` (preflight stop).
* Envelope: one deterministic JSON object on stdout --
  ``{schema_version, command, outcome, exit_code, error_class, ...}`` --
  diagnostics stay on stderr.
* Secret scan: secret-shaped values are reported by kind, offset and a
  digest prefix; the value itself is never echoed. A literal ``canary``
  value is checked as well (env-canary leak test) and ``redact`` masks both.

Exit codes: 0 ok, 1 findings, 2 usage.
CLI::

    python3 core_contract.py table
    python3 core_contract.py envelope --command preflight --exit 0 --outcome ok
    python3 core_contract.py scan FILE [FILE ...] [--canary VALUE]
    python3 core_contract.py --self-test
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, cast

SCHEMA_VERSION = 1
EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2

# Outcome vocabulary shared by every module envelope.
OUTCOMES = ("ok", "findings", "usage", "blocked", "degraded",
            "skill_failed", "workbook_failed", "verification_failed",
            "chain_error")

# Outcome -> route the orchestrator takes next.
ROUTES = {
    "ok": "continue",
    "findings": "escalate",
    "usage": "fix_invocation",
    "blocked": "hitl",
    "degraded": "continue_pending",
    "skill_failed": "escalate",
    "workbook_failed": "escalate",
    "verification_failed": "retry_then_hitl",
    "chain_error": "escalate",
}

# Failure-class -> route table. A classified failure is retried only when
# transient, and the retry is bounded by max_attempts.
FAILURE_CLASSES: dict[str, dict[str, Any]] = {
    "transient": {"route": "retry", "max_attempts": 3},
    "deterministic": {"route": "escalate", "evidence_required": True},
    "blocked_on_human": {"route": "hitl"},
    "config": {"route": "preflight_stop"},
}

# Outcome -> failure class used to route a non-ok envelope.
OUTCOME_CLASS = {
    "findings": "deterministic",
    "usage": "config",
    "blocked": "blocked_on_human",
    "degraded": "transient",
    "skill_failed": "deterministic",
    "workbook_failed": "deterministic",
    "verification_failed": "deterministic",
    "chain_error": "deterministic",
}

# Golden table: exit code -> outcome for each Core module. Additive only:
# a new module adds a row; a new class inside a module claims an unused code
# when one exists, else it is reported as findings/usage.
MODULE_EXITS = {
    "preflight": {0: "ok", 1: "findings", 2: "usage"},
    "skill_chains": {0: "ok", 1: "findings", 2: "usage", 3: "skill_failed",
                     4: "workbook_failed", 5: "verification_failed",
                     6: "chain_error"},
    "agentic_verify": {0: "ok", 1: "findings", 2: "usage", 3: "blocked",
                       5: "verification_failed"},
    "issue_sync": {0: "ok", 1: "findings", 2: "usage", 3: "degraded"},
    "hitl_queue": {0: "ok", 1: "findings", 2: "usage", 3: "blocked"},
    "pr_merge": {0: "ok", 1: "findings", 2: "usage"},
    "phase_loop": {0: "ok", 1: "findings", 2: "usage", 3: "skill_failed",
                   4: "workbook_failed", 5: "verification_failed",
                   6: "chain_error"},
    "poteto_flow": {0: "ok", 1: "findings", 2: "usage", 3: "blocked",
                    5: "verification_failed"},
}

ENVELOPE_KEYS = ("schema_version", "command", "outcome", "exit_code",
                 "error_class")

# Secret-shaped values. Every pattern reports the hit by kind/offset/digest;
# the matched text is never placed in a finding.
SECRET_PATTERNS = (
    ("github_token", re.compile(r"(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9_]{20,}")),
    ("github_pat", re.compile(r"(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_]{20,}")),
    ("api_key_sk", re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{16,}")),
    ("aws_access_key", re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}")),
    ("slack_token", re.compile(r"(?<![A-Za-z0-9-])xox[a-z]-[A-Za-z0-9-]{10,}")),
    # A block without END is masked through the end of the text, on purpose: a
    # truncated key may be JSON-escaped (newlines are a literal backslash-n), so
    # no line-shaped body regex can find where it stops. Losing the prose that
    # follows is the price of never leaking key bytes; do not narrow this.
    ("private_key", re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
        r"|-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*")),
    ("jwt", re.compile(
        r"eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{3,}(?:\.[A-Za-z0-9_-]*)+")),
    # ASCII boundary like the rest: \b would let any Unicode word character hide it.
    ("bearer_token", re.compile(
        r"(?<![A-Za-z0-9_])(?i:bearer\s+[A-Za-z0-9._~+/-]{20,}=*)")),
)


class ContractError(ValueError):
    """A value violates the shared contract."""


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


def validate_envelope(envelope: object) -> list[str]:
    """Return findings for every violated envelope rule (empty when valid)."""
    findings: list[str] = []
    if not isinstance(envelope, dict):
        return ["envelope must be a JSON object"]
    for key in ("schema_version", "command", "outcome", "exit_code"):
        if key not in envelope:
            findings.append(f"missing required field {key!r}")
    version = envelope.get("schema_version")
    if "schema_version" in envelope and (isinstance(version, bool)
                                         or version != SCHEMA_VERSION):
        findings.append(f"schema_version must be {SCHEMA_VERSION}")
    command = envelope.get("command")
    if "command" in envelope and (not isinstance(command, str) or not command.strip()):
        findings.append("command must be a non-empty string")
    outcome = envelope.get("outcome")
    if "outcome" in envelope and outcome not in OUTCOMES:
        findings.append(f"outcome {outcome!r} must be one of {', '.join(OUTCOMES)}")
    exit_code = envelope.get("exit_code")
    if "exit_code" in envelope and (
            isinstance(exit_code, bool) or not isinstance(exit_code, int)
            or exit_code < 0):
        findings.append("exit_code must be a non-negative integer")
    elif outcome in OUTCOMES and isinstance(exit_code, int):
        if (exit_code == 0) != (outcome == "ok"):
            findings.append("exit_code 0 must pair with outcome 'ok' and only with it")
        elif isinstance(command, str) and command in MODULE_EXITS:
            if MODULE_EXITS[command].get(exit_code) != outcome:
                findings.append(
                    f"{command}: exit code {exit_code} is not outcome "
                    f"{outcome!r} in MODULE_EXITS")
    error_class = envelope.get("error_class")
    if outcome in OUTCOMES and outcome != "ok":
        if not isinstance(error_class, str) or error_class not in FAILURE_CLASSES:
            findings.append(f"error_class {error_class!r} must be one of "
                            f"{', '.join(sorted(FAILURE_CLASSES))}")
        elif error_class != OUTCOME_CLASS.get(outcome):
            findings.append(f"error_class {error_class!r} does not pair with "
                            f"outcome {outcome!r} (expected "
                            f"{OUTCOME_CLASS.get(outcome)!r})")
    elif outcome == "ok" and error_class not in (None, ""):
        findings.append("error_class must be null when outcome is 'ok'")
    return findings


def envelope(command: str, exit_code: int, outcome: str, *,
             error_class: str | None = None, **fields: Any) -> dict[str, Any]:
    """Build the structured result envelope; raises ContractError when invalid."""
    payload = {"schema_version": SCHEMA_VERSION, "command": command,
               "outcome": outcome, "exit_code": exit_code,
               "error_class": error_class}
    for key in sorted(fields):
        if key in payload:
            raise ContractError(f"field {key!r} is reserved by the envelope")
        payload[key] = fields[key]
    findings = validate_envelope(payload)
    if findings:
        raise ContractError("; ".join(findings))
    return payload


def module_outcome(module: str, exit_code: int) -> str:
    """Outcome name for a module exit code from the frozen table."""
    table = MODULE_EXITS.get(module) if isinstance(module, str) else None
    if table is None:
        raise ContractError(f"unknown module {module!r}")
    if isinstance(exit_code, bool) or not isinstance(exit_code, int):
        raise ContractError(f"{module}: exit code {exit_code!r} is not an integer")
    outcome = table.get(exit_code)
    if outcome is None:
        raise ContractError(f"{module}: exit code {exit_code!r} is not in the table")
    return outcome


def module_envelope(module: str, exit_code: int, **fields: Any) -> dict[str, Any]:
    """Envelope for a module exit code (validated against the table)."""
    outcome = module_outcome(module, exit_code)
    return envelope(module, exit_code, outcome,
                    error_class=OUTCOME_CLASS.get(outcome), **fields)


def failure_class_for_outcome(outcome: str) -> str | None:
    """Failure class routing a non-ok outcome, else None."""
    if outcome == "ok":
        return None
    if outcome not in OUTCOME_CLASS:
        raise ContractError(f"unknown outcome {outcome!r}")
    return OUTCOME_CLASS[outcome]


def route_for_failure(failure_class: str) -> dict[str, Any]:
    """Route spec for a failure class (a copy; the table is never mutated)."""
    spec = FAILURE_CLASSES.get(failure_class) if isinstance(failure_class, str) else None
    if spec is None:
        raise ContractError(f"unknown failure class {failure_class!r}")
    return {"failure_class": failure_class, **spec}


# ---------------------------------------------------------------------------
# Secret-scan harness
# ---------------------------------------------------------------------------

def _check_canary(canary: object) -> str | None:
    if canary is None:
        return None
    if not isinstance(canary, str) or not canary:
        raise ContractError("canary must be a non-empty string or None")
    return canary


def find_secrets(text: str, *, canary: str | None = None) -> list[dict[str, Any]]:
    """Report secret-shaped hits without echoing the matched value."""
    if not isinstance(text, str):
        raise ContractError("text must be a string")
    canary = _check_canary(canary)
    hits: list[dict[str, Any]] = []
    for kind, pattern in SECRET_PATTERNS:
        for match in pattern.finditer(text):
            value = match.group(0)
            hits.append({"kind": kind, "offset": match.start(),
                         "length": len(value), "digest": _digest(value)})
    if canary is not None:
        start = text.find(canary)
        while start != -1:
            hits.append({"kind": "canary", "offset": start,
                         "length": len(canary), "digest": _digest(canary)})
            start = text.find(canary, start + len(canary))
    hits.sort(key=lambda hit: (hit["offset"], hit["kind"]))
    return hits


def scan_paths(paths: Iterable[str | Path], *, canary: str | None = None) -> list[str]:
    """Scan files for secret-shaped values; returns finding strings (no values)."""
    canary = _check_canary(canary)
    findings: list[str] = []
    for raw in paths:
        path = Path(raw)
        try:
            if not path.is_file():
                findings.append(f"{path}: not a readable file")
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            findings.append(f"{path}: unreadable: {exc}")
            continue
        for hit in find_secrets(text, canary=canary):
            findings.append(f"{path}: {hit['kind']} at offset {hit['offset']} "
                            f"(len {hit['length']}, sha256:{hit['digest']})")
    return findings


# Replaces text that cannot be masked. Fixed, never the caller's marker (which
# may itself be secret-shaped), and matched by no secret pattern.
_WITHHELD = "[redacted:unstable]"


def _mask_until_stable(text: str, marker: Callable[[str], str],
                       canary: str | None = None) -> str:
    """Substitute the canary and every secret pattern until nothing changes.

    A replacement can create a boundary that exposes a match the previous pass
    missed, or join fragments into the canary. The passes are bounded and fail
    closed: text that never settles is withheld entirely.
    """
    for _ in range(10):
        new = text
        if canary is not None and canary in new:
            replacement = marker("canary")
            # Such a canary can never be removed, and replacing it repeatedly
            # would grow the text exponentially.
            if canary in replacement:
                return _WITHHELD
            new = new.replace(canary, replacement)
        for kind, pattern in SECRET_PATTERNS:
            replacement = marker(kind)

            def literal(_match: re.Match[str], value: str = replacement) -> str:
                return value

            new = pattern.sub(literal, new)
        if new == text:
            return text
        text = new
    return _WITHHELD


def redact(text: str, *, canary: str | None = None) -> str:
    """Mask every secret-shaped value and the canary in text."""
    canary = _check_canary(canary)
    if not isinstance(text, str):
        return text
    return _mask_until_stable(text, lambda kind: f"[redacted:{kind}]", canary)


def scrub(text: str, marker: str = "[redacted]") -> str:
    """Replace every match of every secret pattern with ``marker``."""
    return _mask_until_stable(text, lambda _kind: marker)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _print(payload: object) -> None:
    print(json.dumps(payload, sort_keys=True, indent=2))


def _table_payload() -> dict[str, Any]:
    return {"schema_version": SCHEMA_VERSION, "outcomes": list(OUTCOMES),
            "routes": dict(ROUTES), "failure_classes": dict(FAILURE_CLASSES),
            "module_exits": {name: {str(code): outcome
                                    for code, outcome in sorted(table.items())}
                             for name, table in sorted(MODULE_EXITS.items())}}


def _self_test() -> int:
    if module_outcome("preflight", 1) != "findings":
        return 1
    if module_envelope("poteto_flow", 5)["outcome"] != "verification_failed":
        return 1
    ok = envelope("demo", EXIT_OK, "ok", detail="x")
    if validate_envelope(ok):
        return 1
    bad = dict(ok, exit_code=1)
    if not validate_envelope(bad):
        return 1
    if route_for_failure("transient")["route"] != "retry":
        return 1
    secret = "ghp_" + "A" * 30
    hits = find_secrets(f"token={secret} end", canary="CANARY-123")
    if len(hits) != 1 or hits[0]["kind"] != "github_token":
        return 1
    if secret in json.dumps(hits):
        return 1
    if secret in redact(f"token={secret}"):
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "artifact.txt"
        path.write_text(f"leaked {secret}\n", encoding="utf-8")
        if not scan_paths([path]):
            return 1
        if any(secret in line for line in scan_paths([path])):
            return 1
    print("ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Core contract spine")
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="action")
    sub.add_parser("table")
    p_env = sub.add_parser("envelope")
    p_env.add_argument("--command", required=True)
    p_env.add_argument("--exit", dest="exit_code", type=int, required=True)
    p_env.add_argument("--outcome", required=True)
    p_env.add_argument("--error-class", default=None)
    p_scan = sub.add_parser("scan")
    p_scan.add_argument("paths", nargs="+")
    p_scan.add_argument("--canary", default=None)
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.action:
        parser.print_help()
        return EXIT_USAGE
    try:
        if args.action == "table":
            _print(_table_payload())
            return EXIT_OK
        if args.action == "envelope":
            payload = envelope(args.command, args.exit_code, args.outcome,
                               error_class=args.error_class)
            _print(payload)
            return cast(int, payload["exit_code"])
        findings = scan_paths(args.paths, canary=args.canary)
        _print({"schema_version": SCHEMA_VERSION, "command": "scan",
                "clean": not findings, "findings": findings})
        return EXIT_OK if not findings else EXIT_FINDINGS
    except ContractError as exc:
        _print({"schema_version": SCHEMA_VERSION, "command": args.action,
                "status": "usage_error", "error": str(exc)})
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
