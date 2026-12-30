#!/usr/bin/env python3
"""Memory-conditioned phase entry in the Core flow (C2b, Substrate 40 F31 consumer, stdlib only).

At the seams where a phase is entered (pre-discuss, post-plan) this module fetches Substrate's phase brief for the node this run executes: similar past phases, what worked, what failed, the median cost, and the known failure patterns for the step. The brief is recorded in the run record for the phase's context. It never blocks a phase and it is not injected into worker prompts.

Opt-in, default off::

    GSD_SUBSTRATE_PHASE_ENTRY  ``on`` (trimmed, case-insensitive) enables fetching; any other value makes no call.
    GSD_SUBSTRATE_GRAPH_ID     the run's Substrate loop graph.
    GSD_SUBSTRATE_NODE_ID      the phase node this run executes (for example ``ut-1/execute``).
    SUBSTRATE_MCP_URL, bearer: read by substrate_client. Unconfigured is a degraded answer.

Enabled with the graph or the node blank: verdict ``unbound``, no call. A degraded answer: ``unavailable``. Substrate serves ``phase_entry`` only when its own ``SUBSTRATE_PHASE_ENTRY`` flag is on; the failure section needs its ``SUBSTRATE_FAILURE_MODES`` too.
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

ENTRY_ENV = "GSD_SUBSTRATE_PHASE_ENTRY"
GRAPH_ENV = "GSD_SUBSTRATE_GRAPH_ID"
NODE_ENV = "GSD_SUBSTRATE_NODE_ID"


def enabled(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return (env.get(ENTRY_ENV) or "").strip().lower() == "on"


def graph_id(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    return (env.get(GRAPH_ENV) or "").strip() or None


def node_id(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    return (env.get(NODE_ENV) or "").strip() or None


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _rows(value: object) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def fetch_brief(client: Any, graph: str, node: str) -> dict[str, Any]:
    """Asks Substrate for the brief of one phase node. Never raises."""
    answer = client.degrade("phase_entry", {"graph_id": graph, "node_id": node})
    if not answer.ok:
        return {"status": "unavailable", "reason": answer.reason}
    reply = _dict(answer.reply)
    failures = _dict(reply.get("failures"))
    hits = _rows(failures.get("hits"))
    top = hits[0] if hits else None
    cost = _dict(reply.get("cost"))
    return {
        "status": "ok",
        "similar": len(_rows(reply.get("similar"))),
        "worked": len(_rows(reply.get("worked"))),
        "failed": len(_rows(reply.get("failed"))),
        "median_usd": cost.get("median_usd"),
        "risk": failures.get("risk"),
        "top_failure": None
        if top is None
        else {
            "pattern": top.get("pattern"),
            "count": top.get("count"),
            "remedies": [str(item) for item in top.get("remedies") or []],
        },
    }


def check_seam(point: str, environ: Mapping[str, str] | None = None, client: Any = None) -> dict[str, Any] | None:
    """The brief verdict for one seam, or None when the feature is off (no call is made)."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return None
    graph, node = graph_id(env), node_id(env)
    if graph is None or node is None:
        missing = GRAPH_ENV if graph is None else NODE_ENV
        return {"point": point, "status": "unbound", "reason": f"{missing} is not set"}
    if client is None:
        client = substrate_client.SubstrateClient.from_env(dict(env))
    return {"point": point, **fetch_brief(client, graph, node)}


class _Recording:
    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.calls: list[str] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append(tool)
        return self.answer


def _self_test() -> int:
    failures: list[str] = []

    def check(name: str, condition: bool) -> None:
        print(("PASS " if condition else "FAIL ") + name)
        if not condition:
            failures.append(name)

    brief = substrate_client.Answer(
        True,
        {
            "similar": [{}, {}],
            "worked": [{}],
            "failed": [{}],
            "cost": {"median_usd": 0.2},
            "failures": {
                "risk": "medium",
                "hits": [{"pattern": "abc", "count": 3, "remedies": ["raise the heartbeat"]}],
            },
        },
        False,
        None,
    )
    rec = _Recording(brief)
    got = check_seam("pre-discuss", {ENTRY_ENV: "on", GRAPH_ENV: "ut-1", NODE_ENV: "ut-1/execute"}, rec)
    check(
        "a brief is summarised",
        got is not None
        and got["status"] == "ok"
        and got["similar"] == 2
        and got["median_usd"] == 0.2
        and got["top_failure"]["pattern"] == "abc",
    )
    off = _Recording(brief)
    check(
        "flag off makes no call",
        check_seam("pre-discuss", {GRAPH_ENV: "ut-1", NODE_ENV: "ut-1/execute"}, off) is None and off.calls == [],
    )
    unbound = _Recording(brief)
    unbound_answer = check_seam("pre-discuss", {ENTRY_ENV: "on", GRAPH_ENV: "ut-1"}, unbound)
    check(
        "flag on without a node is unbound with no call",
        unbound_answer is not None and unbound_answer["status"] == "unbound" and unbound.calls == [],
    )
    down = check_seam(
        "post-plan",
        {ENTRY_ENV: "on", GRAPH_ENV: "ut-1", NODE_ENV: "ut-1/execute"},
        _Recording(substrate_client.Answer(False, None, True, "transport error")),
    )
    check("a degraded answer is unavailable, never a brief", down is not None and down["status"] == "unavailable")
    check("only on enables", enabled({ENTRY_ENV: " ON "}) and not enabled({ENTRY_ENV: "1"}))
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Memory-conditioned phase entry in the Core flow")
    parser.add_argument("--self-test", action="store_true")
    options = parser.parse_args(argv)
    if options.self_test:
        return _self_test()
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
