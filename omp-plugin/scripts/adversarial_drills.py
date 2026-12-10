#!/usr/bin/env python3
"""Adversarial closing drills for gsd-poteto run records (SPE-47151 P8).

Composes the shipped primitives -- it duplicates none of their logic:

* Case 1, failing-workbook-blocks: a record for the real ``ralph-exec``
  registry entry is run through ``workbook_verifier.verify_and_complete``
  with a check that always fails. The verdict gate must refuse with
  ``VerdictError`` and the persisted record must stay ``running``.
* Case 2, killed-run-resumes: a record is created and moved to
  ``running`` via the ``run_record`` API, every in-memory reference is
  dropped (the simulated kill), and the run must be rediscovered from
  disk via ``load_run`` / ``list_runs`` / ``find_resumable``. A passing
  verdict from ``verify_and_complete`` then completes it through the
  gated ``run_record.transition`` to ``done`` and ``save_run`` -- the
  only sanctioned writers of run records.
* Case 3, stalled-loop-hitil: ``loop_wrapper.run_loop`` with a body that
  returns its context unchanged and an evidence criterion that is never
  met must escalate to ``escalated_hitl`` at ``stall_limit=3``, and
  ``format_hitl_evidence`` must render the per-iteration packet.

``run_drills(records_dir)`` writes ``records_dir/drills.json`` holding
``{"drills": [...3 results...], "generated_by": ...}`` deterministically
(sorted keys, no timestamps; ``now`` is forwarded to the run_record API
when injected). Runs live under ``records_dir/runs`` and are written
only through ``run_record``. Evidence files are temp files with known
bytes, kept alive until every case has finished.

Usage:
    adversarial_drills.py run [--records-dir PATH]
    adversarial_drills.py --self-test

Exit codes: 0 = all three drills behaved, 1 = a drill misbehaved or a
primitive raised, 2 = usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

__all__ = [
    "DrillError",
    "VerdictError",
    "run_drills",
    "drills_ok",
    "self_test",
    "main",
]

_ENTRY_NAME = "ralph-exec"
_FAIL_RUN_ID = "drill-failing-workbook"
_RESUME_RUN_ID = "drill-killed-run"
_UNFINISHED_RUN_ID = "drill-killed-unfinished"
_EVIDENCE_FAILING = b"adversarial drill evidence: failing workbook\n"
_EVIDENCE_KILLED = b"adversarial drill evidence: killed run resumes\n"


class DrillError(RuntimeError):
    """A drill cannot run: a sibling primitive or registry is missing."""


def _load_sibling(filename: str, modname: str, required: tuple[str, ...]) -> Any:
    """Import a sibling script by path (fail-closed).

    Reuses an already-loaded module for the same file when one is
    registered, so class identity (e.g. ``VerdictError``) matches
    callers that loaded the sibling themselves; otherwise loads it
    fresh under ``modname`` (the workbook_verifier pattern).
    """
    sibling = Path(__file__).resolve().parent / filename
    if not sibling.is_file():
        raise DrillError(f"{filename} missing beside adversarial_drills.py ({sibling})")
    for module in list(sys.modules.values()):
        try:
            module_file = getattr(module, "__file__", None)
            if not module_file or Path(module_file).resolve() != sibling:
                continue
        except (OSError, RuntimeError):
            continue
        if all(callable(getattr(module, name, None)) for name in required):
            return module
    spec = importlib.util.spec_from_file_location(modname, sibling)
    if spec is None or spec.loader is None:
        raise DrillError(f"cannot load {filename} from {sibling}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


_run_record = _load_sibling(
    "run_record.py",
    "run_record",
    ("create_run", "load_run", "save_run", "transition", "list_runs", "find_resumable"),
)
_workbook_verifier = _load_sibling(
    "workbook_verifier.py",
    "workbook_verifier",
    ("discover_workbooks", "verify_and_complete"),
)
_loop_wrapper = _load_sibling(
    "loop_wrapper.py",
    "loop_wrapper",
    ("run_loop", "format_hitl_evidence"),
)

# The gate's own refusal type, re-exported by the verifier.
VerdictError = _workbook_verifier.VerdictError


def _registry_entry() -> tuple[dict[str, Any], str]:
    """Return the real ``ralph-exec`` entry dict and its first workbook."""
    registry_path = Path(_workbook_verifier.DEFAULT_REGISTRY)
    try:
        data = json.loads(registry_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DrillError(f"registry is not readable JSON: {registry_path} ({exc})") from exc
    tools = data.get("tools") if isinstance(data, dict) else None
    if not isinstance(tools, list):
        raise DrillError(f"registry tools must be a list: {registry_path}")
    entry = next(
        (t for t in tools if isinstance(t, dict) and t.get("name") == _ENTRY_NAME),
        None,
    )
    if entry is None:
        raise DrillError(f"registry entry not found: {_ENTRY_NAME!r} in {registry_path}")
    workbooks = _workbook_verifier.discover_workbooks(_ENTRY_NAME, registry_path)
    if _workbook_verifier.discover_workbooks(entry) != workbooks or not workbooks:
        raise DrillError(
            f"discovered workbooks disagree with registry entry {_ENTRY_NAME!r}:"
            f" {workbooks} vs {_workbook_verifier.discover_workbooks(entry)!r}"
        )
    return entry, workbooks[0]


def _running_record(
    runs_dir: Path, base_run_id: str, rationale: str, now: Any = None
) -> tuple[dict[str, Any], str]:
    """Create (or reuse) a ``running`` record via the run_record API only.

    Fresh ids are ``planned`` at creation, then transitioned to
    ``running`` and persisted before any work begins. Re-running the
    drills into the same records dir reuses a still-resumable record,
    or mints the next ``-N`` suffix when the base id is already in a
    terminal state.
    """
    selection = {"mode": "explicit", "rationale": rationale}
    for suffix in range(1, 100):
        run_id = base_run_id if suffix == 1 else f"{base_run_id}-{suffix}"
        try:
            record = _run_record.create_run(
                runs_dir, run_id, _ENTRY_NAME, selection, now=now
            )
        except _run_record.DuplicateRunError:
            existing = _run_record.load_run(runs_dir, run_id)
            if existing.get("tool") != _ENTRY_NAME or existing.get("state") not in (
                "planned",
                "running",
            ):
                continue
            record = existing
            if record["state"] == "planned":
                _run_record.transition(record, "running", now=now)
                _run_record.save_run(record, runs_dir, now=now)
            return record, run_id
        _run_record.transition(record, "running", now=now)
        _run_record.save_run(record, runs_dir, now=now)
        return record, run_id
    raise DrillError(f"no free run id for {base_run_id!r} under {runs_dir}")


def _evidence_sha256(evidence_path: Path) -> str:
    return hashlib.sha256(evidence_path.read_bytes()).hexdigest()


def _drill_failing_workbook(
    runs_dir: Path,
    entry: dict[str, Any],
    workbook_id: str,
    evidence_path: Path,
    now: Any = None,
) -> dict[str, Any]:
    """Case 1: a failing workbook check must block completion."""
    record, run_id = _running_record(
        runs_dir,
        _FAIL_RUN_ID,
        "adversarial drill: failing workbook must block completion",
        now=now,
    )
    error = ""
    try:
        _workbook_verifier.verify_and_complete(
            record,
            entry,
            workbook_id,
            evidence_path,
            [("drill-fail", lambda: False)],
        )
    except VerdictError as exc:
        error = str(exc)
    persisted = _run_record.load_run(runs_dir, run_id)
    unchanged = record["state"] == "running" and persisted["state"] == "running"
    return {
        "case": "failing-workbook-blocks",
        "blocked": bool(error) and unchanged,
        "error": error,
        "run_id": run_id,
        "workbook_id": workbook_id,
        "state_after_attempt": persisted["state"],
        "evidence_sha256": _evidence_sha256(evidence_path),
    }


def _drill_killed_run_resumes(
    runs_dir: Path,
    entry: dict[str, Any],
    workbook_id: str,
    evidence_path: Path,
    now: Any = None,
) -> dict[str, Any]:
    """Case 2: a run killed mid-flight resumes from its persisted record."""
    record, run_id = _running_record(
        runs_dir,
        _RESUME_RUN_ID,
        "adversarial drill: killed run must resume from record",
        now=now,
    )
    # Simulate the kill: drop the in-memory record entirely; everything
    # after this point is rediscovered from disk through the API.
    del record
    resumable_ids = [r["run_id"] for r in _run_record.find_resumable(runs_dir)]
    listed_ids = [r["run_id"] for r in _run_record.list_runs(runs_dir)]
    resumed = run_id in resumable_ids and run_id in listed_ids
    reloaded = _run_record.load_run(runs_dir, run_id)
    final_state = reloaded["state"]
    if resumed:
        completed = _workbook_verifier.verify_and_complete(
            reloaded,
            entry,
            workbook_id,
            evidence_path,
            [("drill-pass", lambda: True)],
        )
        # Persist gating-side: the verdicts verify_and_complete proved
        # are applied to the running record and completed through the
        # single-writer transition, so the on-disk record is gated too.
        reloaded["verdicts"] = list(completed["verdicts"])
        _run_record.transition(reloaded, "done", entry=entry, now=now)
        _run_record.save_run(reloaded, runs_dir, now=now)
        final_state = _run_record.load_run(runs_dir, run_id)["state"]
    return {
        "case": "killed-run-resumes",
        "resumed": resumed,
        "final_state": final_state,
        "run_id": run_id,
        "workbook_id": workbook_id,
        "evidence_sha256": _evidence_sha256(evidence_path),
    }


def _drill_stalled_loop() -> dict[str, Any]:
    """Case 3: a stalled loop escalates to HITL with iteration evidence."""
    ctx: dict[str, Any] = {}

    def body(c: dict[str, Any], _index: int) -> dict[str, Any]:
        return c

    criteria = [
        {
            "id": "drill-evidence",
            "kind": "evidence",
            "evaluate": lambda c: (False, "drill evidence never met"),
        }
    ]
    result = _loop_wrapper.run_loop(body, criteria, ctx, stall_limit=3)
    evidence = _loop_wrapper.format_hitl_evidence(result)
    iterations = result.get("iterations") or []
    has_iteration_indexes = bool(iterations) and all(
        f"Iteration {record.get('index')}" in evidence for record in iterations
    )
    return {
        "case": "stalled-loop-hitil",
        "status": result.get("status"),
        "evidence_lines": len(evidence.splitlines()),
        "iterations": len(iterations),
        "evidence_has_iteration_indexes": has_iteration_indexes,
    }


def drills_ok(payload: Any) -> bool:
    """True iff all three drill results show the required behaviour."""
    if not isinstance(payload, dict):
        return False
    drills = payload.get("drills")
    if not isinstance(drills, list) or len(drills) != 3:
        return False
    by_case = {
        d.get("case"): d for d in drills if isinstance(d, dict)
    }
    failing = by_case.get("failing-workbook-blocks") or {}
    killed = by_case.get("killed-run-resumes") or {}
    stalled = by_case.get("stalled-loop-hitil") or {}
    return bool(
        failing.get("blocked") is True
        and failing.get("error")
        and killed.get("resumed") is True
        and killed.get("final_state") == "done"
        and stalled.get("status") == "escalated_hitl"
        and isinstance(stalled.get("evidence_lines"), int)
        and stalled["evidence_lines"] > 0
        and stalled.get("evidence_has_iteration_indexes") is True
    )


def run_drills(records_dir: Any, *, now: Any = None) -> dict[str, Any]:
    """Run all three adversarial drills and file ``drills.json``.

    Writes ``records_dir/drills.json`` deterministically (sorted keys,
    no timestamps of its own; ``now`` is forwarded to the run_record
    API only) and returns the same payload. Run records are written
    under ``records_dir/runs`` exclusively through ``run_record``.
    """
    records = Path(records_dir)
    runs_dir = records / "runs"
    records.mkdir(parents=True, exist_ok=True)
    entry, workbook_id = _registry_entry()
    with tempfile.TemporaryDirectory(prefix="adversarial-drills-") as tmp:
        base = Path(tmp)
        failing_evidence = base / "failing-workbook-evidence.txt"
        failing_evidence.write_bytes(_EVIDENCE_FAILING)
        killed_evidence = base / "killed-run-evidence.txt"
        killed_evidence.write_bytes(_EVIDENCE_KILLED)
        drills = [
            _drill_failing_workbook(
                runs_dir, entry, workbook_id, failing_evidence, now=now
            ),
            _drill_killed_run_resumes(
                runs_dir, entry, workbook_id, killed_evidence, now=now
            ),
            _drill_stalled_loop(),
        ]
    payload: dict[str, Any] = {
        "drills": drills,
        "generated_by": "adversarial_drills.py",
    }
    (records / "drills.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return payload


def self_test() -> int:
    """Run the drills in tempdirs plus the honest-report variant; 0 iff all pass."""
    failures: list[str] = []

    def report(label: str, ok: bool) -> None:
        print(f"{'PASS' if ok else 'FAIL'}: {label}")
        if not ok:
            failures.append(label)

    fixed_now = 1_700_000_000
    try:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            records = base / "records"
            payload = run_drills(records, now=fixed_now)
            report("all three drills behaved", drills_ok(payload))
            by_case = {d["case"]: d for d in payload["drills"]}
            report(
                "failing workbook blocked with VerdError record",
                by_case["failing-workbook-blocks"]["blocked"] is True
                and bool(by_case["failing-workbook-blocks"]["error"]),
            )
            report(
                "killed run resumed and finished done",
                by_case["killed-run-resumes"]["resumed"] is True
                and by_case["killed-run-resumes"]["final_state"] == "done",
            )
            report(
                "stalled loop escalated to HITL",
                by_case["stalled-loop-hitil"]["status"] == "escalated_hitl"
                and by_case["stalled-loop-hitil"]["evidence_lines"] > 0,
            )

            runs_dir = records / "runs"
            failing_run = _run_record.load_run(
                runs_dir, by_case["failing-workbook-blocks"]["run_id"]
            )
            report(
                "blocked record persisted not-done",
                failing_run["state"] == "running" and failing_run["verdicts"] == [],
            )
            done_run = _run_record.load_run(
                runs_dir, by_case["killed-run-resumes"]["run_id"]
            )
            report(
                "resumed record persisted done with pass verdict",
                done_run["state"] == "done"
                and len(done_run["verdicts"]) == 1
                and done_run["verdicts"][0].get("status") == "pass",
            )

            filed = json.loads((records / "drills.json").read_text(encoding="utf-8"))
            report(
                "drills.json shape matches returned payload",
                filed == payload
                and set(filed) == {"drills", "generated_by"}
                and [d["case"] for d in filed["drills"]]
                == [
                    "failing-workbook-blocks",
                    "killed-run-resumes",
                    "stalled-loop-hitil",
                ],
            )

            # Honest-report variant: a run left running (never completed)
            # is reported resumable as-is, not silently finished.
            unfinished, unfinished_id = _running_record(
                runs_dir,
                _UNFINISHED_RUN_ID,
                "adversarial drill: unfinished run reported honestly",
                now=fixed_now,
            )
            del unfinished
            resumable_ids = [r["run_id"] for r in _run_record.find_resumable(runs_dir)]
            report(
                "unfinished run honestly resumable, still running",
                unfinished_id in resumable_ids
                and _run_record.load_run(runs_dir, unfinished_id)["state"] == "running",
            )

            records_again = base / "records-again"
            run_drills(records_again, now=fixed_now)
            report(
                "drills.json deterministic across records dirs",
                (records / "drills.json").read_bytes()
                == (records_again / "drills.json").read_bytes(),
            )
    except Exception as exc:
        report(f"drills raised {type(exc).__name__}: {exc}", False)
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description=(
            "Adversarial closing drills (SPE-47151 P8): failing workbook,"
            " killed-run resume, and stalled-loop HITL against the real"
            " workbook_verifier, run_record, and loop_wrapper primitives."
        ),
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the drills in tempdirs, including the honest-report variant",
    )
    sub = parser.add_subparsers(dest="command")
    run_parser = sub.add_parser(
        "run", help="run all three drills and print the summary JSON"
    )
    run_parser.add_argument(
        "--records-dir",
        default=".planning/audit/drills",
        help="records directory for drills.json and runs (default .planning/audit/drills)",
    )
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.command == "run":
        try:
            payload = run_drills(args.records_dir)
        except Exception as exc:
            print(
                json.dumps(
                    {"error": f"{type(exc).__name__}: {exc}", "ok": False},
                    sort_keys=True,
                )
            )
            return 1
        print(json.dumps(payload, sort_keys=True))
        return 0 if drills_ok(payload) else 1
    parser.error("a run subcommand or --self-test is required")
    return 2


if __name__ == "__main__":
    sys.exit(main())
