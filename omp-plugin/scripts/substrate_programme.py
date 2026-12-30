#!/usr/bin/env python3
"""Programme frontier summary in the Core flow (C3, Substrate 40 F27 consumer, stdlib only).

At pre-discuss the runner asks Substrate for the live frontier across the programme's member loops (``programme_frontier``) and records the summary: member and landed counts, ready and blocked node counts, and the members held by cross-loop dependencies on other members. Advisory only: it never blocks a phase.

Opt-in, default off::

    GSD_SUBSTRATE_PROGRAMME      ``on`` (trimmed, case-insensitive) enables fetching; any other value makes no call.
    GSD_SUBSTRATE_PROGRAMME_ID   the programme graph this run belongs to. Blank while enabled: ``unbound``, no call.
    SUBSTRATE_MCP_URL, bearer: read by substrate_client. Unconfigured is a degraded answer.

Substrate serves ``programme_frontier`` only when its own ``SUBSTRATE_PROGRAMME_GRAPH`` flag is on.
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

PROGRAMME_ENV = "GSD_SUBSTRATE_PROGRAMME"
PROGRAMME_ID_ENV = "GSD_SUBSTRATE_PROGRAMME_ID"


def enabled(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return (env.get(PROGRAMME_ENV) or "").strip().lower() == "on"


def programme_id(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    return (env.get(PROGRAMME_ID_ENV) or "").strip() or None


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _rows(value: object) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def fetch_summary(client: Any, programme: str) -> dict[str, Any]:
    """The estate frontier, summarised. Never raises."""
    answer = client.degrade("programme_frontier", {"programme_id": programme})
    if not answer.ok:
        return {"status": "unavailable", "reason": answer.reason}
    reply = _dict(answer.reply)
    counts = _dict(reply.get("counts"))
    waiting = [
        {"graph_id": row.get("graph_id"), "waiting_on": [str(item) for item in row.get("waiting_on") or []]}
        for row in _rows(reply.get("waiting"))
    ]
    return {
        "status": "ok",
        "members": counts.get("members"),
        "landed": counts.get("landed"),
        "frontier_nodes": counts.get("frontier_nodes"),
        "blocked_nodes": counts.get("blocked_nodes"),
        "landed_members": [str(item) for item in reply.get("landed_members") or []],
        "waiting": waiting,
        "hidden": reply.get("hidden") if isinstance(reply.get("hidden"), int) else 0,
    }


def check_seam(point: str, environ: Mapping[str, str] | None = None, client: Any = None) -> dict[str, Any] | None:
    """The frontier verdict for one seam, or None when the feature is off (no call is made)."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return None
    programme = programme_id(env)
    if programme is None:
        return {"point": point, "status": "unbound", "reason": f"{PROGRAMME_ID_ENV} is not set"}
    if client is None:
        client = substrate_client.SubstrateClient.from_env(dict(env))
    return {"point": point, **fetch_summary(client, programme)}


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

    on = {PROGRAMME_ENV: "on", PROGRAMME_ID_ENV: "p1"}
    reply = {
        "counts": {"members": 3, "landed": 1, "frontier_nodes": 2, "blocked_nodes": 1},
        "landed_members": ["g2"],
        "waiting": [{"graph_id": "g1", "waiting_on": ["g3"]}],
        "hidden": 0,
    }
    rec = _Recording(substrate_client.Answer(True, reply, False, None))
    got = check_seam("pre-discuss", environ=on, client=rec)
    check(
        "the estate summary is carried",
        got is not None
        and got["status"] == "ok"
        and got["landed_members"] == ["g2"]
        and got["waiting"] == [{"graph_id": "g1", "waiting_on": ["g3"]}],
    )
    off = _Recording(substrate_client.Answer(True, reply, False, None))
    check("flag off makes no call", check_seam("pre-discuss", environ={}, client=off) is None and off.calls == [])
    unbound = check_seam(
        "pre-discuss",
        environ={PROGRAMME_ENV: "on"},
        client=_Recording(substrate_client.Answer(True, reply, False, None)),
    )
    check("flag on without a programme is unbound", unbound is not None and unbound["status"] == "unbound")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Programme frontier summary in the Core flow")
    parser.add_argument("--self-test", action="store_true")
    options = parser.parse_args(argv)
    if options.self_test:
        return _self_test()
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
