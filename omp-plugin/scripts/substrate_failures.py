#!/usr/bin/env python3
"""Failure-mode pre-flight and recording in the Core flow (C2e, Substrate 40 F32 consumer, stdlib only).

Two directions against Substrate's failure-mode library:

- **Pre-flight** (``failure_preflight``): before a seam is dispatched, ask which known failure patterns look like the work about to run. The summary (risk and the top patterns with remedies) is recorded in the run record. It never blocks a phase.
- **Recording** (``failure_record``): when a seam halts the phase on Substrate's advice or an attachment fails, the failure is distilled into the library: a class inferred from the reason text, the seam as phase, the run's graph and node when bound.

Opt-in, default off::

    GSD_SUBSTRATE_FAILURES     ``on`` (trimmed, case-insensitive) enables both directions; any other value makes no call.
    GSD_SUBSTRATE_GRAPH_ID     the run's Substrate loop graph (attached to a recording when set).
    GSD_SUBSTRATE_NODE_ID      the phase node this run executes (attached when set; a recording naming an ungranted graph is refused by Substrate and reported unavailable here).
    SUBSTRATE_MCP_URL, bearer: read by substrate_client. Unconfigured is a degraded answer.

Substrate serves the tools only when its own ``SUBSTRATE_FAILURE_MODES`` flag is on. A degraded answer never changes the phase's course.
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

FAILURES_ENV = "GSD_SUBSTRATE_FAILURES"
GRAPH_ENV = "GSD_SUBSTRATE_GRAPH_ID"
NODE_ENV = "GSD_SUBSTRATE_NODE_ID"
MESSAGE_MAX = 240

# Keyword rules, first match wins, in library-class order. Deliberately crude: the class is a filing label, and Substrate normalises the message into the pattern key either way.
_CLASS_RULES = (
    ("budget", ("budget", "exceeded")),
    ("churn", ("churn",)),
    ("stall", ("stall", "no progress", "stuck", "unavailable: loop_health", "convergence:")),
    ("conflict", ("conflict", "cycle", "dependency")),
    ("gate-fail", ("gate", "review", "verification", "attachment failed")),
    ("infra", ("transport", "unavailable", "ledger", "index")),
    ("spec", ("spec", "malformed", "invalid")),
)


def enabled(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return (env.get(FAILURES_ENV) or "").strip().lower() == "on"


def graph_id(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    return (env.get(GRAPH_ENV) or "").strip() or None


def node_id(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    return (env.get(NODE_ENV) or "").strip() or None


def failure_class(text: str) -> str:
    lowered = text.lower()
    for cls, keywords in _CLASS_RULES:
        if any(keyword in lowered for keyword in keywords):
            return cls
    return "other"


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _rows(value: object) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def preflight(client: Any, phase: str, text: str | None = None) -> dict[str, Any]:
    """Asks which known failures look like this work. Never raises."""
    arguments: dict[str, Any] = {"phase": phase}
    if text:
        arguments["text"] = text[:2000]
    answer = client.degrade("failure_preflight", arguments)
    if not answer.ok:
        return {"status": "unavailable", "reason": answer.reason}
    reply = _dict(answer.reply)
    hits = [
        {
            "pattern": hit.get("pattern"),
            "class": hit.get("class"),
            "count": hit.get("count"),
            "remedies": [str(item) for item in hit.get("remedies") or []],
        }
        for hit in _rows(reply.get("hits"))
    ]
    return {"status": "ok", "risk": reply.get("risk"), "hits": hits}


def check_seam(
    point: str,
    phase: str | None = None,
    text: str | None = None,
    environ: Mapping[str, str] | None = None,
    client: Any = None,
) -> dict[str, Any] | None:
    """The pre-flight verdict for one seam, or None when the feature is off (no call is made)."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return None
    if client is None:
        client = substrate_client.SubstrateClient.from_env(dict(env))
    return {"point": point, **preflight(client, phase or point, text)}


def record_failure(
    text: str, *, phase: str | None = None, environ: Mapping[str, str] | None = None, client: Any = None
) -> dict[str, Any]:
    """Distils one failure into the library. Never raises; off records nothing and says so."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return {"status": "off"}
    message = " ".join(str(text).split())[:MESSAGE_MAX]
    if not message:
        return {"status": "empty"}
    arguments: dict[str, Any] = {"class": failure_class(message), "message": message}
    if phase:
        arguments["phase"] = phase
    graph, node = graph_id(env), node_id(env)
    if graph is not None:
        arguments["graph_id"] = graph
    if node is not None:
        arguments["node_id"] = node
    if client is None:
        client = substrate_client.SubstrateClient.from_env(dict(env))
    answer = client.degrade("failure_record", arguments)
    if answer.ok:
        return {"status": "recorded", "class": arguments["class"], "pattern": _dict(answer.reply).get("pattern")}
    return {"status": "unavailable", "reason": answer.reason, "class": arguments["class"]}


class _Recording:
    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, Any]] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append((tool, arguments))
        return self.answers[tool]


def _self_test() -> int:
    failures: list[str] = []

    def check(name: str, condition: bool) -> None:
        print(("PASS " if condition else "FAIL ") + name)
        if not condition:
            failures.append(name)

    check("budget words classify as budget", failure_class("loop budget exceeded") == "budget")
    check("no progress classifies as stall", failure_class("no progress in 3 iterations") == "stall")
    check("an attachment failure classifies as gate-fail", failure_class("post-plan attachment failed") == "gate-fail")
    check("anything else is other", failure_class("something odd happened") == "other")
    on = {FAILURES_ENV: "on", GRAPH_ENV: "ut-1", NODE_ENV: "ut-1/execute"}
    rec = _Recording({"failure_record": substrate_client.Answer(True, {"pattern": "abc"}, False, None)})
    recorded = record_failure("loop budget exceeded", phase="post-plan", environ=on, client=rec)
    check(
        "a failure is recorded with its class, phase and bindings",
        recorded["status"] == "recorded"
        and rec.calls[0][1]["class"] == "budget"
        and rec.calls[0][1]["graph_id"] == "ut-1",
    )
    off = _Recording({"failure_record": substrate_client.Answer(True, {"pattern": "abc"}, False, None)})
    check(
        "flag off records nothing",
        record_failure("loop budget exceeded", environ={}, client=off) == {"status": "off"} and off.calls == [],
    )
    pre = _Recording(
        {
            "failure_preflight": substrate_client.Answer(
                True,
                {"risk": "high", "hits": [{"pattern": "p1", "class": "stall", "count": 4, "remedies": ["x"]}]},
                False,
                None,
            )
        }
    )
    verdict = check_seam("pre-discuss", environ=on, client=pre)
    check(
        "pre-flight summarises the top patterns",
        verdict is not None and verdict["risk"] == "high" and verdict["hits"][0]["pattern"] == "p1",
    )
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Failure-mode pre-flight and recording in the Core flow")
    parser.add_argument("--self-test", action="store_true")
    options = parser.parse_args(argv)
    if options.self_test:
        return _self_test()
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
