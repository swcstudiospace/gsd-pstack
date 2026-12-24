#!/usr/bin/env python3
"""Bounded evidence loop with stall-to-HITL escalation (SPE-47139 P5).

Drives a ``body(ctx, iteration_index)`` callable until every evidence
criterion is met, the body/evaluation fails, progress stalls, or the
iteration bound is exhausted. Judgement criteria are never looped on:
any ``kind == "judgement"`` criterion is rejected before the first
iteration. Three consecutive iterations without an increase in the best
met-count escalate to a human (``escalated_hitl``) with the full
iteration evidence attached -- a stalled loop never reports success.

Criteria shape (frozen): ``{"id": str, "kind": "evidence"|"judgement",
"evaluate": callable(ctx) -> (met: bool, evidence: str)}``.

This module is pure in-memory: it writes no run records and holds no
schemas. Callers gate completion through ``verdict_gate.make_verdict``
using the returned iteration evidence. Iteration indices are 0-based.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Mapping
from typing import Any, Callable

__all__ = [
    "LoopError",
    "JudgementCriteriaError",
    "run_loop",
    "format_hitl_evidence",
]

#: Default consecutive no-progress iterations before HITL escalation
#: (programme-owner decision, SPE-47139).
DEFAULT_STALL_LIMIT = 3


class LoopError(Exception):
    """A loop request violates the contract, or a result is unusable."""


class JudgementCriteriaError(LoopError):
    """A judgement criterion was supplied; judgement is never looped on."""


def _validate_bound(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise LoopError(f"{name} must be an int >= 1; got {value!r}")
    if value < 1:
        raise LoopError(f"{name} must be >= 1; got {value!r}")
    return value


def _validate_criteria(criteria: Any) -> list[tuple[str, Callable[..., Any]]]:
    """Validate criteria; return ``[(id, evaluate), ...]`` in input order.

    Every criterion must be kind ``evidence``. A judgement criterion
    raises JudgementCriteriaError here, before any iteration can run.
    """
    if not isinstance(criteria, (list, tuple)) or not criteria:
        raise LoopError(f"criteria must be a non-empty list; got {criteria!r}")
    validated: list[tuple[str, Callable[..., Any]]] = []
    seen: set[str] = set()
    for position, criterion in enumerate(criteria):
        if not isinstance(criterion, Mapping):
            raise LoopError(
                f"criteria[{position}] must be a mapping; got {criterion!r}"
            )
        criterion_id = criterion.get("id")
        if not isinstance(criterion_id, str) or not criterion_id.strip():
            raise LoopError(
                f"criteria[{position}].id must be a non-empty string; "
                f"got {criterion_id!r}"
            )
        if criterion_id in seen:
            raise LoopError(f"duplicate criterion id: {criterion_id!r}")
        seen.add(criterion_id)
        kind = criterion.get("kind")
        if kind == "judgement":
            raise JudgementCriteriaError(
                f"criterion {criterion_id!r} is judgement-based and is "
                "never looped on; convert it to an evidence criterion"
            )
        if kind != "evidence":
            raise LoopError(
                f"criterion {criterion_id!r} kind must be 'evidence'; "
                f"got {kind!r}"
            )
        evaluate = criterion.get("evaluate")
        if not callable(evaluate):
            raise LoopError(
                f"criterion {criterion_id!r} evaluate must be callable; "
                f"got {evaluate!r}"
            )
        validated.append((criterion_id, evaluate))
    return validated


def _evaluate_all(
    validated: list[tuple[str, Callable[..., Any]]], ctx: Any
) -> tuple[list[str], list[str]]:
    """Evaluate every criterion in order; return (met_ids, evidence)."""
    met_ids: list[str] = []
    evidence: list[str] = []
    for criterion_id, evaluate in validated:
        outcome = evaluate(ctx)
        if not isinstance(outcome, (tuple, list)) or len(outcome) != 2:
            raise LoopError(
                f"criterion {criterion_id!r} evaluate must return "
                f"(met, evidence); got {outcome!r}"
            )
        met, text = outcome
        if not isinstance(text, str):
            raise LoopError(
                f"criterion {criterion_id!r} evidence must be a string; "
                f"got {text!r}"
            )
        evidence.append(text)
        if met:
            met_ids.append(criterion_id)
    return met_ids, evidence


def run_loop(
    body: Callable[[Any, int], Any],
    criteria: Any,
    ctx: Any = None,
    max_iterations: int = 10,
    stall_limit: int = DEFAULT_STALL_LIMIT,
    on_iteration: Callable[[dict[str, Any]], Any] | None = None,
) -> dict[str, Any]:
    """Run ``body`` until complete, error, stall-escalation, or bound.

    ``body(ctx, iteration_index)`` may mutate ``ctx`` (a fresh ``{}`` is
    created when ``ctx`` is None). After each body call every criterion
    is evaluated; the iteration record is
    ``{"index", "met_ids", "progress", "evidence"}`` with evidence
    strings in criteria order and ``progress`` the met count.

    Termination:
    - all met -> ``{"status": "complete", "iterations", "verdicts_ready": True}``
    - body/evaluate/on_iteration raises ->
      ``{"status": "error", "error", "iterations"}`` (prior iterations kept)
    - no strict increase over the best progress for ``stall_limit``
      consecutive iterations ->
      ``{"status": "escalated_hitl", "iterations", "reason"}``
    - ``max_iterations`` exhausted ->
      ``{"status": "bound_exhausted", "iterations"}``

    A stall on the final allowed iteration reports ``escalated_hitl``,
    not ``bound_exhausted``: the escalation evidence is never masked by
    the bound. ``on_iteration`` (when given) is called once per recorded
    iteration, including the terminal one.
    """
    if not callable(body):
        raise LoopError(f"body must be callable; got {body!r}")
    if on_iteration is not None and not callable(on_iteration):
        raise LoopError(f"on_iteration must be callable or None; got {on_iteration!r}")
    max_iterations = _validate_bound("max_iterations", max_iterations)
    stall_limit = _validate_bound("stall_limit", stall_limit)
    validated = _validate_criteria(criteria)
    if ctx is None:
        ctx = {}

    iterations: list[dict[str, Any]] = []
    best_progress = 0
    stall_count = 0
    for index in range(max_iterations):
        try:
            body(ctx, index)
            met_ids, evidence = _evaluate_all(validated, ctx)
        except Exception as exc:  # body or criterion failure: stop, keep evidence
            return {
                "status": "error",
                "error": str(exc) or repr(exc),
                "iterations": iterations,
            }
        progress = len(met_ids)
        record = {
            "index": index,
            "met_ids": met_ids,
            "progress": progress,
            "evidence": evidence,
        }
        iterations.append(record)
        if progress > best_progress:
            best_progress = progress
            stall_count = 0
        else:
            stall_count += 1
        if progress == len(validated):
            result: dict[str, Any] = {
                "status": "complete",
                "iterations": iterations,
                "verdicts_ready": True,
            }
        elif stall_count >= stall_limit:
            result = {
                "status": "escalated_hitl",
                "iterations": iterations,
                "reason": (
                    f"no progress increase for {stall_count} consecutive "
                    f"iterations (stall_limit={stall_limit}); best progress "
                    f"{best_progress}/{len(validated)} at iteration {index}"
                ),
            }
        else:
            result = {}
        if on_iteration is not None:
            try:
                on_iteration(record)
            except Exception as exc:
                return {
                    "status": "error",
                    "error": str(exc) or repr(exc),
                    "iterations": iterations,
                }
        if result:
            return result
    return {"status": "bound_exhausted", "iterations": iterations}


def format_hitl_evidence(result: Any) -> str:
    """Render a run_loop result as a human-readable HITL packet.

    Includes every iteration (index, progress, met ids, evidence
    strings), the final iteration's evidence, and the reason when the
    result carries one. Raises LoopError on a malformed result.
    """
    if not isinstance(result, Mapping):
        raise LoopError(f"result must be a mapping; got {result!r}")
    iterations = result.get("iterations")
    if not isinstance(iterations, list):
        raise LoopError(f"result iterations must be a list; got {iterations!r}")
    status = result.get("status", "unknown")
    lines = [
        f"Loop escalation packet (status: {status})",
        f"Iterations recorded: {len(iterations)}",
    ]
    reason = result.get("reason")
    if reason:
        lines.append(f"Reason: {reason}")
    error = result.get("error")
    if error:
        lines.append(f"Error: {error}")
    for record in iterations:
        if not isinstance(record, Mapping):
            raise LoopError(f"iteration record must be a mapping; got {record!r}")
        met_ids = record.get("met_ids", [])
        evidence = record.get("evidence", [])
        lines.append(
            f"Iteration {record.get('index')}: "
            f"progress={record.get('progress')} met={list(met_ids)}"
        )
        for text in evidence:
            lines.append(f"  evidence: {text}")
    if iterations:
        last = iterations[-1]
        last_evidence = last.get("evidence", []) if isinstance(last, Mapping) else []
        lines.append("Last evidence:")
        for text in last_evidence:
            lines.append(f"  - {text}")
    return "\n".join(lines) + "\n"


def self_test() -> int:
    """Scripted in-memory drills for every termination path; 0 iff all pass."""
    failures: list[str] = []

    def report(label: str, ok: bool) -> None:
        print(f"{'PASS' if ok else 'FAIL'}: {label}")
        if not ok:
            failures.append(label)

    # complete: two criteria met at iteration index 1.
    ctx_complete: dict[str, Any] = {"n": 0}

    def body_complete(c: dict[str, Any], _index: int) -> None:
        c["n"] += 1

    complete_criteria = [
        {"id": "c1", "kind": "evidence",
         "evaluate": lambda c: (c["n"] >= 1, f"c1 n={c['n']}")},
        {"id": "c2", "kind": "evidence",
         "evaluate": lambda c: (c["n"] >= 2, f"c2 n={c['n']}")},
    ]
    complete = run_loop(body_complete, complete_criteria, ctx_complete)
    report(
        "complete path",
        complete["status"] == "complete"
        and complete.get("verdicts_ready") is True
        and len(complete["iterations"]) == 2
        and complete["iterations"][1]["index"] == 1
        and complete["iterations"][1]["progress"] == 2,
    )

    # stall-escalate: exactly stall_limit iterations, then HITL.
    never = [
        {"id": "never", "kind": "evidence",
         "evaluate": lambda c: (False, "never met")}
    ]
    stalled = run_loop(lambda c, _i: None, never, {}, max_iterations=10, stall_limit=3)
    report(
        "stall-escalate path",
        stalled["status"] == "escalated_hitl"
        and len(stalled["iterations"]) == 3
        and stalled["iterations"][-1]["index"] == 2
        and "never met" in format_hitl_evidence(stalled),
    )

    # bound: stall_limit above the bound, so the bound wins first.
    bound = run_loop(lambda c, _i: None, never, {}, max_iterations=2, stall_limit=10)
    report(
        "bound-exhausted path",
        bound["status"] == "bound_exhausted" and len(bound["iterations"]) == 2,
    )

    # error: body raises at iteration 1; iteration 0 evidence preserved.
    def body_boom(c: dict[str, Any], index: int) -> None:
        if index == 1:
            raise RuntimeError("boom")
        c["tried"] = True

    errored = run_loop(body_boom, never, {})
    report(
        "error path",
        errored["status"] == "error"
        and errored["error"] == "boom"
        and len(errored["iterations"]) == 1,
    )

    # judgement: rejected before the body is ever called.
    called: list[int] = []
    judged = [
        {"id": "looks-good", "kind": "judgement",
         "evaluate": lambda c: (True, "subjective")}
    ]
    try:
        run_loop(lambda c, i: called.append(i), judged, {})
        rejected = False
    except JudgementCriteriaError:
        rejected = True
    report("judgement-reject path", rejected and called == [])

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Bounded evidence loop with stall-to-HITL escalation.",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run in-memory drills for complete/stall/bound/error/judgement paths",
    )
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    parser.error("--self-test is required")
    return 2


if __name__ == "__main__":
    sys.exit(main())
