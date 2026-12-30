#!/usr/bin/env python3
"""Loop convergence guardrails (Core 40 F26).

``loop_wrapper.py`` escalates a *stalled* evidence loop to HITL, but
nothing in Core detects an *oscillating* loop -- one that keeps moving
without converging (state A -> B -> A -> B ...) -- nor halts any loop at
a hard budget with an adjudication packet.  This module is that guard:

* A loop body is driven step by step; each step's state is hashed.
* A state hash seen before (a cycle of any period) is an oscillation:
  the loop halts immediately with reason ``oscillation``.
* Exhausting ``budget`` steps without the body's ``done`` signal halts
  with reason ``budget``.
* Either halt emits an ADJUDICATION PACKET: the halt reason, the cycle
  (for oscillation), the full step history with state hashes, and the
  last state -- everything a human adjudicator needs, as one JSON
  object.  Convergence (body signals done) returns the final state.

The built-in oscillating fixture (states alternating A/B) is exercised
by ``--self-test`` and by ``run --fixture oscillating``.

CLI::

    convergence_guard.py run --fixture oscillating|converging [--budget N]
    convergence_guard.py --self-test

Exit codes: 0 converged, 1 halted (packet printed), 2 usage.
Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from typing import Any, Callable

EXIT_OK, EXIT_HALTED, EXIT_USAGE = 0, 1, 2

DEFAULT_BUDGET = 50


def state_hash(state: Any) -> str:
    return hashlib.sha256(json.dumps(state, sort_keys=True, default=str).encode()).hexdigest()[:16]


def guard(
    body: Callable[[Any, int], tuple[Any, bool]],
    initial: Any,
    *,
    budget: int = DEFAULT_BUDGET,
) -> dict[str, Any]:
    """Drive ``body(state, step) -> (new_state, done)`` under the guard.

    Returns a result dict: ``outcome`` is ``converged`` | ``oscillation``
    | ``budget``; non-converged outcomes carry ``packet``.
    """
    if budget < 1:
        raise ValueError("budget must be >= 1")
    state = initial
    seen: dict[str, int] = {state_hash(state): 0}
    history: list[dict[str, Any]] = [{"step": 0, "hash": state_hash(state), "state": state}]
    for step in range(1, budget + 1):
        state, done = body(state, step)
        h = state_hash(state)
        history.append({"step": step, "hash": h, "state": state})
        if done:
            return {
                "outcome": "converged",
                "steps": step,
                "final_state": state,
                "packet": None,
            }
        if h in seen:
            cycle = [e["state"] for e in history[seen[h] :]]
            packet = {
                "kind": "adjudication_packet",
                "halt_reason": "oscillation",
                "cycle_first_seen_step": seen[h],
                "halted_at_step": step,
                "cycle": cycle,
                "history": history,
            }
            return {
                "outcome": "oscillation",
                "steps": step,
                "final_state": state,
                "packet": packet,
            }
        seen[h] = step
    packet = {
        "kind": "adjudication_packet",
        "halt_reason": "budget",
        "budget": budget,
        "halted_at_step": budget,
        "cycle": None,
        "history": history,
    }
    return {
        "outcome": "budget",
        "steps": budget,
        "final_state": state,
        "packet": packet,
    }


def oscillating_body(state: Any, step: int) -> tuple[Any, bool]:
    return ("B" if state == "A" else "A"), False


def converging_body(state: Any, step: int) -> tuple[Any, bool]:
    nxt = int(state) + 1
    return nxt, nxt >= 5


def divergent_body(state: Any, step: int) -> tuple[Any, bool]:
    return int(state) + 1, False


FIXTURES = {
    "oscillating": (oscillating_body, "A"),
    "converging": (converging_body, 0),
    "divergent": (divergent_body, 0),
}


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []
    out = guard(oscillating_body, "A", budget=50)
    checks.append(("oscillating fixture halts as oscillation", out["outcome"] == "oscillation"))
    checks.append(("halt is early (step 2), not at budget", out["steps"] == 2))
    packet = out["packet"] or {}
    checks.append(("adjudication packet names the cycle", packet.get("cycle") == ["A", "B", "A"]))
    checks.append(("packet carries full history", len(packet.get("history", [])) == 3))
    out = guard(converging_body, 0, budget=50)
    checks.append(
        (
            "converging fixture converges",
            out["outcome"] == "converged" and out["final_state"] == 5,
        )
    )
    out = guard(divergent_body, 0, budget=7)
    checks.append(
        (
            "non-converging loop halts at budget",
            out["outcome"] == "budget" and out["steps"] == 7,
        )
    )
    checks.append(("budget packet records the budget", (out["packet"] or {}).get("budget") == 7))
    out = guard(oscillating_body, "A", budget=1)
    checks.append(
        (
            "tiny budget halts at budget before cycle completes",
            out["outcome"] == "budget",
        )
    )
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'} {n}")
    print("SELF-TEST OK" if not failed else f"SELF-TEST FAILED: {failed}")
    return EXIT_OK if not failed else EXIT_HALTED


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("run")
    p.add_argument("--fixture", required=True, choices=sorted(FIXTURES))
    p.add_argument("--budget", type=int, default=DEFAULT_BUDGET)
    args = ap.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.cmd != "run":
        ap.print_usage()
        return EXIT_USAGE
    body, initial = FIXTURES[args.fixture]
    out = guard(body, initial, budget=args.budget)
    print(json.dumps(out, indent=2, sort_keys=True, default=str))
    return EXIT_OK if out["outcome"] == "converged" else EXIT_HALTED


if __name__ == "__main__":
    raise SystemExit(main())
