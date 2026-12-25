#!/usr/bin/env python3
"""Single-writer run records for gsd-poteto orchestration (SPE-47134 P4).

A run record is the on-disk contract for one tool run::

    .gsd/runs/<run_id>.json
    {
      "run_id": str, "tool": str,
      "state": "planned" | "running" | "done" | "failed",
      "selection": {"mode": "explicit" | "autonomous" | "ambiguous",
                    "rationale": str},
      "verdicts": [{"workbook_id": str, "status": "pass" | "fail",
                    "evidence_path": str, "evidence_digest": str,
                    "checks": [str]}],
      "created_at": int, "updated_at": int   # epoch seconds
    }

The store lives under ``.gsd/`` -- the Core-owned run-record area the
Phase 3 boundary map assigns to Core (Phase 4 reconciliation, STATE
decision 18). ``.planning/`` holds GSD lifecycle truth written by
GSD-Core's own writers; Core run records never live there.

Contract (enforced here, not by convention):

* Create-before-work: callers MUST ``create_run`` (state ``planned``, file
  written) before doing any work for the run. A duplicate ``run_id`` is
  refused with :class:`DuplicateRunError`; resuming an existing run goes
  through ``load_run`` + ``save_run`` instead.
* Single writer: ``save_run`` is the ONLY sanctioned write API for these
  records after creation (creation publishes a complete file exclusively).
  ``runner.py`` records (``.gsd/<tool>/runs/``) are a separate domain with
  their own states and writer.
  ``ALLOWED_WRITERS`` names the only modules allowed to terminate a run:
  this module and ``verdict_gate.py``. ``scan_single_writer`` statically
  flags any other script/test that writes to the runs directory.
* Legal transitions only: ``planned -> running -> done|failed``.
  ``transition(record, "done", entry=...)`` MUST pass
  ``verdict_gate.assert_completable`` -- ``done`` without a registry entry,
  or without a completable verdict set, raises. The gate module is imported
  lazily (by path, from this directory) inside the transition so this module
  loads even while the gate lane has not landed yet; at ``done`` time a
  missing gate fails closed.
* ``transition`` mutates the in-memory record only; persisting it is the
  caller's next step via ``save_run`` (single-writer rule above).

CLI::

    run_record.py create RUN_ID TOOL [--runs-dir DIR]
                      [--mode explicit|autonomous|ambiguous]
                      [--rationale TEXT]
    run_record.py show RUN_ID [--runs-dir DIR]
    run_record.py list [--runs-dir DIR]
    run_record.py resumable [--runs-dir DIR]
    run_record.py scan [--repo ROOT]        # exit 1 on violations
    run_record.py --self-test
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import inspect
import json
import os
import re
import sys
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

DEFAULT_RUNS_DIR = Path(".gsd") / "runs"
RUNS_MARKER = ".gsd/runs"
STATES = ("planned", "running", "done", "failed")
SELECTION_MODES = ("explicit", "autonomous", "ambiguous")
LEGAL_EDGES = {
    "planned": frozenset({"running"}),
    "running": frozenset({"done", "failed"}),
    "done": frozenset(),
    "failed": frozenset(),
}
RESUMABLE_STATES = frozenset({"planned", "running"})

# The only sanctioned writers of run records. verdict_gate.py may rewrite a
# record at gate time (e.g. recomputing evidence digests); every other file
# must go through save_run in this module. Enforced by scan_single_writer.
ALLOWED_WRITERS = frozenset({"run_record.py", "verdict_gate.py"})

_RUN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}")
_WRITE_RE = re.compile(
    r"(?:\bopen\s*\(|\.write_text\s*\(|\.write_bytes\s*\(|\.write\s*\("
    r"|\bos\.replace\s*\(|\bos\.rename\s*\(|\bshutil\.move\s*\()"
)


class RunRecordError(ValueError):
    """A run record (or a request to touch one) violates the contract."""


class DuplicateRunError(RunRecordError):
    """create_run was asked to overwrite an existing run_id."""


class IllegalTransitionError(RunRecordError):
    """transition() was asked for an edge outside LEGAL_EDGES."""


# ---------------------------------------------------------------------------
# Validation / timestamps
# ---------------------------------------------------------------------------


def _epoch(now: Any = None) -> int:
    """Resolve an injectable clock value to epoch seconds.

    Accepts None (wall clock), an int/float epoch, a ``datetime``, or a
    zero-argument callable returning any of those (tests inject a fake).
    """
    value = now() if callable(now) else now
    if value is None:
        return int(time.time())
    if isinstance(value, datetime):
        return int(value.timestamp())
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RunRecordError(
            f"now must be epoch seconds, a datetime, or a callable; got {value!r}"
        )
    return int(value)


def _validate_run_id(run_id: Any) -> str:
    if (
        not isinstance(run_id, str)
        or not _RUN_ID_RE.fullmatch(run_id)
        or run_id.endswith(".json")
    ):
        raise RunRecordError(f"invalid run_id: {run_id!r}")
    return run_id


def _validate_tool(tool: Any) -> str:
    if not isinstance(tool, str) or not tool.strip():
        raise RunRecordError(f"tool must be a non-empty string; got {tool!r}")
    return tool


def _normalize_selection(selection: Any) -> dict[str, str]:
    if not isinstance(selection, dict):
        raise RunRecordError(f"selection must be an object; got {selection!r}")
    mode = selection.get("mode")
    if mode not in SELECTION_MODES:
        raise RunRecordError(
            f"selection.mode must be one of {SELECTION_MODES}; got {mode!r}"
        )
    rationale = selection.get("rationale", "")
    if not isinstance(rationale, str):
        raise RunRecordError(f"selection.rationale must be a string; got {rationale!r}")
    if mode == "autonomous" and not rationale.strip():
        raise RunRecordError(
            "autonomous selection requires a non-empty rationale"
            " (tool, top-3 scores, mode are logged by the selection lane)"
        )
    return {"mode": mode, "rationale": rationale}


def _validate_record(record: Any) -> dict[str, Any]:
    """Check the persisted shape; return a clean copy safe to serialize."""
    if not isinstance(record, dict):
        raise RunRecordError(f"run record must be an object; got {record!r}")
    _validate_run_id(record.get("run_id"))
    _validate_tool(record.get("tool"))
    if record.get("state") not in STATES:
        raise RunRecordError(
            f"record.state must be one of {STATES}; got {record.get('state')!r}"
        )
    _normalize_selection(record.get("selection"))
    verdicts = record.get("verdicts", [])
    if not isinstance(verdicts, list) or not all(
        isinstance(v, dict) for v in verdicts
    ):
        raise RunRecordError("record.verdicts must be a list of objects")
    for key in ("created_at", "updated_at"):
        value = record.get(key)
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, (int, float))
        ):
            raise RunRecordError(f"record.{key} must be epoch seconds; got {value!r}")
    # Keys starting with "_" are caller-private and never persisted.
    return {k: v for k, v in record.items() if not k.startswith("_")}


def _runs_dir(runs_dir: Any = None) -> Path:
    return Path(runs_dir) if runs_dir is not None else DEFAULT_RUNS_DIR


def run_path(runs_dir: Any, run_id: str) -> Path:
    """Path of the record file for ``run_id`` under ``runs_dir``."""
    return _runs_dir(runs_dir) / f"{_validate_run_id(run_id)}.json"


def _resolve_load_target(runs_dir: Any, run_id: str | None) -> Path:
    if run_id is None:
        # A single path argument: either a record file or a run_id under the
        # default runs dir.
        candidate = Path(runs_dir)
        if candidate.suffix == ".json" or candidate.is_file():
            return candidate
        return run_path(DEFAULT_RUNS_DIR, str(runs_dir))
    return run_path(runs_dir, run_id)


def _resolve_save_target(record: dict[str, Any], runs_dir: Any) -> Path:
    if runs_dir is None:
        return run_path(DEFAULT_RUNS_DIR, record["run_id"])
    candidate = Path(runs_dir)
    if candidate.suffix == ".json":
        return candidate
    return run_path(candidate, record["run_id"])


def _dump(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


# ---------------------------------------------------------------------------
# Create / load / save (single writer)
# ---------------------------------------------------------------------------


def create_run(
    runs_dir: Any = None,
    run_id: str | None = None,
    tool: str | None = None,
    selection: Any = None,
    now: Any = None,
) -> dict[str, Any]:
    """Create a run record in state ``planned`` BEFORE any work begins.

    Writes ``<runs_dir>/<run_id>.json`` (default ``.gsd/runs``)
    exclusively: an existing file for ``run_id`` raises
    :class:`DuplicateRunError` (resume via ``load_run`` + ``save_run``).
    ``now`` is an injectable clock (epoch s / datetime / callable).
    The runs directory must be on a filesystem with hard links; without
    them creation is refused (:class:`RunRecordError`).
    """
    if run_id is None or tool is None or selection is None:
        raise RunRecordError("create_run requires run_id, tool and selection")
    _validate_run_id(run_id)
    _validate_tool(tool)
    normalized = _normalize_selection(selection)
    ts = _epoch(now)
    record: dict[str, Any] = {
        "run_id": run_id,
        "tool": tool,
        "state": "planned",
        "selection": normalized,
        "verdicts": [],
        "created_at": ts,
        "updated_at": ts,
    }
    path = run_path(runs_dir, run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(f".{run_id}.{uuid.uuid4().hex}.new")
    try:
        # link() publishes the complete file, and fails if the id is taken.
        try:
            fsio.atomic_write(staged, _dump(_validate_record(record)))
            os.link(staged, path)
        finally:
            # A leftover staged file is harmless; failing here would not be.
            with contextlib.suppress(OSError):
                staged.unlink()
    except FileExistsError as exc:
        raise DuplicateRunError(
            f"run {run_id!r} already exists at {path};"
            " load and save_run to resume, never overwrite via create_run"
        ) from exc
    except OSError as exc:
        raise RunRecordError(f"cannot create run record {path}: {exc}") from exc
    return record


def load_run(runs_dir: Any, run_id: str | None = None) -> dict[str, Any]:
    """Load and validate one run record.

    ``load_run(runs_dir, run_id)`` is the canonical form;
    ``load_run(path)`` (a ``.json`` file) is also accepted.
    """
    path = _resolve_load_target(runs_dir, run_id)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise RunRecordError(f"run record not found: {path}") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise RunRecordError(f"cannot read run record {path}: {exc}") from exc
    try:
        record = json.loads(text)
    except (ValueError, RecursionError) as exc:
        # ValueError covers JSONDecodeError and over-long integer literals.
        raise RunRecordError(f"run record {path} is not valid JSON: {exc}") from exc
    return _validate_record(record)


def save_run(
    record: dict[str, Any], runs_dir: Any = None, *, now: Any = None
) -> dict[str, Any]:
    """Persist ``record`` -- the ONLY sanctioned write API for run records.

    Updates ``updated_at`` from the injectable clock, validates the shape,
    and replaces the file atomically (temp file in the same dir + rename).
    ``runs_dir`` may be a directory (default ``.gsd/runs``) or, for
    tests, an explicit ``.json`` file path.
    """
    clean = _validate_record(record)
    clean["updated_at"] = _epoch(now)
    if clean.get("created_at") is None:
        clean["created_at"] = clean["updated_at"]
    record["updated_at"] = clean["updated_at"]
    record.setdefault("created_at", clean["created_at"])
    target = _resolve_save_target(clean, runs_dir)
    try:
        fsio.atomic_write(target, _dump(clean))
    except OSError as exc:
        raise RunRecordError(f"cannot save run record {target}: {exc}") from exc
    return record


# ---------------------------------------------------------------------------
# Transitions (done is gated by verdict_gate)
# ---------------------------------------------------------------------------


def _load_verdict_gate() -> Any:
    """Import the sibling verdict_gate module by path (lazy, fail-closed)."""
    sibling = Path(__file__).resolve().parent / "verdict_gate.py"
    if not sibling.is_file():
        raise RunRecordError(
            f"verdict_gate.py missing beside run_record.py ({sibling});"
            " refusing to complete a run without the gate"
        )
    spec = importlib.util.spec_from_file_location("verdict_gate", sibling)
    if spec is None or spec.loader is None:
        raise RunRecordError(f"cannot load verdict_gate from {sibling}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["verdict_gate"] = module
    spec.loader.exec_module(module)
    return module


def _assert_completable(record: dict[str, Any], entry: Any) -> None:
    """Call verdict_gate.assert_completable, adapting to its parameter names.

    The gate lane owns the exact signature; map by parameter name
    (entry/record/verdicts/tool/workbooks) instead of guessing positionally.
    A False return or a raised exception is a refusal, re-raised as
    RunRecordError chained from the gate's own error.
    """
    module = _load_verdict_gate()
    fn = getattr(module, "assert_completable", None)
    if not callable(fn):
        raise RunRecordError("verdict_gate has no callable assert_completable")
    try:
        params = [
            p
            for p in inspect.signature(fn).parameters.values()
            if p.kind
            in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
    except (TypeError, ValueError):
        params = []
    if not params:
        args: tuple[Any, ...] = (entry, record)
    else:
        by_name: dict[str, Any] = {
            "entry": entry,
            "registry_entry": entry,
            "reg_entry": entry,
            "tool_entry": entry,
            "selected_entry": entry,
            "record": record,
            "run": record,
            "run_record": record,
            "run_dict": record,
            "verdicts": record.get("verdicts", []),
            "tool": record.get("tool"),
            "tool_name": record.get("tool"),
            "workbooks": entry.get("workbooks", []) if isinstance(entry, dict) else [],
            "workbook": entry.get("workbooks", []) if isinstance(entry, dict) else [],
        }
        fallback = iter([entry, record])
        args = tuple(
            by_name.get(p.name.lower(), next(fallback, record)) for p in params
        )
    try:
        result = fn(*args)
    except RunRecordError:
        raise
    except Exception as exc:  # the gate's refusal types are its own
        raise RunRecordError(
            f"verdict_gate refused completion of run {record.get('run_id')!r}: {exc}"
        ) from exc
    if result is False or (isinstance(result, dict) and result.get("ok") is False):
        raise RunRecordError(
            f"verdict_gate refused completion of run {record.get('run_id')!r}"
        )


def transition(
    record: dict[str, Any],
    to_state: str,
    entry: Any = None,
    *,
    now: Any = None,
) -> dict[str, Any]:
    """Move ``record`` along a legal edge; mutate in memory, then save_run.

    Legal edges: planned->running, running->done, running->failed.
    ``to_state="done"`` requires the registry ``entry`` and a passing
    ``verdict_gate.assert_completable(entry, record)``; anything else raises
    before the state changes. Persist with :func:`save_run` afterwards.
    """
    _validate_record(record)
    current = record["state"]
    if to_state not in STATES:
        raise IllegalTransitionError(
            f"unknown target state {to_state!r}; expected one of {STATES}"
        )
    if to_state not in LEGAL_EDGES[current]:
        raise IllegalTransitionError(
            f"illegal transition {current} -> {to_state}"
            f" (legal: {sorted(LEGAL_EDGES[current]) or 'none'})"
        )
    if to_state == "done":
        if entry is None:
            raise RunRecordError(
                "transition to done requires the registry entry"
                " (entry=...); done without entry/verdict is refused"
            )
        _assert_completable(record, entry)
    record["state"] = to_state
    record["updated_at"] = _epoch(now)
    return record


# ---------------------------------------------------------------------------
# Listing / resumable
# ---------------------------------------------------------------------------


def list_runs(runs_dir: Any = None) -> list[dict[str, Any]]:
    """All run records under ``runs_dir``, sorted by run_id ([] if absent).

    A file that is not a valid record is reported on stderr and skipped.
    """
    directory = _runs_dir(runs_dir)
    if not directory.is_dir():
        return []
    records = []
    for path in sorted(directory.glob("*.json")):
        try:
            records.append(load_run(path))
        except RunRecordError as exc:
            print(f"warning: skipped: {exc}", file=sys.stderr)
    return sorted(records, key=lambda r: r["run_id"])


def find_resumable(runs_dir: Any = None) -> list[dict[str, Any]]:
    """Runs left in planned|running -- the killed-run resume candidates."""
    return [r for r in list_runs(runs_dir) if r["state"] in RESUMABLE_STATES]


# ---------------------------------------------------------------------------
# Single-writer scan
# ---------------------------------------------------------------------------


def scan_single_writer(root: Any = ".") -> list[str]:
    """Flag non-allowed files that write to the runs directory.

    Scans ``<root>/omp-plugin/scripts/*.py`` and ``<root>/tests/*.py`` for a
    write-pattern call (open/write/write_text/replace/rename/move) on a line
    that also targets the runs dir marker (``.gsd/runs``), or through a
    variable assigned from a marker expression. Files named in
    ``ALLOWED_WRITERS`` are exempt. Returns ``path:line: text`` violations
    with paths relative to ``root`` when possible.
    """
    base = Path(root)
    violations: list[str] = []
    candidates: list[Path] = []
    for sub in ("omp-plugin/scripts", "tests"):
        directory = base / sub
        if directory.is_dir():
            candidates.extend(sorted(directory.glob("*.py")))
    for path in candidates:
        if path.name in ALLOWED_WRITERS:
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError) as exc:
            raise RunRecordError(f"cannot read {path} for scan: {exc}") from exc
        try:
            shown = str(path.relative_to(base.resolve()))
        except ValueError:
            shown = str(path)
        marker_vars: set[str] = set()
        for lineno, line in enumerate(lines, 1):
            assign = re.match(r"\s*([A-Za-z_]\w*)\s*=(?!=).*", line)
            if assign and RUNS_MARKER in line:
                marker_vars.add(assign.group(1))
            targets_marker = RUNS_MARKER in line or any(
                re.search(rf"\b{re.escape(var)}\b", line) for var in marker_vars
            )
            if targets_marker and _WRITE_RE.search(line):
                violations.append(f"{shown}:{lineno}: {line.strip()}")
    return violations


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    selection = {"mode": "explicit", "rationale": "self-test"}
    with tempfile.TemporaryDirectory() as tmp:
        runs = Path(tmp) / "runs"
        record = create_run(runs, "self-1", "self-tool", selection, now=1000)
        expect(record["state"] == "planned", "create: state planned")
        expect(record["created_at"] == 1000, "create: injectable clock")
        expect(
            (runs / "self-1.json").is_file(), "create: file exists before work"
        )
        try:
            create_run(runs, "self-1", "self-tool", selection, now=1001)
            expect(False, "create: duplicate run_id refused")
        except DuplicateRunError:
            expect(True, "create: duplicate run_id refused")

        try:
            transition(record, "done", entry={"name": "x"})
            expect(False, "transition: planned->done refused")
        except IllegalTransitionError:
            expect(True, "transition: planned->done refused")

        transition(record, "running", now=1002)
        saved = save_run(record, runs, now=1003)
        loaded = load_run(runs, "self-1")
        expect(
            loaded["state"] == "running" and loaded["updated_at"] == 1003,
            "save/load: roundtrip",
        )
        expect(saved is record, "save: returns the record")

        try:
            transition(loaded, "done")
            expect(False, "transition: done without entry refused")
        except RunRecordError:
            expect(True, "transition: done without entry refused")

        transition(loaded, "failed", now=1004)
        save_run(loaded, runs, now=1004)
        create_run(runs, "self-2", "self-tool", selection, now=1005)
        resumable_ids = [r["run_id"] for r in find_resumable(runs)]
        expect(resumable_ids == ["self-2"], "resumable: planned only here")

        # Positive done path is exercised here only when the gate lane has
        # landed; test_run_record.py covers it (skipped while absent).
        gate_path = Path(__file__).resolve().parent / "verdict_gate.py"
        if gate_path.is_file():
            evidence = Path(tmp) / "evidence.txt"
            evidence.write_text("self-test evidence\n", encoding="utf-8")
            digest = hashlib.sha256(evidence.read_bytes()).hexdigest()
            done_record = create_run(
                runs, "self-3", "self-tool", selection, now=1006
            )
            transition(done_record, "running", now=1007)
            done_record["verdicts"] = [
                {
                    "workbook_id": "wb-self",
                    "status": "pass",
                    "evidence_path": str(evidence),
                    "evidence_digest": digest,
                    "checks": ["self-test check"],
                }
            ]
            entry = {
                "name": "self-tool",
                "selection_cues": ["self"],
                "subagent_kind": "task",
                "skills": [],
                "workbooks": ["wb-self"],
                "termination": "self-test",
                "failure_behaviour": "self-test",
                "coverage_status": "covered",
            }
            try:
                transition(done_record, "done", entry=entry, now=1008)
                expect(done_record["state"] == "done", "transition: gated done")
            except RunRecordError as exc:
                expect(False, f"transition: gated done ({exc})")
        else:
            print("SKIP transition: gated done (verdict_gate.py not landed yet)")

        # Single-writer scan: clean tree passes, seeded writer fails.
        repo = Path(tmp) / "repo"
        scripts = repo / "omp-plugin" / "scripts"
        scripts.mkdir(parents=True)
        marker = ".gsd/" + "runs"
        good = scripts / "good_reader.py"
        good.write_text(
            "from pathlib import Path\n"
            f"p = Path('{marker}/x.json')\nprint(p.read_text())\n",
            encoding="utf-8",
        )
        expect(scan_single_writer(repo) == [], "scan: clean tree passes")
        bad = scripts / "bad_writer.py"
        bad.write_text(
            "from pathlib import Path\n"
            f"Path('{marker}/bad.json').write_text('{{}}')\n",
            encoding="utf-8",
        )
        hits = scan_single_writer(repo)
        expect(
            len(hits) == 1 and "bad_writer.py:2" in hits[0],
            "scan: seeded writer flagged file:line",
        )

    return 1 if failures else 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description=(
            "Single-writer run records under .gsd/runs"
            " (create-before-work, gated done transitions)."
        ),
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    sub = parser.add_subparsers(dest="command")

    p_create = sub.add_parser("create", help="create a planned run record")
    p_create.add_argument("run_id")
    p_create.add_argument("tool")
    p_create.add_argument("--runs-dir", default=None)
    p_create.add_argument("--mode", default="explicit", choices=list(SELECTION_MODES))
    p_create.add_argument("--rationale", default="")

    p_show = sub.add_parser("show", help="print one run record as JSON")
    p_show.add_argument("run_id")
    p_show.add_argument("--runs-dir", default=None)

    p_list = sub.add_parser("list", help="print all run records as JSON")
    p_list.add_argument("--runs-dir", default=None)

    p_res = sub.add_parser("resumable", help="print planned|running records")
    p_res.add_argument("--runs-dir", default=None)

    p_scan = sub.add_parser(
        "scan", help="single-writer scan of scripts+tests (exit 1 on violations)"
    )
    p_scan.add_argument("--repo", default=".")

    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.command is None:
        parser.print_help()
        return 2

    try:
        if args.command == "create":
            record = create_run(
                args.runs_dir,
                args.run_id,
                args.tool,
                {"mode": args.mode, "rationale": args.rationale},
            )
            print(json.dumps(record, indent=2, sort_keys=True))
            return 0
        if args.command == "show":
            print(
                json.dumps(
                    load_run(_runs_dir(args.runs_dir), args.run_id),
                    indent=2,
                    sort_keys=True,
                )
            )
            return 0
        if args.command == "list":
            print(json.dumps(list_runs(args.runs_dir), indent=2, sort_keys=True))
            return 0
        if args.command == "resumable":
            print(
                json.dumps(
                    find_resumable(args.runs_dir), indent=2, sort_keys=True
                )
            )
            return 0
        if args.command == "scan":
            violations = scan_single_writer(args.repo)
            for violation in violations:
                print(violation)
            if violations:
                return 1
            print("OK: single-writer scan passed")
            return 0
    except RunRecordError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
