#!/usr/bin/env python3
"""Cross-loop dependencies in the Core flow (C3, Substrate 40 F28 consumer, stdlib only).

A run declares, once, that its loop (or its phase node) waits on other loops, and at the post-plan and post-execute seams asks whether the hold still stands. A held node blocks the phase through the HITL queue; ``continue`` passes that seam once, ``hold`` re-checks. Substrate's own claim gate (``SUBSTRATE_LOOP_DEPENDENCIES=enforce``) is the hard version of the same hold; this consumer is the runner-side honor system for flows whose nodes are not claimed through Substrate.

Opt-in, default off::

    GSD_SUBSTRATE_DEPENDENCIES  ``on`` (trimmed, case-insensitive) enables declaring and holding.
    GSD_SUBSTRATE_GRAPH_ID      this run's loop graph.
    GSD_SUBSTRATE_NODE_ID       this phase's node; hold checks are per node. Blank: the whole loop is checked.
    GSD_SUBSTRATE_DEPENDS_ON    comma list of ``graph`` or ``graph@node`` this run waits on.
    SUBSTRATE_MCP_URL, bearer: read by substrate_client. Unconfigured is a degraded answer, which proceeds.

Substrate serves the tools only when its own ``SUBSTRATE_LOOP_DEPENDENCIES`` is shadow or enforce.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Any, Mapping

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import substrate_client  # noqa: E402

DEPENDENCIES_ENV = "GSD_SUBSTRATE_DEPENDENCIES"
GRAPH_ENV = "GSD_SUBSTRATE_GRAPH_ID"
NODE_ENV = "GSD_SUBSTRATE_NODE_ID"
TARGETS_ENV = "GSD_SUBSTRATE_DEPENDS_ON"
_GRAPH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_NODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}$")


def enabled(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return (env.get(DEPENDENCIES_ENV) or "").strip().lower() == "on"


def graph_id(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    return (env.get(GRAPH_ENV) or "").strip() or None


def node_id(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    return (env.get(NODE_ENV) or "").strip() or None


def parse_targets(raw: str | None) -> list[dict[str, Any]]:
    """``graph`` or ``graph@node`` entries, comma separated. Malformed entries are skipped, never sent."""
    targets: list[dict[str, Any]] = []
    for part in (raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        graph, at, node = part.partition("@")
        if _GRAPH_RE.match(graph) and (not at or _NODE_RE.match(node)):
            targets.append({"graph_id": graph, "node_id": node if at else None})
    return targets


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _rows(value: object) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def declare_all(client: Any, graph: str, targets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Declares every target. Never raises: each declaration carries its own outcome."""
    results: list[dict[str, Any]] = []
    for target in targets:
        arguments: dict[str, Any] = {"graph_id": graph, "on_graph": target["graph_id"]}
        if target["node_id"] is not None:
            arguments["node_id"] = target["node_id"]
        answer = client.degrade("loop_dependency_declare", arguments)
        results.append(
            {
                "on_graph": target["graph_id"],
                "on_node": target["node_id"],
                "status": "declared" if answer.ok else "unavailable",
                "reason": None if answer.ok else answer.reason,
            }
        )
    return results


def declare_seam(environ: Mapping[str, str] | None = None, client: Any = None) -> dict[str, Any] | None:
    """The declaration verdict for the run, or None when off. No graph or no targets: ``unbound``, no call."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return None
    graph = graph_id(env)
    targets = parse_targets(env.get(TARGETS_ENV))
    if graph is None or not targets:
        return {"status": "unbound", "reason": f"{GRAPH_ENV} and {TARGETS_ENV} must both be set"}
    if client is None:
        client = substrate_client.SubstrateClient.from_env(dict(env))
    return {"status": "ok", "declarations": declare_all(client, graph, targets)}


def check_seam(point: str, environ: Mapping[str, str] | None = None, client: Any = None) -> dict[str, Any] | None:
    """The hold verdict for one seam, or None when off. ``held`` only ever comes from a substrate answer that says so."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return None
    graph = graph_id(env)
    if graph is None:
        return {"point": point, "status": "unbound", "reason": f"{GRAPH_ENV} is not set", "waiting_on": [], "hidden": 0}
    if client is None:
        client = substrate_client.SubstrateClient.from_env(dict(env))
    arguments: dict[str, Any] = {"graph_id": graph}
    node = node_id(env)
    if node is not None:
        arguments["node_id"] = node
    answer = client.degrade("loop_dependencies", arguments)
    if not answer.ok:
        return {"point": point, "status": "unavailable", "reason": answer.reason, "waiting_on": [], "hidden": 0}
    reply = _dict(answer.reply)
    waiting = [
        {"on_graph": row.get("on_graph"), "on_node": row.get("on_node"), "status": row.get("status")}
        for row in _rows(reply.get("dependencies"))
        if row.get("status") != "met"
    ]
    return {
        "point": point,
        "status": "held" if reply.get("held") is True else "ok",
        "waiting_on": waiting,
        "hidden": reply.get("hidden") if isinstance(reply.get("hidden"), int) else 0,
    }


