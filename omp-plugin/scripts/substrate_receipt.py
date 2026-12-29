#!/usr/bin/env python3
"""One ``tool.receipt`` per finished Core run (Substrate CDP-158-05, stdlib only).

``runner.transition`` calls ``report`` when a run reaches a terminal state, which happens once per run. The receipt carries the tool
(``gsd_<subcommand>``, which the Substrate attributes to Core by name), the run id as ``call_id``, the outcome, the run's start and duration, and
a digest and the key names of the dispatch inputs; input values never leave the host. ``SUBSTRATE_CAPTURE_TOOLS`` is off by default. Reporting is
bounded by ``TIMEOUT_S`` of wall clock and never raises, so a Substrate outage changes nothing about the run.

The event's ``session_id`` is ``SUBSTRATE_SESSION_ID`` when the harness sets it, else the run id. The endpoint and bearer are read by
``substrate_client.py``.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sys
import threading
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

FLAG_ENV = "SUBSTRATE_CAPTURE_TOOLS"
SESSION_ENV = "SUBSTRATE_SESSION_ID"
TIMEOUT_S = 1.5
MAX_DURATION_MS = 7 * 24 * 60 * 60 * 1000  # the Substrate refuses a longer capture; a run can stay parked past it
OUTCOMES = {"done": "ok", "blocked": "denied", "failed": "error"}


def enabled(environ: Mapping[str, str]) -> bool:
    return (environ.get(FLAG_ENV) or "").strip().lower() in ("1", "true", "yes", "on")


def _instant(at: str) -> datetime:
    return datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def capture(record: Mapping[str, Any]) -> dict[str, Any]:
    """The capture of a terminal run record. The inputs are those the record keeps: the redacted prompt, and the tool when it was named."""
    inputs = {"prompt": record["prompt"]}
    if record["selection"]["mode"] == "explicit":
        inputs["tool"] = record["tool"]
    # The Substrate's canonical JSON: sorted keys, no whitespace, non-ASCII unescaped.
    canonical = json.dumps(inputs, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    first, last = record["transitions"][0], record["transitions"][-1]
    duration_ms = int((_instant(last["at"]) - _instant(first["at"])).total_seconds() * 1000)
    return {
        "call_id": record["run_id"],
        "tool": f"gsd_{record['tool']}",
        "outcome": OUTCOMES[record["status"]],
        "started_at": first["at"],
        "duration_ms": min(max(duration_ms, 0), MAX_DURATION_MS),
        "args_digest": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "args_keys": sorted(inputs),
    }


def _send(record: Mapping[str, Any], environ: dict[str, str]) -> None:
    try:
        receipt = capture(record)
        # Imported here so a run with capture off loads no HTTP stack.
        import substrate_client

        answer = substrate_client.SubstrateClient.from_env(environ).degrade(
            "events_emit",
            {
                "kind": "tool.call",
                "summary": f"{receipt['tool']} {receipt['outcome']}",
                "session_id": (environ.get(SESSION_ENV) or "").strip() or receipt["call_id"],
                "payload": {"action": "tool.receipt", **receipt},
            },
        )
        if not answer.ok:
            print(f"WARNING: tool.receipt not recorded: {answer.reason}", file=sys.stderr)
        # A failed append answers as a normal result with stored false, not as an error.
        elif isinstance(answer.reply, dict) and answer.reply.get("stored") is False:
            print("WARNING: tool.receipt not recorded: the Substrate did not store it", file=sys.stderr)
    except Exception as error:  # a thread's traceback would read as a failed run
        # The type alone: an error message can carry the endpoint or the bearer.
        print(f"WARNING: tool.receipt not recorded: {type(error).__name__}", file=sys.stderr)


def report(record: Mapping[str, Any], environ: Mapping[str, str] | None = None) -> None:
    """Reports a terminal run when capture is on. Never raises, and returns within ``TIMEOUT_S``."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return
    with contextlib.suppress(Exception):
        # A daemon thread bounds name resolution and a trickling reply too, which a socket timeout does not.
        sender = threading.Thread(target=_send, args=(record, dict(env)), daemon=True)
        sender.start()
        sender.join(TIMEOUT_S)
