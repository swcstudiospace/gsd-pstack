#!/usr/bin/env python3
"""Substrate loop health at the Core phase seams (C1b, Substrate 40 Phase 6 joint items, stdlib only).

Substrate measures a loop: its convergence, its halt advice, its budgets. At each phase seam of the Core flow this module asks it whether the run's loop should stop, and returns the verdict. The Core runner acts on a halt by blocking the phase through the HITL queue; Substrate never blocks anything itself.

Opt-in, default off::

    GSD_SUBSTRATE_HEALTH    ``on`` (trimmed, case-insensitive) enables the checks. Any other value makes no Substrate call and changes nothing.
    GSD_SUBSTRATE_GRAPH_ID  the Substrate loop graph this run belongs to, one per run. Enabled with it blank: the verdict is ``unbound`` and no call is made.
    SUBSTRATE_MCP_URL, bearer: read by substrate_client. Unconfigured is a degraded answer, which proceeds.

Verdict per seam::

    halt     loop_health reports halt.advised, or convergence stalled, churning or exhausted; or loop_budget reports a budget exceeded.
    unknown  a Substrate answer degraded (unreachable, disabled tool, malformed). Proceeds: a Substrate outage never stops a loop.
    ok       otherwise. A budget at warn adds a reason and stays ok.

Halt wins over unknown. A verdict is ``{"point", "status", "reasons", "checked"}``; status is ok, halt, unknown or unbound.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any, Mapping

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import substrate_client  # noqa: E402

HEALTH_ENV = "GSD_SUBSTRATE_HEALTH"
GRAPH_ENV = "GSD_SUBSTRATE_GRAPH_ID"
HALT_CONVERGENCE = frozenset({"stalled", "churning", "exhausted"})
REASON_MAX = 200


def enabled(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return (env.get(HEALTH_ENV) or "").strip().lower() == "on"


def graph_id(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    return (env.get(GRAPH_ENV) or "").strip() or None


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _rows(value: object) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def seam_check(client: Any, graph: str, point: str) -> dict[str, Any]:
    """Asks Substrate about one loop at one seam. Never raises: a degraded answer is ``unknown``, never a halt."""
    halted: list[str] = []
    unknown: list[str] = []
    warned: list[str] = []

    health = client.degrade("loop_health", {"graph_id": graph, "advise": True})
    if health.ok:
        reply = _dict(health.reply)
        halt = _dict(reply.get("halt"))
        if halt.get("advised") is True or reply.get("convergence") in HALT_CONVERGENCE:
            halted.append(str(halt.get("reason") or f"convergence: {reply.get('convergence')}"))
    else:
        unknown.append(f"loop_health unavailable: {health.reason or 'no reason given'}")

    budget = client.degrade("loop_budget", {"graph_id": graph, "advise": True})
    if budget.ok:
        reply = _dict(budget.reply)
        rows = _rows(reply.get("budgets"))
        exceeded = [str(row.get("scope", "loop")) for row in rows if row.get("state") == "exceeded"]
        if exceeded:
            halted.extend(f"{scope} budget exceeded" for scope in exceeded)
        elif reply.get("state") == "exceeded":
            halted.append("loop budget exceeded")
        warned.extend(f"{row.get('scope', 'loop')} budget at warn" for row in rows if row.get("state") == "warn")
    else:
        unknown.append(f"loop_budget unavailable: {budget.reason or 'no reason given'}")

    status = "halt" if halted else "unknown" if unknown else "ok"
    return {
        "point": point,
        "status": status,
        "reasons": [str(reason)[:REASON_MAX] for reason in halted + unknown + warned],
        "checked": ["loop_health", "loop_budget"],
    }


def check_seam(point: str, environ: Mapping[str, str] | None = None, client: Any = None) -> dict[str, Any] | None:
    """The verdict for one seam, or None when the feature is off (no call is made)."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return None
    graph = graph_id(env)
    if graph is None:
        return {"point": point, "status": "unbound", "reasons": [f"{GRAPH_ENV} is not set"], "checked": []}
    if client is None:
        client = substrate_client.SubstrateClient.from_env(dict(env))
    return seam_check(client, graph, point)


