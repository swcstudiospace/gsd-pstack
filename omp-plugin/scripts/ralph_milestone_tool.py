#!/usr/bin/env python3
"""Ralph milestone tool: a bounded evidence loop around a Milestone (SPE-47143 P6).

Composes the P5/P4 siblings instead of duplicating them:

- ``loop_wrapper.run_loop`` drives the iterations (evidence criteria only,
  stall-to-HITL escalation, bound exhaustion) around an injected
  ``milestone_body(ctx, iteration_index)`` -- the GSD milestone process step
  (discuss/plan/execute per phase). Production runs inject the real phase
  execution; the CLI default body only re-reads phase state from disk.
- ``run_record`` is the single writer of run records: the record is created
  (``planned``) and moved to ``running`` before any work, so a killed run is
  discoverable via ``find_resumable``. Terminal states are persisted with
  ``save_run``; the loop summary rides on the record as the additive ``loop``
  field (``run_record._validate_record`` tolerates extra non-underscore keys).
- ``workbook_verifier`` / ``verdict_gate`` gate completion: a failed workbook
  verdict after loop completion is ``rework_required``, never ``done``.

Judgement criteria are hardened where a checkable form is supplied via the
``hardeners`` mapping (``{criterion_id: evidence-check callable}``); a
judgement criterion without a hardener is collected into ``hitl_required``
and the tool returns ``escalated_hitl`` before looping -- judgement is never
looped on.

Stdlib-only. Run with ``--self-test`` for in-memory drills, or
``run --repo .`` to loop over the on-disk ``.planning`` phase state.
"""

from __future__ import annotations

import argparse
import importlib.util
import itertools
import json
import sys
import tempfile
import time
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

__all__ = [
    "RalphMilestoneError",
    "TOOL_NAME",
    "DEFAULT_REGISTRY",
    "milestone_criteria",
    "harden_criteria",
    "read_phase_statuses",
    "roadmap_body",
    "run_milestone_tool",
    "self_test",
    "main",
]

TOOL_NAME = "ralph-milestone"
DEFAULT_REGISTRY = (
    Path(__file__).resolve().parent.parent / "registry" / "tools.json"
)

_SIBLING_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "loop_wrapper": ("run_loop", "LoopError", "JudgementCriteriaError"),
    "run_record": (
        "create_run",
        "save_run",
        "transition",
        "load_run",
        "find_resumable",
        "RunRecordError",
    ),
    "verdict_gate": (
        "make_verdict",
        "record_verdict",
        "assert_completable",
        "load_registry_entry",
        "VerdictError",
    ),
    "workbook_verifier": ("run_workbook_checks", "WorkbookError", "VerdictError"),
}

_MODULE_CACHE: dict[str, Any] = {}
_RUN_COUNTER = itertools.count(1)


class RalphMilestoneError(Exception):
    """A milestone-tool request violates the contract (typed, fail-closed)."""