def hold_reasons(verdict: Mapping[str, Any]) -> list[str]:
    reasons = []
    for waiting in _rows(verdict.get("waiting_on")):
        target = str(waiting.get("on_graph"))
        if waiting.get("on_node"):
            target += f"/{waiting['on_node']}"
        reasons.append(f"waiting on {target} ({waiting.get('status')})")
    return reasons


def dep_question(key: str, verdict: Mapping[str, Any]) -> dict[str, Any]:
    """The HITL question that blocks a phase a cross-loop dependency holds."""
    reasons = "; ".join(hold_reasons(verdict)) or "held by a cross-loop dependency"
    return {
        "scope": f"phase:{key}",
        "statement": f"Phase {key} is held by its cross-loop dependencies at {verdict.get('point')}"[:500],
        "context": f"loop dependencies: {reasons}"[:2000],
        "recommended": "hold",
        "options": [
            {
                "key": "continue",
                "label": "Continue past this hold",
                "consequence": "the phase proceeds past this seam; the dependency stays declared",
            },
            {
                "key": "hold",
                "label": "Hold the phase",
                "consequence": "the phase stays blocked while the dependency is unmet, dead or unknown",
            },
        ],
    }


class _Recording:
    def __init__(self, ok: bool = True, reply: Any = None) -> None:
        self.ok = ok
        self.reply = reply
        self.calls: list[tuple[str, Any]] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append((tool, arguments))
        return substrate_client.Answer(
            self.ok, self.reply if self.ok else None, not self.ok, None if self.ok else "transport error"
        )


def _self_test() -> int:
    failures: list[str] = []

    def check(name: str, condition: bool) -> None:
        print(("PASS " if condition else "FAIL ") + name)
        if not condition:
            failures.append(name)

    check(
        "targets parse with and without a node",
        parse_targets("g2, g3@g3/a, junk id,")
        == [{"graph_id": "g2", "node_id": None}, {"graph_id": "g3", "node_id": "g3/a"}],
    )
    on = {DEPENDENCIES_ENV: "on", GRAPH_ENV: "ut-1", NODE_ENV: "ut-1/execute", TARGETS_ENV: "g2,g3@g3/a"}
    rec = _Recording()
    declared = declare_seam(environ=on, client=rec)
    check(
        "every target is declared",
        declared is not None
        and declared["status"] == "ok"
        and len(declared["declarations"]) == 2
        and rec.calls[1][1] == {"graph_id": "ut-1", "on_graph": "g3", "node_id": "g3/a"},
    )
    off = _Recording()
    check("flag off makes no call", declare_seam(environ={}, client=off) is None and off.calls == [])
    held = _Recording(
        reply={
            "held": True,
            "hidden": 1,
            "dependencies": [
                {"on_graph": "g2", "on_node": "g2/a", "status": "unmet"},
                {"on_graph": "g3", "on_node": None, "status": "met"},
            ],
        }
    )
    verdict = check_seam("post-plan", environ=on, client=held)
    check(
        "a held node reports only the unmet waits",
        verdict is not None
        and verdict["status"] == "held"
        and verdict["waiting_on"] == [{"on_graph": "g2", "on_node": "g2/a", "status": "unmet"}]
        and verdict["hidden"] == 1,
    )
    down = check_seam("post-plan", environ=on, client=_Recording(ok=False))
    check("a degraded answer never holds", down is not None and down["status"] == "unavailable")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Cross-loop dependencies in the Core flow")
    parser.add_argument("--self-test", action="store_true")
    options = parser.parse_args(argv)
    if options.self_test:
        return _self_test()
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
