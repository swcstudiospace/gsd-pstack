#!/usr/bin/env python3
"""Deterministic replay digest compare at phase audit (C2c, Substrate 40 F29 consumer, stdlib only).

At the phase-audit seam the runner replays the run's loop from its ledger (``loop_replay``) and compares the digest against the baseline stored under ``.gsd/substrate-replay.json``:

- no baseline yet: ``baseline`` (stored);
- same digest: ``match``;
- loop advanced (more steps, new digest): ``advanced`` (baseline moves);
- different digest at the same step count, or fewer steps than baseline: ``drift`` — the ledger changed under the same events, or events were lost. The baseline is kept, so drift repeats until a human clears the store.

The verdict (with the replay's own findings and cleanliness) is recorded in the run record. It never blocks a phase: a drift is evidence for the audit, not a verdict by itself.

Opt-in, default off::

    GSD_SUBSTRATE_REPLAY   ``on`` (trimmed, case-insensitive) enables the audit; any other value makes no call and reads no state file.
    GSD_SUBSTRATE_GRAPH_ID the run's Substrate loop graph. Blank while enabled: ``unbound``, no call.
    SUBSTRATE_MCP_URL, bearer: read by substrate_client. Unconfigured is a degraded answer.

Substrate serves ``loop_replay`` only when its own ``SUBSTRATE_LOOP_REPLAY`` flag is on.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Mapping

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import substrate_client  # noqa: E402

REPLAY_ENV = "GSD_SUBSTRATE_REPLAY"
GRAPH_ENV = "GSD_SUBSTRATE_GRAPH_ID"
STORE_RELATIVE = Path(".gsd") / "substrate-replay.json"


def enabled(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return (env.get(REPLAY_ENV) or "").strip().lower() == "on"


def graph_id(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    return (env.get(GRAPH_ENV) or "").strip() or None


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def compare(stored: Mapping[str, Any] | None, digest: str, total_steps: int) -> tuple[str, dict[str, Any]]:
    """The compare verdict and the baseline to keep. ``drift`` never moves the baseline."""
    current = {"digest": digest, "total_steps": total_steps}
    if not stored or not isinstance(stored.get("digest"), str):
        return "baseline", current
    if stored["digest"] == digest:
        return "match", dict(stored)
    previous = stored.get("total_steps")
    if isinstance(previous, int) and total_steps > previous:
        return "advanced", current
    return "drift", dict(stored)


def replay_digest(client: Any, graph: str) -> dict[str, Any]:
    """One whole-loop replay, reduced to its digest facts. Never raises."""
    answer = client.degrade("loop_replay", {"graph_id": graph, "limit": 200})
    if not answer.ok:
        return {"status": "unavailable", "reason": answer.reason}
    reply = _dict(answer.reply)
    digest = reply.get("digest")
    if not isinstance(digest, str) or not digest:
        return {"status": "unavailable", "reason": "reply carries no digest"}
    findings = reply.get("findings")
    return {
        "status": "ok",
        "digest": digest,
        "total_steps": reply.get("total_steps") if isinstance(reply.get("total_steps"), int) else 0,
        "clean": reply.get("clean") is True,
        "findings": len(findings) if isinstance(findings, list) else 0,
    }


def load_store(path: Path) -> dict[str, Any]:
    try:
        return _dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def save_store(path: Path, store: Mapping[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(store, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except OSError:
        pass


def audit_seam(
    point: str, root: Path, environ: Mapping[str, str] | None = None, client: Any = None
) -> dict[str, Any] | None:
    """The replay audit verdict for one seam, or None when the feature is off (no call, no state file touch)."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return None
    graph = graph_id(env)
    if graph is None:
        return {"point": point, "status": "unbound", "reason": f"{GRAPH_ENV} is not set"}
    if client is None:
        client = substrate_client.SubstrateClient.from_env(dict(env))
    got = replay_digest(client, graph)
    if got["status"] != "ok":
        return {"point": point, **got}
    store_path = root / STORE_RELATIVE
    store = load_store(store_path)
    verdict, kept = compare(_dict(store.get(graph)) or None, got["digest"], got["total_steps"])
    if kept != store.get(graph):
        store[graph] = kept
        save_store(store_path, store)
    return {
        "point": point,
        "status": verdict,
        "digest": got["digest"][:16],
        "total_steps": got["total_steps"],
        "clean": got["clean"],
        "findings": got["findings"],
    }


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

    check("first sight is a baseline", compare(None, "d1", 5)[0] == "baseline")
    check("same digest matches", compare({"digest": "d1", "total_steps": 5}, "d1", 5)[0] == "match")
    check(
        "more steps is advanced and moves the baseline",
        compare({"digest": "d1", "total_steps": 5}, "d2", 9) == ("advanced", {"digest": "d2", "total_steps": 9}),
    )
    check(
        "a new digest at the same step count drifts and keeps the baseline",
        compare({"digest": "d1", "total_steps": 5}, "d2", 5) == ("drift", {"digest": "d1", "total_steps": 5}),
    )
    check("fewer steps drifts", compare({"digest": "d1", "total_steps": 5}, "d2", 3)[0] == "drift")
    off = _Recording({})
    check(
        "flag off makes no call",
        audit_seam("phase-audit", Path("."), environ={}, client=off) is None and off.calls == [],
    )
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic replay digest compare at phase audit")
    parser.add_argument("--self-test", action="store_true")
    options = parser.parse_args(argv)
    if options.self_test:
        return _self_test()
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
