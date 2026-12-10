#!/usr/bin/env python3
"""Verdict gate for gsd-poteto run records (P4 orchestration core).

A run completes only against a verdict produced by the workbook's own
checks, over evidence whose digest still matches at gate time:

* make_verdict(...) builds a verdict dict, hashing the evidence file.
* record_verdict(record, verdict) appends a deep copy (no mutation).
* assert_completable(record, entry) raises VerdictError unless some
  verdict in the record is a pass, from a workbook listed on the
  registry entry, with non-empty checks, and a digest that recomputes
  from the evidence file bytes right now.
* complete(record, entry) asserts, then returns a copy in state done.

An entry's citable workbooks are derived by entry_workbooks(): the
verification legs the entry declares in the tool registry
(omp-plugin/registry/tools.json) -- verification.playbooks plus
verification.artefacts. Bare fixture dicts carrying a plain
``workbooks`` list (unit-test fixtures, pre-registry callers) are
accepted as-is; the shipped registry uses the verification form.

Contract tests must FAIL when bypassed: completing with no verdict,
a verdict from another workbook, tampered evidence, a fail verdict,
or a verdict with no checks are each refused with a distinct message.

Usage:
    verdict_gate.py check RUN_RECORD_JSON ENTRY_NAME [--registry PATH]
    verdict_gate.py --self-test

Exit codes: 0 = completable / self-test passes, 1 = refused.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_REGISTRY = Path(__file__).resolve().parent.parent / "registry" / "tools.json"


class VerdictError(Exception):
    """A run record cannot be completed under the verdict gate."""


def _digest_file(path: Path) -> str:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise VerdictError(f"evidence file is not readable: {path} ({exc})") from exc
    return hashlib.sha256(data).hexdigest()


def _validate_checks(checks: Any) -> list[str]:
    if not isinstance(checks, list) or not checks:
        raise VerdictError("checks must be a non-empty list of check names")
    for check in checks:
        if not isinstance(check, str) or not check.strip():
            raise VerdictError(f"checks must be non-empty strings, got {check!r}")
    return list(checks)


def _has_checks(verdict: dict[str, Any]) -> bool:
    checks = verdict.get("checks")
    return (
        isinstance(checks, list)
        and len(checks) > 0
        and all(isinstance(c, str) and c.strip() for c in checks)
    )


def make_verdict(
    workbook_id: str,
    status: str,
    evidence_path: str | Path,
    checks: list[str],
) -> dict[str, Any]:
    """Build a verdict dict, hashing the evidence file bytes now."""
    if not isinstance(workbook_id, str) or not workbook_id.strip():
        raise VerdictError("workbook_id must be a non-empty string")
    if status not in ("pass", "fail"):
        raise VerdictError(f"status must be 'pass' or 'fail', got {status!r}")
    validated = _validate_checks(checks)
    path = Path(evidence_path)
    if not path.is_file():
        raise VerdictError(f"evidence_path is not a readable file: {path}")
    return {
        "workbook_id": workbook_id,
        "status": status,
        "evidence_path": str(path),
        "evidence_digest": _digest_file(path),
        "checks": validated,
    }


def record_verdict(record: dict[str, Any], verdict: dict[str, Any]) -> dict[str, Any]:
    """Return a deep copy of record with verdict appended; input untouched."""
    if not isinstance(record, dict):
        raise VerdictError(f"record must be a dict, got {type(record).__name__}")
    if not isinstance(verdict, dict):
        raise VerdictError(f"verdict must be a dict, got {type(verdict).__name__}")
    new_record = copy.deepcopy(record)
    verdicts = new_record.get("verdicts")
    if verdicts is None:
        verdicts = []
        new_record["verdicts"] = verdicts
    if not isinstance(verdicts, list):
        raise VerdictError("record verdicts must be a list")
    verdicts.append(copy.deepcopy(verdict))
    return new_record


def entry_workbooks(entry: dict[str, Any]) -> list[str]:
    """The workbook ids a verdict for this entry may cite.

    Registry entries (the Phase 4 contract in tools.json) declare their
    verification legs under ``verification``: the pstack Workbook
    playbooks plus any declared artefacts, plus the named WW task when
    it is the leg that covers the entry (the registry validator treats
    all three as legs). Fixture dicts with a plain ``workbooks`` list
    are accepted unchanged. Returns [] when the entry declares no leg
    at all.
    """
    if not isinstance(entry, dict):
        return []
    verification = entry.get("verification")
    if isinstance(verification, dict):
        legs: list[str] = []
        for key in ("playbooks", "artefacts"):
            values = verification.get(key)
            if isinstance(values, list):
                legs.extend(values)
        ww_task = verification.get("ww_task")
        if isinstance(ww_task, str) and ww_task.strip():
            legs.append(ww_task)
        return legs
    workbooks = entry.get("workbooks")
    if isinstance(workbooks, list):
        return list(workbooks)
    return []


def assert_completable(record: dict[str, Any], entry: dict[str, Any]) -> None:
    """Raise VerdictError unless a satisfying pass verdict is present."""
    if not isinstance(record, dict):
        raise VerdictError(f"record must be a dict, got {type(record).__name__}")
    if not isinstance(entry, dict):
        raise VerdictError(f"entry must be a dict, got {type(entry).__name__}")
    workbooks = entry_workbooks(entry)
    if not workbooks or not all(
        isinstance(w, str) and w.strip() for w in workbooks
    ):
        raise VerdictError(
            f"entry has no workbooks: entry {entry.get('name')!r} lists no workbook ids"
        )
    verdicts_raw = record.get("verdicts")
    if verdicts_raw is None or (isinstance(verdicts_raw, list) and not verdicts_raw):
        raise VerdictError("no verdict recorded: run cannot complete without a verdict")
    if not isinstance(verdicts_raw, list):
        raise VerdictError("record verdicts must be a list")
    verdicts = [v for v in verdicts_raw if isinstance(v, dict)]
    if not verdicts:
        raise VerdictError("no verdict recorded: verdicts contain no verdict objects")
    matching = [v for v in verdicts if v.get("workbook_id") in workbooks]
    if not matching:
        seen = ", ".join(repr(v.get("workbook_id")) for v in verdicts)
        raise VerdictError(
            f"wrong workbook: verdict workbook {seen} is not in entry workbooks {workbooks}"
        )
    with_checks = [v for v in matching if _has_checks(v)]
    if not with_checks:
        raise VerdictError(
            f"empty checks: verdict for workbook {matching[0].get('workbook_id')!r} has no checks"
        )
    passing = [v for v in with_checks if v.get("status") == "pass"]
    if not passing:
        bad = with_checks[0]
        raise VerdictError(
            f"fail verdict: workbook {bad.get('workbook_id')!r} verdict status is "
            f"{bad.get('status')!r}, not 'pass'"
        )
    for verdict in passing:
        digest = verdict.get("evidence_digest")
        evidence_path = verdict.get("evidence_path")
        if not isinstance(digest, str) or not digest:
            continue
        if not isinstance(evidence_path, (str, Path)) or not str(evidence_path):
            continue
        path = Path(evidence_path)
        if not path.is_file():
            continue
        try:
            recomputed = _digest_file(path)
        except VerdictError:
            continue
        if recomputed == digest:
            return None
    bad = passing[0]
    raise VerdictError(
        f"stale digest: evidence_digest mismatch for workbook "
        f"{bad.get('workbook_id')!r} at {bad.get('evidence_path')!r} "
        f"(evidence changed or missing since verdict)"
    )


def complete(record: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
    """Assert completable, then return a copy of record with state done."""
    assert_completable(record, entry)
    done = copy.deepcopy(record)
    done["state"] = "done"
    return done


def _load_json_object(path: Path, label: str) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise VerdictError(f"{label} is not readable: {path} ({exc})") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise VerdictError(f"{label} is not valid JSON: {path} ({exc})") from exc
    if not isinstance(data, dict):
        raise VerdictError(f"{label} must be a JSON object: {path}")
    return data


def load_registry_entry(registry_path: str | Path, entry_name: str) -> dict[str, Any]:
    """Return the registry entry named entry_name, or raise VerdictError."""
    registry = _load_json_object(Path(registry_path), "registry")
    tools = registry.get("tools")
    if not isinstance(tools, list):
        raise VerdictError(f"registry tools must be a list: {registry_path}")
    for entry in tools:
        if isinstance(entry, dict) and entry.get("name") == entry_name:
            return entry
    raise VerdictError(f"registry entry not found: {entry_name!r} in {registry_path}")


def _check_command(record_path: Path, entry_name: str, registry_path: Path) -> int:
    try:
        record = _load_json_object(record_path, "run record")
        entry = load_registry_entry(registry_path, entry_name)
        assert_completable(record, entry)
    except VerdictError as exc:
        print(f"FAIL: {exc}")
        return 1
    print(f"PASS: {entry_name} is completable under the verdict gate")
    return 0


def self_test() -> int:
    """Drill every bypass failure mode in a tempdir; 0 only if all behave."""
    failures: list[str] = []

    def report(label: str, ok: bool) -> None:
        print(f"{'PASS' if ok else 'FAIL'}: {label}")
        if not ok:
            failures.append(label)

    def expect_refused(label: str, fn: Any) -> None:
        try:
            fn()
        except VerdictError as exc:
            print(f"PASS: {label} refused: {exc}")
            return
        print(f"FAIL: {label} was accepted")
        failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        evidence = base / "evidence.txt"
        evidence_bytes = b"evidence v1\n"
        evidence.write_bytes(evidence_bytes)
        entry = {"name": "demo-entry", "workbooks": ["wb-demo"]}
        record = {
            "run_id": "run-1",
            "tool": "demo-entry",
            "state": "running",
            "verdicts": [],
        }
        verdict = make_verdict("wb-demo", "pass", evidence, ["wb-check-1"])
        report(
            "make_verdict digest matches evidence bytes",
            verdict["evidence_digest"] == hashlib.sha256(evidence_bytes).hexdigest(),
        )
        expect_refused(
            "make_verdict empty checks",
            lambda: make_verdict("wb-demo", "pass", evidence, []),
        )
        expect_refused(
            "make_verdict empty workbook_id",
            lambda: make_verdict("", "pass", evidence, ["wb-check-1"]),
        )
        expect_refused(
            "make_verdict bad status",
            lambda: make_verdict("wb-demo", "passed", evidence, ["wb-check-1"]),
        )
        expect_refused(
            "make_verdict missing evidence",
            lambda: make_verdict("wb-demo", "pass", base / "absent.txt", ["wb-check-1"]),
        )
        recorded = record_verdict(record, verdict)
        report(
            "record_verdict does not mutate input",
            record["verdicts"] == [] and len(recorded["verdicts"]) == 1,
        )
        expect_refused("(a) no verdict", lambda: complete(record, entry))
        other = record_verdict(
            record, make_verdict("wb-other", "pass", evidence, ["wb-check-1"])
        )
        expect_refused("(b) wrong workbook", lambda: complete(other, entry))
        failing = record_verdict(
            record, make_verdict("wb-demo", "fail", evidence, ["wb-check-1"])
        )
        expect_refused("(d) fail verdict", lambda: complete(failing, entry))
        empty_checks = record_verdict(record, dict(verdict, checks=[]))
        expect_refused("(e) empty checks", lambda: complete(empty_checks, entry))
        done = complete(recorded, entry)
        report(
            "(f) matching pass verdict completes",
            done["state"] == "done" and recorded["state"] == "running",
        )
        evidence.write_bytes(b"evidence v2 tampered\n")
        expect_refused("(c) tampered evidence", lambda: complete(recorded, entry))
        evidence.write_bytes(evidence_bytes)
        registry = base / "tools.json"
        registry.write_text(
            json.dumps({"version": 1, "tools": [entry]}), encoding="utf-8"
        )
        good_record = base / "run-good.json"
        good_record.write_text(json.dumps(recorded), encoding="utf-8")
        bad_record = base / "run-bad.json"
        bad_record.write_text(json.dumps(record), encoding="utf-8")
        report(
            "CLI check passes a completable record",
            main(["check", str(good_record), "demo-entry", "--registry", str(registry)]) == 0,
        )
        report(
            "CLI check refuses a record with no verdict",
            main(["check", str(bad_record), "demo-entry", "--registry", str(registry)]) == 1,
        )
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Verdict gate: complete a run only on a matching pass verdict.",
    )
    parser.add_argument(
        "--self-test", action="store_true", help="run in-process bypass drills in tempdirs"
    )
    sub = parser.add_subparsers(dest="command")
    check = sub.add_parser("check", help="check a run record against a registry entry")
    check.add_argument("run_record", help="path to run record JSON")
    check.add_argument("entry_name", help="registry entry name")
    check.add_argument(
        "--registry",
        default=str(DEFAULT_REGISTRY),
        help=f"path to registry JSON (default {DEFAULT_REGISTRY})",
    )
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.command == "check":
        return _check_command(Path(args.run_record), args.entry_name, Path(args.registry))
    parser.error("a check subcommand or --self-test is required")
    return 2


if __name__ == "__main__":
    sys.exit(main())