def _load_sibling(name: str) -> Any:
    """Import a sibling script by path, reusing a compatible loaded copy.

    Mirrors ``workbook_verifier._load_verdict_gate``: a module already
    registered for the same file (so exception-class identity matches
    callers that loaded the sibling themselves) is reused; otherwise the
    sibling is loaded fresh under its canonical name.
    """
    cached = _MODULE_CACHE.get(name)
    if cached is not None:
        return cached
    sibling = Path(__file__).resolve().parent / f"{name}.py"
    if not sibling.is_file():
        raise RalphMilestoneError(
            f"{name}.py missing beside ralph_milestone_tool.py ({sibling});"
            " refusing to run the milestone tool without it"
        )
    required = _SIBLING_REQUIREMENTS.get(name, ())
    for module in list(sys.modules.values()):
        try:
            module_file = getattr(module, "__file__", None)
            if not module_file or Path(module_file).resolve() != sibling:
                continue
        except (OSError, RuntimeError):
            continue
        if all(callable(getattr(module, attr, None)) for attr in required):
            _MODULE_CACHE[name] = module
            return module
    spec = importlib.util.spec_from_file_location(name, sibling)
    if spec is None or spec.loader is None:
        raise RalphMilestoneError(f"cannot load {name} from {sibling}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    _MODULE_CACHE[name] = module
    return module


# ---------------------------------------------------------------------------
# Small validation helpers
# ---------------------------------------------------------------------------


def _validate_bound(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise RalphMilestoneError(f"{name} must be an int >= 1; got {value!r}")
    return value


def _epoch(now: Any = None) -> int:
    value = now() if callable(now) else now
    if value is None:
        return int(time.time())
    if isinstance(value, datetime):
        return int(value.timestamp())
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RalphMilestoneError(
            f"now must be epoch seconds, a datetime, or a callable; got {value!r}"
        )
    return int(value)


def _generate_run_id(now: Any) -> str:
    return f"ralph-milestone-{_epoch(now)}-{next(_RUN_COUNTER)}"


def _phase_label(value: Any, position: int) -> str:
    if isinstance(value, bool):
        raise RalphMilestoneError(
            f"phase_statuses[{position}].phase must be a label; got {value!r}"
        )
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise RalphMilestoneError(
        f"phase_statuses[{position}].phase must be a non-empty label; got {value!r}"
    )


def _normalize_status(entry: Any, position: int) -> dict[str, Any]:
    if not isinstance(entry, Mapping):
        raise RalphMilestoneError(
            f"phase_statuses[{position}] must be a mapping; got {entry!r}"
        )
    if "phase" not in entry:
        raise RalphMilestoneError(
            f"phase_statuses[{position}] must carry a 'phase' label; got {entry!r}"
        )
    complete = entry.get("complete", False)
    if not isinstance(complete, bool):
        raise RalphMilestoneError(
            f"phase_statuses[{position}].complete must be a bool; got {complete!r}"
        )
    verification = entry.get("verification", "")
    if not isinstance(verification, str):
        raise RalphMilestoneError(
            f"phase_statuses[{position}].verification must be a string;"
            f" got {verification!r}"
        )
    return {
        "phase": _phase_label(entry.get("phase"), position),
        "complete": complete,
        "verification": verification,
    }


def _normalize_statuses(phase_statuses: Any) -> list[dict[str, Any]]:
    if not isinstance(phase_statuses, (list, tuple)):
        raise RalphMilestoneError(
            f"phase_statuses must be a list of mappings; got {phase_statuses!r}"
        )
    return [
        _normalize_status(entry, position)
        for position, entry in enumerate(phase_statuses)
    ]


def _validate_workbook_shape(workbook_checks: Any) -> list[tuple[Any, Any, Any]]:
    if workbook_checks is None:
        return []
    if not isinstance(workbook_checks, (list, tuple)):
        raise RalphMilestoneError(
            "workbook_checks must be a list of (workbook_id, evidence_path,"
            f" checks) triples; got {workbook_checks!r}"
        )
    entries: list[tuple[Any, Any, Any]] = []
    for position, entry in enumerate(workbook_checks):
        if not isinstance(entry, (list, tuple)) or len(entry) != 3:
            raise RalphMilestoneError(
                f"workbook_checks[{position}] must be a (workbook_id,"
                f" evidence_path, checks) triple; got {entry!r}"
            )
        entries.append((entry[0], entry[1], entry[2]))
    return entries


# ---------------------------------------------------------------------------
# Criteria derivation and hardening
# ---------------------------------------------------------------------------


def _phase_evaluate(phase_label: str, index: int) -> Callable[[Any], tuple[bool, str]]:
    """Criterion evaluator reading the live status list from ``ctx``."""

    def evaluate(ctx: Any) -> tuple[bool, str]:
        statuses = ctx.get("phase_statuses") if isinstance(ctx, Mapping) else None
        entry: Any = None
        if isinstance(statuses, (list, tuple)):
            candidate = statuses[index] if index < len(statuses) else None
            if isinstance(candidate, Mapping) and (
                str(candidate.get("phase", "")).strip() == phase_label
            ):
                entry = candidate
            if entry is None:
                for candidate in statuses:
                    if isinstance(candidate, Mapping) and (
                        str(candidate.get("phase", "")).strip() == phase_label
                    ):
                        entry = candidate
                        break
        if entry is None:
            return (
                False,
                f"phase {phase_label}: no status in ctx['phase_statuses']",
            )
        complete = entry.get("complete") is True
        verification = entry.get("verification", "")
        return (
            complete,
            f"phase {phase_label}: complete={complete}"
            f" verification={verification!r}",
        )

    return evaluate


def milestone_criteria(phase_statuses: Any) -> list[dict[str, Any]]:
    """Derive one evidence criterion per phase status (pure function).

    Input: a list of ``{"phase": label, "complete": bool,
    "verification": str}`` mappings. Output: evidence criteria
    ``{"id": "phase-N-complete", "kind": "evidence", "evaluate": fn}``
    (N is the 1-based position). Each ``evaluate(ctx)`` re-reads
    ``ctx["phase_statuses"]`` -- the live list the loop body refreshes each
    iteration -- and is met iff that phase's entry is complete. Statuses
    are validated (typed ``RalphMilestoneError``); an empty list yields an
    empty criteria list (the loop itself rejects empty criteria).
    """
    statuses = _normalize_statuses(phase_statuses)
    criteria: list[dict[str, Any]] = []
    for index, status in enumerate(statuses):
        criteria.append(
            {
                "id": f"phase-{index + 1}-complete",
                "kind": "evidence",
                "evaluate": _phase_evaluate(status["phase"], index),
            }
        )
    return criteria


def harden_criteria(
    criteria: Any, hardeners: Any = None
) -> tuple[list[dict[str, Any]], list[str]]:
    """Harden judgement criteria where a checkable form was supplied.

    ``hardeners`` maps criterion id -> evidence-check callable with the
    loop_wrapper evaluate shape ``fn(ctx) -> (met, evidence)``. Returns
    ``(hardened, hitl_required)``: evidence criteria pass through (copied);
    a judgement criterion with a hardener becomes an evidence criterion
    (id preserved, ``hardened_from="judgement"`` noted, hardener as
    ``evaluate``); a judgement criterion without one lands in
    ``hitl_required`` (ids, input order) and is excluded from the looped
    criteria. Malformed input raises ``RalphMilestoneError``.
    """
    if not isinstance(criteria, (list, tuple)):
        raise RalphMilestoneError(f"criteria must be a list; got {criteria!r}")
    if hardeners is None:
        hardeners = {}
    if not isinstance(hardeners, Mapping):
        raise RalphMilestoneError(
            f"hardeners must be a mapping of criterion id to callable;"
            f" got {hardeners!r}"
        )
    for hardener_id, hardener in hardeners.items():
        if not callable(hardener):
            raise RalphMilestoneError(
                f"hardeners[{hardener_id!r}] must be callable; got {hardener!r}"
            )
    hardened: list[dict[str, Any]] = []
    hitl_required: list[str] = []
    seen: set[str] = set()
    for position, criterion in enumerate(criteria):
        if not isinstance(criterion, Mapping):
            raise RalphMilestoneError(
                f"criteria[{position}] must be a mapping; got {criterion!r}"
            )
        criterion_id = criterion.get("id")
        if not isinstance(criterion_id, str) or not criterion_id.strip():
            raise RalphMilestoneError(
                f"criteria[{position}].id must be a non-empty string;"
                f" got {criterion_id!r}"
            )
        if criterion_id in seen:
            raise RalphMilestoneError(f"duplicate criterion id: {criterion_id!r}")
        seen.add(criterion_id)
        kind = criterion.get("kind")
        if kind == "evidence":
            hardened.append(dict(criterion))
        elif kind == "judgement":
            hardener = hardeners.get(criterion_id)
            if hardener is None:
                hitl_required.append(criterion_id)
            else:
                hardened.append(
                    {
                        "id": criterion_id,
                        "kind": "evidence",
                        "evaluate": hardener,
                        "hardened_from": "judgement",
                    }
                )
        else:
            raise RalphMilestoneError(
                f"criterion {criterion_id!r} kind must be 'evidence' or"
                f" 'judgement'; got {kind!r}"
            )
    return hardened, hitl_required


# ---------------------------------------------------------------------------
# On-disk phase state (CLI default body; pure filesystem)
# ---------------------------------------------------------------------------


def _frontmatter_status(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return ""
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if line.startswith("status:"):
            value = line.split(":", 1)[1].strip().strip("'\"")
            return value
    return ""


def read_phase_statuses(repo_root: Any) -> list[dict[str, Any]]:
    """Read phase completion from ``<repo>/.planning/phases/*/`` on disk.

    Each immediate subdirectory of ``phases/`` is one phase; its status is
    the ``status:`` frontmatter field of its ``NN-VERIFICATION.md`` file
    (``passed`` means complete). This is the repo's own planning-closure
    convention and needs no external tool. A repo with no phase directories
    yields ``[]``.
    """
    phases_dir = Path(repo_root) / ".planning" / "phases"
    statuses: list[dict[str, Any]] = []
    if not phases_dir.is_dir():
        return statuses
    for phase_dir in sorted(p for p in phases_dir.iterdir() if p.is_dir()):
        candidates = sorted(phase_dir.glob("*-VERIFICATION.md")) or sorted(
            phase_dir.glob("VERIFICATION.md")
        )
        verification = _frontmatter_status(candidates[0]) if candidates else ""
        statuses.append(
            {
                "phase": phase_dir.name,
                "complete": verification == "passed",
                "verification": verification,
            }
        )
    return statuses


def roadmap_body(repo_root: Any) -> Callable[[Any, int], None]:
    """Default CLI body: refresh ``ctx["phase_statuses"]`` from disk.

    Performs NO phase work itself (documented honestly): real phase
    execution is the injected ``milestone_body`` in production runs. The
    CLI default proves the loop over whatever phase state is already on
    disk.
    """
    root = Path(repo_root)

    def body(ctx: Any, _index: int) -> None:
        if not isinstance(ctx, dict):
            raise RalphMilestoneError(f"ctx must be a dict; got {ctx!r}")
        ctx["phase_statuses"] = read_phase_statuses(root)

    return body


# ---------------------------------------------------------------------------
# Record persistence helpers (run_record stays the single writer)
# ---------------------------------------------------------------------------


def _loop_summary(
    status: str,
    iterations: Any,
    hitl_required: Any = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "status": status,
        "iterations": [
            {
                "index": record.get("index"),
                "met_ids": list(record.get("met_ids", [])),
                "progress": record.get("progress"),
            }
            for record in (iterations or [])
            if isinstance(record, Mapping)
        ],
        "hitl_required": list(hitl_required or []),
    }
    if extra:
        summary.update(extra)
    return summary


def _finish_failed(
    run_record: Any,
    record: dict[str, Any],
    runs_dir: Path,
    summary: dict[str, Any],
    now: Any,
) -> dict[str, Any]:
    record["loop"] = summary
    run_record.transition(record, "failed", now=now)
    run_record.save_run(record, runs_dir, now=now)
    return record


def _evidence_path(runs_dir: Path, run_id: str) -> Path:
    # Beside the runs directory, never inside it: run_record is the only
    # writer inside the runs directory.
    return runs_dir.parent / f"{run_id}-loop-evidence.json"


def _write_loop_evidence(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def _load_entry(verdict_gate: Any, registry_path: Any) -> dict[str, Any]:
    path = Path(registry_path) if registry_path is not None else DEFAULT_REGISTRY
    entry = verdict_gate.load_registry_entry(path, TOOL_NAME)
    workbooks = entry.get("workbooks")
    if (
        not isinstance(workbooks, list)
        or not workbooks
        or not all(isinstance(w, str) and w.strip() for w in workbooks)
    ):
        raise RalphMilestoneError(
            f"registry entry {TOOL_NAME!r} in {path} lists no workbooks;"
            " completion cannot be gated"
        )
    return entry


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------


def run_milestone_tool(
    repo_root: Any,
    milestone_body: Any,
    workbook_checks: Any = None,
    hardeners: Any = None,
    max_iterations: int = 10,
    stall_limit: int = 3,
    run_id: Any = None,
    now: Any = None,
    *,
    criteria: Any = None,
    phase_statuses: Any = None,
    runs_dir: Any = None,
    registry_path: Any = None,
) -> dict[str, Any]:
    """Run the Ralph milestone loop and persist its run record.

    ``milestone_body(ctx, iteration_index)`` is the injected GSD milestone
    process step; it may mutate ``ctx`` (notably ``ctx["phase_statuses"]``,
    refreshed each iteration). Criteria come from ``criteria`` when given,
    else derived from ``phase_statuses``, else read from disk under
    ``repo_root``. ``workbook_checks`` is a list of ``(workbook_id,
    evidence_path, checks)`` triples for ``workbook_verifier``; ``hardeners``
    maps judgement criterion ids to evidence-check callables.

    Returns a dict with ``status`` in ``complete`` / ``escalated_hitl`` /
    ``bound_exhausted`` / ``error`` / ``rework_required``, the full loop
    ``iterations``, the persisted ``loop`` summary and the final run
    ``record``. Malformed requests raise ``RalphMilestoneError`` before any
    record is created; every terminal path after creation persists the
    record (``done`` only via the verdict gate, everything else ``failed``).
    """
    loop_wrapper = _load_sibling("loop_wrapper")
    run_record = _load_sibling("run_record")
    verdict_gate = _load_sibling("verdict_gate")
    workbook_verifier = _load_sibling("workbook_verifier")

    if not callable(milestone_body):
        raise RalphMilestoneError(
            f"milestone_body must be callable(ctx, iteration_index);"
            f" got {milestone_body!r}"
        )
    max_iterations = _validate_bound("max_iterations", max_iterations)
    stall_limit = _validate_bound("stall_limit", stall_limit)
    workbook_entries = _validate_workbook_shape(workbook_checks)

    repo = Path(repo_root)
    runs = Path(runs_dir) if runs_dir is not None else repo / ".planning" / "runs"
    rid = run_id if run_id is not None else _generate_run_id(now)

    # 1. Record FIRST: created and running before any work begins.
    try:
        record = run_record.create_run(
            runs,
            rid,
            TOOL_NAME,
            {"mode": "explicit", "rationale": "named tool invocation"},
            now=now,
        )
    except Exception as exc:
        raise RalphMilestoneError(
            f"cannot create run record {rid!r} under {runs}: {exc}"
        ) from exc
    run_record.transition(record, "running", now=now)
    run_record.save_run(record, runs, now=now)

    # 2. Criteria derivation + judgement hardening (pre-loop).
    try:
        if phase_statuses is not None:
            initial_statuses = _normalize_statuses(phase_statuses)
        else:
            initial_statuses = read_phase_statuses(repo)
        if criteria is not None:
            base_criteria = criteria
        else:
            base_criteria = milestone_criteria(initial_statuses)
        hardened, hitl_required = harden_criteria(base_criteria, hardeners)
    except RalphMilestoneError as exc:
        summary = _loop_summary("error", [], extra={"error": str(exc)})
        _finish_failed(run_record, record, runs, summary, now)
        return {
            "status": "error",
            "error": str(exc),
            "run_id": rid,
            "iterations": [],
            "loop": summary,
            "record": record,
            "record_state": "failed",
        }

    if hitl_required:
        summary = _loop_summary("escalated_hitl", [], hitl_required)
        _finish_failed(run_record, record, runs, summary, now)
        return {
            "status": "escalated_hitl",
            "reason": "judgement criteria require HITL",
            "hitl_required": list(hitl_required),
            "run_id": rid,
            "iterations": [],
            "loop": summary,
            "record": record,
            "record_state": "failed",
        }

    # 3. The bounded evidence loop around the injected milestone body.
    ctx: dict[str, Any] = {"phase_statuses": initial_statuses}

    def body_wrapper(loop_ctx: Any, index: int) -> None:
        milestone_body(loop_ctx, index)

    try:
        loop_result = loop_wrapper.run_loop(
            body_wrapper,
            hardened,
            ctx,
            max_iterations=max_iterations,
            stall_limit=stall_limit,
        )
    except loop_wrapper.LoopError as exc:
        summary = _loop_summary("error", [], extra={"error": str(exc)})
        _finish_failed(run_record, record, runs, summary, now)
        return {
            "status": "error",
            "error": str(exc),
            "run_id": rid,
            "iterations": [],
            "loop": summary,
            "record": record,
            "record_state": "failed",
        }

    loop_status = loop_result.get("status")
    iterations = loop_result.get("iterations", [])
    summary = _loop_summary(
        str(loop_status),
        iterations,
        extra={
            key: loop_result[key]
            for key in ("reason", "error")
            if key in loop_result
        },
    )

    if loop_status != "complete":
        _finish_failed(run_record, record, runs, summary, now)
        result: dict[str, Any] = {
            "status": loop_status,
            "run_id": rid,
            "iterations": iterations,
            "loop": summary,
            "record": record,
            "record_state": "failed",
        }
        for key in ("reason", "error"):
            if key in loop_result:
                result[key] = loop_result[key]
        return result

    # 4. Loop complete: gate completion through the workbook verdicts.
    record["loop"] = summary
    try:
        entry = _load_entry(verdict_gate, registry_path)
    except Exception as exc:
        error_summary = _loop_summary(
            "error", iterations, extra={"error": str(exc)}
        )
        _finish_failed(run_record, record, runs, error_summary, now)
        return {
            "status": "error",
            "error": str(exc),
            "run_id": rid,
            "iterations": iterations,
            "loop": error_summary,
            "record": record,
            "record_state": "failed",
        }

    working = record
    try:
        if workbook_entries:
            for workbook_id, evidence_path, checks in workbook_entries:
                verdict = workbook_verifier.run_workbook_checks(
                    workbook_id, evidence_path, checks
                )
                working = verdict_gate.record_verdict(working, verdict)
        else:
            evidence_path = _evidence_path(runs, rid)
            _write_loop_evidence(
                evidence_path,
                {
                    "run_id": rid,
                    "tool": TOOL_NAME,
                    "loop": summary,
                    "criteria": [c.get("id") for c in hardened],
                },
            )
            verdict = verdict_gate.make_verdict(
                entry["workbooks"][0],
                "pass",
                evidence_path,
                ["milestone-loop-complete"],
            )
            working = verdict_gate.record_verdict(working, verdict)
        run_record.transition(working, "done", entry=entry, now=now)
    except (
        verdict_gate.VerdictError,
        workbook_verifier.WorkbookError,
        run_record.RunRecordError,
    ) as exc:
        # A failed workbook verdict is rework, never done: the failing
        # verdicts are recorded on the failed record, honestly.
        _finish_failed(
            run_record,
            working,
            runs,
            _loop_summary(
                "rework_required", iterations, extra={"reason": str(exc)}
            ),
            now,
        )
        return {
            "status": "rework_required",
            "reason": str(exc),
            "run_id": rid,
            "iterations": iterations,
            "loop": working["loop"],
            "verdicts": working.get("verdicts", []),
            "record": working,
            "record_state": "failed",
        }
    except OSError as exc:
        error_summary = _loop_summary(
            "error", iterations, extra={"error": str(exc)}
        )
        _finish_failed(run_record, working, runs, error_summary, now)
        return {
            "status": "error",
            "error": str(exc),
            "run_id": rid,
            "iterations": iterations,
            "loop": error_summary,
            "record": working,
            "record_state": "failed",
        }

    run_record.save_run(working, runs, now=now)
    return {
        "status": "complete",
        "run_id": rid,
        "iterations": iterations,
        "loop": summary,
        "verdicts": working.get("verdicts", []),
        "record": working,
        "record_state": "done",
    }


# ---------------------------------------------------------------------------
# Self-test and CLI
# ---------------------------------------------------------------------------


def self_test() -> int:
    """Tempdir drills for every terminal path; 0 iff all pass."""
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    def statuses(*rows: tuple[str, bool, str]) -> list[dict[str, Any]]:
        return [
            {"phase": phase, "complete": complete, "verification": verification}
            for phase, complete, verification in rows
        ]

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        runs = base / "runs"

        # Completes in 2 iterations.
        def completing_body(ctx: Any, index: int) -> None:
            if index == 0:
                ctx["phase_statuses"][0].update(
                    complete=True, verification="passed"
                )
            elif index == 1:
                ctx["phase_statuses"][1].update(
                    complete=True, verification="passed"
                )

        result = run_milestone_tool(
            base,
            completing_body,
            phase_statuses=statuses(
                ("01", False, "pending"), ("02", False, "pending")
            ),
            runs_dir=runs,
            run_id="self-complete",
            now=1700000000,
        )
        expect(result["status"] == "complete", "self-test: complete status")
        expect(len(result["iterations"]) == 2, "self-test: 2 iterations")
        expect(result["record_state"] == "done", "self-test: record done")
        expect(
            result["loop"]["iterations"][1]["met_ids"]
            == ["phase-1-complete", "phase-2-complete"],
            "self-test: loop summary final met ids",
        )

        # Stall escalates to HITL.
        result = run_milestone_tool(
            base,
            lambda ctx, _i: None,
            phase_statuses=statuses(("01", False, "pending")),
            runs_dir=runs,
            run_id="self-stall",
            stall_limit=2,
            now=1700000000,
        )
        expect(
            result["status"] == "escalated_hitl", "self-test: stall escalates"
        )
        expect(result["record_state"] == "failed", "self-test: stall not done")

        # Judgement without hardener escalates pre-loop; body never runs.
        calls: list[int] = []
        result = run_milestone_tool(
            base,
            lambda ctx, i: calls.append(i),
            criteria=[
                {
                    "id": "looks-good",
                    "kind": "judgement",
                    "evaluate": lambda ctx: (True, "vibes"),
                }
            ],
            runs_dir=runs,
            run_id="self-judgement",
            now=1700000000,
        )
        expect(
            result["status"] == "escalated_hitl"
            and result["hitl_required"] == ["looks-good"]
            and calls == []
            and result["iterations"] == [],
            "self-test: judgement escalates pre-loop",
        )

        # Judgement with hardener loops as evidence.
        def counted_body(ctx: Any, _index: int) -> None:
            ctx["n"] = ctx.get("n", 0) + 1

        result = run_milestone_tool(
            base,
            counted_body,
            hardeners={
                "looks-good": lambda ctx: (
                    ctx.get("n", 0) >= 1,
                    f"n={ctx.get('n', 0)}",
                )
            },
            criteria=[{"id": "looks-good", "kind": "judgement"}],
            runs_dir=runs,
            run_id="self-hardened",
            now=1700000000,
        )
        expect(result["status"] == "complete", "self-test: hardened completes")

        # Failing workbook check after loop-complete is rework, never done.
        verdict_gate = _load_sibling("verdict_gate")
        entry = _load_entry(verdict_gate, None)
        evidence = base / "evidence.txt"
        evidence.write_text("self-test evidence\n", encoding="utf-8")
        result = run_milestone_tool(
            base,
            lambda ctx, _i: None,
            workbook_checks=[
                (
                    entry["workbooks"][0],
                    evidence,
                    [("will-fail", lambda: False)],
                )
            ],
            phase_statuses=statuses(("01", True, "passed")),
            runs_dir=runs,
            run_id="self-workbook",
            now=1700000000,
        )
        expect(
            result["status"] == "rework_required"
            and result["record_state"] == "failed"
            and result["verdicts"]
            and result["verdicts"][0]["status"] == "fail",
            "self-test: workbook fail is rework, verdict recorded",
        )

    return 1 if failures else 0


def _positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be >= 1; got {text!r}")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        prog="ralph_milestone_tool.py",
        description="Ralph milestone loop tool (ralph-milestone).",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run tempdir drills for every terminal path",
    )
    subparsers = parser.add_subparsers(dest="command")
    run_parser = subparsers.add_parser(
        "run", allow_abbrev=False, help="loop over on-disk phase state"
    )
    run_parser.add_argument("--repo", default=".", help="repository root")
    run_parser.add_argument(
        "--max-iterations", type=_positive_int, default=10
    )
    run_parser.add_argument("--stall-limit", type=_positive_int, default=3)
    run_parser.add_argument("--run-id", default=None)
    run_parser.add_argument("--runs-dir", default=None)
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.command != "run":
        parser.error("expected the 'run' subcommand or --self-test")
        return 2
    try:
        result = run_milestone_tool(
            args.repo,
            roadmap_body(args.repo),
            max_iterations=args.max_iterations,
            stall_limit=args.stall_limit,
            run_id=args.run_id,
            runs_dir=args.runs_dir,
        )
    except RalphMilestoneError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}))
        return 1
    output = {key: value for key, value in result.items() if key != "record"}
    print(json.dumps(output, indent=2, sort_keys=True))
    return 0 if result.get("status") == "complete" else 1


if __name__ == "__main__":
    sys.exit(main())
