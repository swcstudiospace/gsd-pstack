#!/usr/bin/env python3
"""Budget-aware scheduling (Core 40 feature F33).

Data shapes
-----------
Schedule request
    {"run": str, "shape": {nodes, edges, depth, tools},
     "budget_seconds": float}. The run's forecast cost comes from the
    F25 graph-shape cost model (workbook_retrieval.fit_cost_model /
    forecast) fitted over historical run records supplied by the
    caller.

Decision
    {"run", "forecast_seconds", "budget_seconds", "decision",
     "reason"} where decision is "scheduled" when forecast <= budget
    and "deferred" otherwise. A deferral ALWAYS carries its reason:
    the forecast, the budget, and the overage.

Deferral record
    A deferred decision is appended as one JSON object per line to
    the deferral log the caller names (--deferrals file). Scheduling
    artefacts live outside .gsd/: the Core runner remains the single
    writer of run records, and this module never writes one. A
    deferred run is not dispatched; the record is the evidence that
    it was considered and held, with the reason.

Standard library only. Exit codes: 0 ok (scheduled or deferred --
both are decisions, not errors), 1 check failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import workbook_retrieval  # noqa: E402


def decide(request: dict[str, Any], coefficients: list[float]) -> dict[str, Any]:
    """Scheduled when the forecast fits the budget, else deferred."""
    estimate = workbook_retrieval.forecast(coefficients, request["shape"])
    budget = float(request["budget_seconds"])
    if estimate <= budget:
        return {
            "run": request["run"],
            "forecast_seconds": round(estimate, 3),
            "budget_seconds": budget,
            "decision": "scheduled",
            "reason": (f"forecast {estimate:.3f}s fits budget "
                       f"{budget:.3f}s"),
        }
    return {
        "run": request["run"],
        "forecast_seconds": round(estimate, 3),
        "budget_seconds": budget,
        "decision": "deferred",
        "reason": (f"forecast {estimate:.3f}s exceeds budget "
                   f"{budget:.3f}s by {estimate - budget:.3f}s; "
                   "run deferred before dispatch"),
    }


def record_deferral(path: Path, decision: dict[str, Any]) -> dict[str, Any]:
    """Append a deferred decision to the deferral log; returns it."""
    record = {**decision,
              "deferred_at": datetime.now(timezone.utc).isoformat()}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")
    return record


def schedule(request: dict[str, Any], coefficients: list[float],
             deferrals: Path | None) -> dict[str, Any]:
    """Decide, and record the deferral when the decision is deferred."""
    decision = decide(request, coefficients)
    if decision["decision"] == "deferred" and deferrals is not None:
        return record_deferral(deferrals, decision)
    return decision


def self_test() -> int:
    import tempfile

    checks = 0

    def check(cond: bool, label: str) -> None:
        nonlocal checks
        checks += 1
        if not cond:
            print(f"SELF-TEST FAIL: {label}")
            raise SystemExit(1)

    # Cost law: 10 seconds per node, nothing else.
    coefficients = [0.0, 10.0, 0.0, 0.0]
    small = {"run": "run-small", "shape": {"nodes": 2, "edges": 1,
                                           "depth": 2, "tools": 1},
             "budget_seconds": 100.0}
    big = {"run": "run-big", "shape": {"nodes": 50, "edges": 49,
                                       "depth": 4, "tools": 1},
           "budget_seconds": 100.0}
    d_small = decide(small, coefficients)
    check(d_small["decision"] == "scheduled",
          f"under-budget run scheduled: {d_small}")
    d_big = decide(big, coefficients)
    check(d_big["decision"] == "deferred",
          f"over-budget run deferred: {d_big}")
    check("exceeds budget" in d_big["reason"]
          and "500.000" in d_big["reason"],
          f"deferral reason names forecast and budget: {d_big['reason']}")
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "deferrals.jsonl"
        recorded = schedule(big, coefficients, log)
        check(recorded["decision"] == "deferred"
              and "deferred_at" in recorded,
              "deferral recorded with timestamp")
        lines = log.read_text(encoding="utf-8").strip().splitlines()
        check(len(lines) == 1
              and json.loads(lines[0])["run"] == "run-big",
              "deferral log holds exactly the deferred run")
        schedule(small, coefficients, log)
        check(len(log.read_text(encoding="utf-8").strip().splitlines()) == 1,
              "scheduled runs are not written to the deferral log")
    print(f"SELF-TEST OK ({checks} checks)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--request", type=Path, default=None,
                        help="schedule request JSON file")
    parser.add_argument("--history", type=Path, default=None,
                        help="JSON list of historical run records used "
                             "to fit the cost model")
    parser.add_argument("--coefficients", default=None,
                        help="comma-separated model coefficients "
                             "(overrides --history)")
    parser.add_argument("--deferrals", type=Path, default=None,
                        help="deferral log file (JSON lines)")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.request is None:
        parser.print_usage(sys.stderr)
        return 2
    request = json.loads(args.request.read_text(encoding="utf-8"))
    if args.coefficients:
        coefficients = [float(x) for x in args.coefficients.split(",")]
    elif args.history is not None:
        records = json.loads(args.history.read_text(encoding="utf-8"))
        samples = []
        for record in records:
            actual = workbook_retrieval.run_actual_seconds(record)
            if actual is not None:
                samples.append((workbook_retrieval.run_shape(record), actual))
        coefficients = workbook_retrieval.fit_cost_model(samples)
    else:
        parser.print_usage(sys.stderr)
        return 2
    decision = schedule(request, coefficients, args.deferrals)
    print(json.dumps(decision, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
