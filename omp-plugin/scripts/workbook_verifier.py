#!/usr/bin/env python3
"""Workbook verifier for gsd-poteto run records (SPE-47139 P5).

Discovers the workbook ids a registry entry declares, resolves each
path-like workbook id against the repo root, runs the workbook's own
checks, and funnels the outcome through the P4 verdict gate so a
failing workbook demonstrably blocks completion:

* discover_workbooks(entry, registry_path=...) returns the entry's
  validated, non-empty workbook list (entry given as a dict or by name).
  A registry entry's workbooks are its declared verification legs --
  verification.playbooks plus verification.artefacts in the Phase 4
  registry contract -- derived via verdict_gate.entry_workbooks, the
  one derivation the gate itself uses.
* resolve_workbook_path(wb, repo_root) resolves a workbook id (a repo-
  relative path, optionally with a ``#anchor`` fragment) and raises
  WorkbookError naming the missing path when it does not exist -- a
  coverage gap is surfaced, never silently skipped.
* run_workbook_checks(workbook_id, evidence_path, checks) executes every
  (name, callable) check, collects failures instead of stopping at the
  first, and builds the verdict via verdict_gate.make_verdict, so the
  evidence digest is hashed by the gate itself.
* verify_and_complete(record, entry, ...) runs the checks, records the
  verdict on a copy via verdict_gate.record_verdict, and completes via
  verdict_gate.complete. The gate's VerdictError propagates and the
  caller's record is never mutated.

This module never persists run records: it returns record copies for
the single-writer run_record API (or its caller) to save.

Usage:
    workbook_verifier.py discover ENTRY [--registry PATH] [--repo-root PATH]
    workbook_verifier.py --self-test

Exit codes: 0 = discovery resolves / self-test passes, 1 = refused.
"""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

DEFAULT_REGISTRY = Path(__file__).resolve().parent.parent / "registry" / "tools.json"
DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[2]

__all__ = [
    "WorkbookError",
    "VerdictError",
    "DEFAULT_REGISTRY",
    "DEFAULT_REPO_ROOT",
    "discover_workbooks",
    "resolve_workbook_path",
    "run_workbook_checks",
    "verify_and_complete",
    "self_test",
    "main",
]


class WorkbookError(Exception):
    """A workbook discovery, resolution, or check input is invalid."""