def halt_question(key: str, verdict: Mapping[str, Any]) -> dict[str, Any]:
    """The HITL question that blocks a phase Substrate advises halting: `continue` passes this seam once; `hold` keeps the phase blocked while Substrate still advises the halt."""
    reasons = "; ".join(str(reason) for reason in verdict.get("reasons") or []) or "no reason given"
    return {
        "scope": f"phase:{key}",
        "statement": f"Substrate advises halting phase {key} at {verdict.get('point')}"[:500],
        "context": f"loop health: {reasons}"[:2000],
        "recommended": "hold",
        "options": [
            {
                "key": "continue",
                "label": "Continue past this halt",
                "consequence": "the phase proceeds past this seam; the advice stays on record",
            },
            {
                "key": "hold",
                "label": "Hold the phase",
                "consequence": "the phase stays blocked while Substrate still advises the halt",
            },
        ],
    }


class _Recording:
    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.calls: list[str] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append(tool)
        return self.answers[tool]


def _answer(ok: bool, reply: Any = None, reason: str | None = None) -> Any:
    return substrate_client.Answer(ok, reply, not ok, reason)


_HEALTHY = _answer(True, {"convergence": "progressing", "halt": {"advised": False, "reason": None}})
_WITHIN = _answer(True, {"state": "ok", "budgets": []})


def _self_test() -> int:
    failures: list[str] = []

    def check(name: str, condition: bool) -> None:
        print(("PASS " if condition else "FAIL ") + name)
        if not condition:
            failures.append(name)

    stalled = _answer(
        True, {"convergence": "stalled", "halt": {"advised": True, "reason": "no progress in 3 iterations"}}
    )
    check(
        "halt advised by loop_health",
        seam_check(_Recording({"loop_health": stalled, "loop_budget": _WITHIN}), "g", "post-plan")["status"] == "halt",
    )
    over = _answer(True, {"state": "exceeded", "budgets": [{"scope": "loop", "state": "exceeded"}]})
    check(
        "exceeded budget halts",
        seam_check(_Recording({"loop_health": _HEALTHY, "loop_budget": over}), "g", "post-plan")["reasons"]
        == ["loop budget exceeded"],
    )
    degraded = _answer(False, None, "transport error")
    check(
        "degraded health is unknown, not halt",
        seam_check(_Recording({"loop_health": degraded, "loop_budget": _WITHIN}), "g", "post-plan")["status"]
        == "unknown",
    )
    check(
        "a halt beats a degraded health answer",
        seam_check(_Recording({"loop_health": degraded, "loop_budget": over}), "g", "post-plan")["status"] == "halt",
    )
    warn = _answer(True, {"state": "warn", "budgets": [{"scope": "loop", "state": "warn"}]})
    check(
        "a warn budget is ok with a reason",
        seam_check(_Recording({"loop_health": _HEALTHY, "loop_budget": warn}), "g", "post-plan")["status"] == "ok",
    )
    off = _Recording({"loop_health": stalled, "loop_budget": over})
    check("flag off makes no call", check_seam("post-plan", {GRAPH_ENV: "g"}, off) is None and off.calls == [])
    unbound = _Recording({"loop_health": stalled, "loop_budget": over})
    unbound_answer = check_seam("post-plan", {HEALTH_ENV: "on"}, unbound)
    check(
        "flag on without a graph is unbound with no call",
        unbound_answer is not None and unbound_answer["status"] == "unbound" and unbound.calls == [],
    )
    check("only on enables", enabled({HEALTH_ENV: " ON "}) and not enabled({HEALTH_ENV: "1"}))
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Substrate loop health at the Core phase seams")
    parser.add_argument("--self-test", action="store_true")
    options = parser.parse_args(argv)
    if options.self_test:
        return _self_test()
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
