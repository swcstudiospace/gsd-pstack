#!/usr/bin/env python3
"""One ``tool.receipt`` per finished Core run (Substrate CDP-158-05, stdlib only).

``runner.transition`` calls ``report`` when a run reaches a terminal state
(``done``, ``blocked`` or ``failed``; ``parked-hitl`` is not terminal in the
runner and gets no receipt), which happens once per run. The receipt carries the tool
(``gsd_<subcommand>``, which the Substrate attributes to Core by name), the run id as ``call_id``, the outcome, the run's start and duration, and
a digest and the key names of the dispatch inputs; input values never leave the host. ``SUBSTRATE_CAPTURE_TOOLS`` is off by default. Reporting is
bounded by ``TIMEOUT_S`` of wall clock and never raises, so a Substrate outage changes nothing about the run.

The event's ``session_id`` is ``SUBSTRATE_SESSION_ID`` when the harness sets it, else the run id. The endpoint and bearer are read by
``substrate_client.py``.

Digest and privacy: ``args_digest`` is the unsalted SHA-256 of the canonical
JSON (sorted keys, ``(",", ":")`` separators, non-ASCII unescaped, UTF-8) of
the inputs *as persisted in the run record* -- the redacted prompt, plus
``tool`` when the tool was explicitly named (``explicit`` or
``explicit_first_token``). Recomputation must use those persisted
(redacted) inputs, not the original dispatch text. An unsalted digest of a
low-entropy prompt (e.g. "fix tests") is brute-forceable by anyone holding
the digest: treat receipt logs as revealing such prompts to a candidate
list attacker. ``args_keys`` also reveals whether the tool was named
explicitly. Input values themselves are never sent.

Failure contract: a malformed record, an unconfigured client, a degraded
answer, an exception from the client, or a send exceeding ``TIMEOUT_S``
prints one ``WARNING: tool.receipt not recorded: ...`` line on stderr and
sends nothing (or, on timeout, abandons the send); it never propagates.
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
EXPLICIT_MODES = ("explicit", "explicit_first_token")


def enabled(environ: Mapping[str, str]) -> bool:
    return (environ.get(FLAG_ENV) or "").strip().lower() in ("1", "true", "yes", "on")


def _warn(reason: str) -> None:
    with contextlib.suppress(Exception):
        print(f"WARNING: tool.receipt not recorded: {reason}", file=sys.stderr)


def _instant(at: str) -> datetime:
    """Parse an ISO-8601 instant: ``Z`` or an offset, fractional seconds optional."""
    text = at.strip()
    parsed = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _format_instant(moment: datetime) -> str:
    if moment.microsecond:
        return moment.isoformat(timespec="microseconds").replace("+00:00", "Z")
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _require_str(record: Mapping[str, Any], key: str) -> str:
    value = record.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"run record has no usable {key!r}")
    return value


def capture(record: Mapping[str, Any]) -> dict[str, Any]:
    """The capture of a terminal run record. The inputs are those the record keeps: the redacted prompt, and the tool when it was named.

    Raises ``ValueError`` for a malformed record (missing keys, empty or
    unparsable transitions, or a status with no outcome such as
    ``parked-hitl``) so ``report`` can warn instead of silently dropping it.
    """
    run_id = _require_str(record, "run_id")
    tool = _require_str(record, "tool")
    prompt = record.get("prompt")
    if not isinstance(prompt, str):
        raise ValueError("run record has no usable 'prompt'")
    status = record.get("status")
    if status not in OUTCOMES:
        raise ValueError(f"run record status {status!r} has no receipt outcome")
    selection = record.get("selection")
    if not isinstance(selection, Mapping):
        raise ValueError("run record has no usable 'selection'")
    transitions = record.get("transitions")
    if not isinstance(transitions, list) or not transitions or not all(isinstance(t, Mapping) for t in transitions):
        raise ValueError("run record has no usable 'transitions'")
    try:
        first_at, last_at = transitions[0].get("at"), transitions[-1].get("at")
        if not isinstance(first_at, str) or not isinstance(last_at, str):
            raise ValueError("transition without an 'at' timestamp")
        first, last = _instant(first_at), _instant(last_at)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"run record has unparsable transition timestamps: {exc}") from exc
    inputs: dict[str, Any] = {"prompt": prompt}
    if selection.get("mode") in EXPLICIT_MODES:
        inputs["tool"] = tool
    # The Substrate's canonical JSON: sorted keys, no whitespace, non-ASCII unescaped.
    canonical = json.dumps(inputs, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    duration_ms = int((last - first).total_seconds() * 1000)
    return {
        "call_id": run_id,
        "tool": f"gsd_{tool}",
        "outcome": OUTCOMES[status],
        "started_at": _format_instant(first),
        "duration_ms": min(max(duration_ms, 0), MAX_DURATION_MS),
        "args_digest": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "args_keys": sorted(inputs),
    }


def _send(receipt: dict[str, Any], environ: dict[str, str], cancelled: threading.Event | None = None) -> None:
    # Imported here so a run with capture off loads no HTTP stack.
    try:
        import substrate_client

        client = substrate_client.SubstrateClient.from_env(environ)
        client.timeout = TIMEOUT_S  # bound the socket itself, not only the join in report()
        answer = client.degrade(
            "events_emit",
            {
                "kind": "tool.call",
                "summary": f"{receipt['tool']} {receipt['outcome']}",
                "session_id": (environ.get(SESSION_ENV) or "").strip() or receipt["call_id"],
                "payload": {"action": "tool.receipt", **receipt},
            },
        )
    except Exception as exc:  # degrade() only absorbs SubstrateError; anything else still only warns
        if cancelled is None or not cancelled.is_set():
            _warn(type(exc).__name__)
        return
    if not answer.ok and (cancelled is None or not cancelled.is_set()):
        _warn(answer.reason or "degraded")


def report(record: Mapping[str, Any], environ: Mapping[str, str] | None = None) -> None:
    """Reports a terminal run when capture is on. Never raises, and returns within ``TIMEOUT_S``."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return
    try:
        receipt = capture(record)
    except Exception as exc:
        _warn(f"malformed run record ({type(exc).__name__}: {exc})")
        return
    env_copy = dict(env)
    try:
        import substrate_client

        if not substrate_client.SubstrateClient.from_env(env_copy).configured:
            _warn("substrate-not-configured")
            return
    except Exception as exc:
        _warn(type(exc).__name__)
        return
    cancelled = threading.Event()
    # A daemon thread bounds name resolution and a trickling reply too, which a socket timeout does not.
    sender = threading.Thread(target=_send, args=(receipt, env_copy, cancelled), daemon=True)
    sender.start()
    sender.join(TIMEOUT_S)
    if sender.is_alive():
        cancelled.set()  # the abandoned thread must not print after we have warned
        _warn(f"timed out after {TIMEOUT_S}s")