def _load_verdict_gate() -> Any:
    """Import the sibling verdict_gate module by path (fail-closed).

    Reuses an already-loaded module for the same file when one is
    registered, so the VerdictError class identity matches callers
    that loaded the gate themselves; otherwise loads it fresh as
    ``verdict_gate`` (the run_record.py pattern).
    """
    sibling = Path(__file__).resolve().parent / "verdict_gate.py"
    if not sibling.is_file():
        raise WorkbookError(
            f"verdict_gate.py missing beside workbook_verifier.py ({sibling});"
            " refusing to verify workbooks without the gate"
        )
    required = ("make_verdict", "record_verdict", "complete")
    for module in list(sys.modules.values()):
        try:
            module_file = getattr(module, "__file__", None)
            if not module_file or Path(module_file).resolve() != sibling:
                continue
        except (OSError, RuntimeError):
            continue
        if all(callable(getattr(module, name, None)) for name in required):
            return module
    spec = importlib.util.spec_from_file_location("verdict_gate", sibling)
    if spec is None or spec.loader is None:
        raise WorkbookError(f"cannot load verdict_gate from {sibling}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["verdict_gate"] = module
    spec.loader.exec_module(module)
    return module


_verdict_gate = _load_verdict_gate()

# The gate's own refusal type, re-exported so callers can catch the
# exact class verify_and_complete propagates.
VerdictError = _verdict_gate.VerdictError


def _gate_fn(name: str) -> Callable[..., Any]:
    fn: Callable[..., Any] | None = getattr(_verdict_gate, name, None)
    if not callable(fn):
        raise WorkbookError(f"verdict_gate has no callable {name}")
    return fn


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


def _validated_workbooks(workbooks: Any, context: str) -> list[str]:
    if not isinstance(workbooks, list) or not workbooks:
        raise WorkbookError(f"{context} lists no workbooks: workbooks must be a non-empty list")
    for workbook in workbooks:
        if not isinstance(workbook, str) or not workbook.strip():
            raise WorkbookError(
                f"{context} has an invalid workbook id {workbook!r}:"
                " workbook ids must be non-empty strings"
            )
    return list(workbooks)


def _load_registry_entry(entry_name: str, registry_path: Path) -> dict[str, Any]:
    """Return the registry entry named entry_name, or raise WorkbookError."""
    try:
        text = registry_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise WorkbookError(f"registry is not readable: {registry_path} ({exc})") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise WorkbookError(f"registry is not valid JSON: {registry_path} ({exc})") from exc
    if not isinstance(data, dict):
        raise WorkbookError(f"registry must be a JSON object: {registry_path}")
    tools = data.get("tools")
    if not isinstance(tools, list):
        raise WorkbookError(f"registry tools must be a list: {registry_path}")
    for entry in tools:
        if isinstance(entry, dict) and entry.get("name") == entry_name:
            return entry
    raise WorkbookError(f"registry entry not found: {entry_name!r} in {registry_path}")


def discover_workbooks(entry: Any, registry_path: str | Path | None = None) -> list[str]:
    """Return the validated workbook ids for a registry entry.

    ``entry`` may be the entry dict itself or its name, in which case
    the registry at ``registry_path`` (default: the shipped tools.json)
    is parsed directly and the named entry is looked up. Raises
    WorkbookError when the entry is unknown or lists no valid workbooks.
    """
    if isinstance(entry, dict):
        return _validated_workbooks(
            _gate_fn("entry_workbooks")(entry),
            f"registry entry {entry.get('name')!r}",
        )
    if isinstance(entry, str) and entry.strip():
        registry = Path(registry_path) if registry_path is not None else DEFAULT_REGISTRY
        loaded = _load_registry_entry(entry, registry)
        return _validated_workbooks(
            _gate_fn("entry_workbooks")(loaded), f"registry entry {entry!r}"
        )
    raise WorkbookError(
        f"entry must be a registry entry name or entry dict, got {entry!r}"
    )


def resolve_workbook_path(wb: Any, repo_root: str | Path | None = None) -> Path:
    """Resolve one workbook id to an existing path under ``repo_root``.

    Workbook ids are path-like ("docs/workbook.md#section"); any
    ``#fragment`` is stripped before resolution. Absolute ids resolve
    as-is. Raises WorkbookError naming the missing path when the target
    does not exist (file or directory) -- the coverage gap is the error.
    """
    if not isinstance(wb, str) or not wb.strip():
        raise WorkbookError(f"workbook id must be a non-empty string, got {wb!r}")
    path_part = wb.strip().split("#", 1)[0].strip()
    if not path_part:
        raise WorkbookError(f"workbook id has no path component: {wb!r}")
    candidate = Path(path_part)
    if not candidate.is_absolute():
        base = Path(repo_root) if repo_root is not None else DEFAULT_REPO_ROOT
        candidate = base / candidate
    if not candidate.exists():
        raise WorkbookError(
            f"workbook path does not exist: {wb!r} resolved to {candidate}"
            " (coverage gap: workbook not present under the repo root)"
        )
    return candidate


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------


def _validate_checks(checks: Any) -> list[tuple[str, Callable[[], bool]]]:
    if not isinstance(checks, (list, tuple)) or not checks:
        raise WorkbookError(
            "checks must be a non-empty list of (name, callable) pairs"
        )
    pairs: list[tuple[str, Callable[[], bool]]] = []
    for item in checks:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise WorkbookError(
                f"each check must be a (name, callable) pair, got {item!r}"
            )
        name, fn = item
        if not isinstance(name, str) or not name.strip():
            raise WorkbookError(f"check name must be a non-empty string, got {name!r}")
        if not callable(fn):
            raise WorkbookError(f"check {name!r} is not callable: {fn!r}")
        pairs.append((name, fn))
    return pairs


def run_workbook_checks(
    workbook_id: Any,
    evidence_path: Any,
    checks: Any,
) -> dict[str, Any]:
    """Run every workbook check and build the gate verdict for the outcome.

    Each check is a (name, zero-argument callable returning bool) pair.
    All checks run even after a failure (a callable that raises counts
    as a failed check, with its exception recorded); the verdict status
    is "pass" iff every check passed. Inputs are validated before any
    check runs: a missing evidence file or an empty/malformed check
    list raises WorkbookError before any verdict is produced.
    """
    if not isinstance(workbook_id, str) or not workbook_id.strip():
        raise WorkbookError(f"workbook_id must be a non-empty string, got {workbook_id!r}")
    pairs = _validate_checks(checks)
    if evidence_path is None or (isinstance(evidence_path, str) and not evidence_path.strip()):
        raise WorkbookError(f"evidence_path must be a non-empty path, got {evidence_path!r}")
    try:
        evidence = Path(evidence_path)
    except TypeError as exc:
        raise WorkbookError(
            f"evidence_path must be a path, got {evidence_path!r}"
        ) from exc
    if not evidence.is_file():
        raise WorkbookError(f"evidence_path is not a readable file: {evidence}")

    failures: list[str] = []
    for name, fn in pairs:
        try:
            outcome = fn()
        except Exception as exc:  # a crashing check is a failing check
            failures.append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        if not outcome:
            failures.append(name)

    status = "pass" if not failures else "fail"
    verdict: dict[str, Any] = _gate_fn("make_verdict")(
        workbook_id, status, evidence, [name for name, _fn in pairs]
    )
    return verdict


def verify_and_complete(
    record: dict[str, Any],
    entry: dict[str, Any],
    workbook_id: Any,
    evidence_path: Any,
    checks: Any,
) -> dict[str, Any]:
    """Run the workbook checks and complete ``record`` through the gate.

    The verdict is recorded on a copy (the caller's record is never
    mutated) and verdict_gate.complete decides: a failing check, or a
    workbook the entry does not list, propagates the gate's
    VerdictError and no completed record is returned.
    """
    verdict = run_workbook_checks(workbook_id, evidence_path, checks)
    recorded = _gate_fn("record_verdict")(record, verdict)
    completed: dict[str, Any] = _gate_fn("complete")(recorded, entry)
    return completed


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------


def self_test() -> int:
    """Drill discovery, resolution, and gating in a tempdir; 0 iff all behave."""
    failures: list[str] = []

    def report(label: str, ok: bool) -> None:
        print(f"{'PASS' if ok else 'FAIL'}: {label}")
        if not ok:
            failures.append(label)

    def expect_workbook_error(label: str, fn: Callable[[], Any]) -> None:
        try:
            fn()
        except WorkbookError as exc:
            print(f"PASS: {label} refused: {exc}")
            return
        except Exception as exc:
            print(f"FAIL: {label} raised {type(exc).__name__}, expected WorkbookError: {exc}")
            failures.append(label)
            return
        print(f"FAIL: {label} was accepted")
        failures.append(label)

    def expect_verdict_error(label: str, fn: Callable[[], Any]) -> None:
        try:
            fn()
        except VerdictError as exc:
            print(f"PASS: {label} refused: {exc}")
            return
        except Exception as exc:
            print(f"FAIL: {label} raised {type(exc).__name__}, expected VerdictError: {exc}")
            failures.append(label)
            return
        print(f"FAIL: {label} was accepted")
        failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        evidence = base / "evidence.txt"
        evidence.write_bytes(b"evidence v1\n")
        workbook_file = base / "wb-demo.md"
        workbook_file.write_text("# demo workbook\n", encoding="utf-8")
        entry = {"name": "demo-entry", "workbooks": ["wb-demo.md#demo", "wb-extra"]}
        record = {
            "run_id": "run-1",
            "tool": "demo-entry",
            "state": "running",
            "verdicts": [],
        }
        registry = base / "tools.json"
        registry.write_text(
            json.dumps({"version": 1, "tools": [entry]}), encoding="utf-8"
        )

        report(
            "discover by name from registry file",
            discover_workbooks("demo-entry", registry) == entry["workbooks"],
        )
        report(
            "discover from entry dict",
            discover_workbooks(entry) == entry["workbooks"],
        )
        expect_workbook_error(
            "discover entry with no workbooks",
            lambda: discover_workbooks({"name": "empty", "workbooks": []}),
        )
        expect_workbook_error(
            "discover unknown entry name",
            lambda: discover_workbooks("no-such-entry", registry),
        )
        report(
            "resolve strips #fragment and finds the file",
            resolve_workbook_path("wb-demo.md#demo", base) == workbook_file,
        )
        try:
            resolve_workbook_path("wb-absent.md", base)
            missing_named = False
        except WorkbookError as exc:
            missing_named = "wb-absent.md" in str(exc)
        report("resolve missing workbook names the missing path", missing_named)

        gate_entry = {"name": "demo-entry", "workbooks": ["wb-demo"]}
        pristine = copy.deepcopy(record)

        done = verify_and_complete(
            record,
            gate_entry,
            "wb-demo",
            evidence,
            [("check-ok", lambda: True), ("check-also-ok", lambda: True)],
        )
        report(
            "all checks pass completes the record",
            done["state"] == "done" and record == pristine,
        )

        ran: list[str] = []

        def failing() -> bool:
            ran.append("failing")
            return False

        def crashing() -> bool:
            ran.append("crashing")
            raise RuntimeError("boom")

        def passing() -> bool:
            ran.append("passing")
            return True

        expect_verdict_error(
            "failing workbook blocks completion",
            lambda: verify_and_complete(
                record,
                gate_entry,
                "wb-demo",
                evidence,
                [("failing", failing), ("crashing", crashing), ("passing", passing)],
            ),
        )
        report(
            "all checks ran despite failures (no stop-first)",
            ran == ["failing", "crashing", "passing"] and record == pristine,
        )

        verdict = run_workbook_checks(
            "wb-demo", evidence, [("failing", lambda: False), ("ok", lambda: True)]
        )
        report(
            "failing check yields a fail verdict naming all checks",
            verdict["status"] == "fail" and verdict["checks"] == ["failing", "ok"],
        )

        ran_missing: list[str] = []

        def probe() -> bool:
            ran_missing.append("probe")
            return True
        expect_workbook_error(
            "missing evidence errors before any check runs",
            lambda: verify_and_complete(
                record,
                gate_entry,
                "wb-demo",
                base / "absent-evidence.txt",
                [("probe", probe)],
            ),
        )
        report(
            "missing evidence ran no checks and left the record unchanged",
            ran_missing == [] and record == pristine,
        )
        expect_workbook_error(
            "empty checks refused",
            lambda: verify_and_complete(record, gate_entry, "wb-demo", evidence, []),
        )
        expect_verdict_error(
            "unknown workbook refused by the gate",
            lambda: verify_and_complete(
                record, gate_entry, "wb-other", evidence, [("ok", lambda: True)]
            ),
        )
        report("record unchanged after every refusal", record == pristine)
    return 1 if failures else 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _discover_command(entry_name: str, registry_path: Path, repo_root: Path | None) -> int:
    try:
        workbooks = discover_workbooks(entry_name, registry_path=registry_path)
    except WorkbookError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    status = 0
    for workbook in workbooks:
        try:
            resolved = resolve_workbook_path(workbook, repo_root)
        except WorkbookError as exc:
            print(f"MISSING: {workbook} ({exc})")
            status = 1
        else:
            print(f"OK: {workbook} -> {resolved}")
    if status:
        print(
            f"FAIL: entry {entry_name!r} has unresolved workbook paths (see above)",
            file=sys.stderr,
        )
    return status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description=(
            "Workbook verifier: discover registry workbooks and run their"
            " checks through the verdict gate. Checks are callables, so"
            " they run in-process via the API; the CLI only discovers."
        ),
    )
    parser.add_argument(
        "--self-test", action="store_true", help="run in-process gating drills in tempdirs"
    )
    sub = parser.add_subparsers(dest="command")
    discover = sub.add_parser(
        "discover", help="print an entry's workbooks and their resolution status"
    )
    discover.add_argument("entry_name", help="registry entry name")
    discover.add_argument(
        "--registry",
        default=str(DEFAULT_REGISTRY),
        help=f"path to registry JSON (default {DEFAULT_REGISTRY})",
    )
    discover.add_argument(
        "--repo-root",
        default=None,
        help="root workbook paths resolve against (default: this repo's root)",
    )
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.command == "discover":
        repo_root = Path(args.repo_root) if args.repo_root else None
        return _discover_command(args.entry_name, Path(args.registry), repo_root)
    parser.error("a discover subcommand or --self-test is required")
    return 2


if __name__ == "__main__":
    sys.exit(main())
