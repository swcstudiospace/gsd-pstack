#!/usr/bin/env python3
"""Compose a published subgraph into this run's loop (C3, Substrate 40 F38 consumer, stdlib only).

At pre-discuss, once per run record, the runner instantiates the named library subgraph as this run's graph (``subgraph_instantiate``): node ids rewritten onto the new graph, states pending. An already-existing target graph is the idempotent outcome, not an error. Advisory only in the sense that a degraded answer never blocks the phase; a successful compose changes the index, which is the point of the opt-in.

Opt-in, default off::

    GSD_SUBSTRATE_SUBGRAPH        ``on`` (trimmed, case-insensitive) enables composing; any other value makes no call.
    GSD_SUBSTRATE_SUBGRAPH_NAME   the library entry to compose. Blank while enabled: ``unbound``, no call.
    GSD_SUBSTRATE_GRAPH_ID        the target graph to register.
    GSD_SUBSTRATE_REPO            optional ``owner/name`` for the new graph (defaults to the entry's source repository).
    SUBSTRATE_MCP_URL, bearer: read by substrate_client. Unconfigured is a degraded answer.

Substrate serves ``subgraph_instantiate`` only when its own ``SUBSTRATE_SUBGRAPH_LIBRARY`` flag is on.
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

SUBGRAPH_ENV = "GSD_SUBSTRATE_SUBGRAPH"
NAME_ENV = "GSD_SUBSTRATE_SUBGRAPH_NAME"
GRAPH_ENV = "GSD_SUBSTRATE_GRAPH_ID"
REPO_ENV = "GSD_SUBSTRATE_REPO"


def enabled(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return (env.get(SUBGRAPH_ENV) or "").strip().lower() == "on"


def subgraph_name(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    return (env.get(NAME_ENV) or "").strip() or None


def graph_id(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    return (env.get(GRAPH_ENV) or "").strip() or None


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def compose(client: Any, name: str, graph: str, repo: str | None) -> dict[str, Any]:
    """Instantiates the named subgraph as ``graph``. Never raises."""
    arguments: dict[str, Any] = {"name": name, "graph_id": graph}
    if repo:
        arguments["repo"] = repo
    answer = client.degrade("subgraph_instantiate", arguments)
    if answer.ok:
        reply = _dict(answer.reply)
        return {"status": "composed", "nodes": reply.get("nodes"), "edges": reply.get("edges")}
    if answer.reason and "exists" in answer.reason:
        return {"status": "exists"}
    return {"status": "unavailable", "reason": answer.reason}


def check_seam(point: str, environ: Mapping[str, str] | None = None, client: Any = None) -> dict[str, Any] | None:
    """The compose verdict for one seam, or None when the feature is off (no call is made)."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return None
    name, graph = subgraph_name(env), graph_id(env)
    if name is None or graph is None:
        missing = NAME_ENV if name is None else GRAPH_ENV
        return {"point": point, "status": "unbound", "reason": f"{missing} is not set"}
    if client is None:
        client = substrate_client.SubstrateClient.from_env(dict(env))
    return {"point": point, "name": name, **compose(client, name, graph, (env.get(REPO_ENV) or "").strip() or None)}


class _Recording:
    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.calls: list[tuple[str, Any]] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append((tool, arguments))
        return self.answer


def _self_test() -> int:
    failures: list[str] = []

    def check(name: str, condition: bool) -> None:
        print(("PASS " if condition else "FAIL ") + name)
        if not condition:
            failures.append(name)

    on = {SUBGRAPH_ENV: "on", NAME_ENV: "ship-flow", GRAPH_ENV: "ut-9"}
    rec = _Recording(substrate_client.Answer(True, {"nodes": 2, "edges": 1}, False, None))
    got = check_seam("pre-discuss", environ=on, client=rec)
    check(
        "a compose is reported with its shape",
        got is not None
        and got["status"] == "composed"
        and got["nodes"] == 2
        and rec.calls[0][1] == {"name": "ship-flow", "graph_id": "ut-9"},
    )
    exists = compose(
        _Recording(substrate_client.Answer(False, None, True, "subgraph.exists: graph_id already exists")),
        "ship-flow",
        "ut-9",
        None,
    )
    check("an existing target is the idempotent outcome", exists["status"] == "exists")
    off = _Recording(substrate_client.Answer(True, {}, False, None))
    check("flag off makes no call", check_seam("pre-discuss", environ={}, client=off) is None and off.calls == [])
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compose a published subgraph into this run's loop")
    parser.add_argument("--self-test", action="store_true")
    options = parser.parse_args(argv)
    if options.self_test:
        return _self_test()
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
