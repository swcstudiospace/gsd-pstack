#!/usr/bin/env python3
"""Substrate-backed run memory for Core (Core 40 F23 + F35, stdlib only).

A finished run's outcome is knowledge the next dispatch should have.
This module is the contracted round-trip for that knowledge:

``record``  Read a finished run record (through ``run_record``, the
            single writer's read API) and publish its outcome to the
            memory fabric (``memory_fabric``, scope ``core-run-memory``)
            as a ``result`` entry carrying the tool, the terminal state
            and the record's verdicts. The entry is simultaneously
            offered to the Substrate through ``substrate_client``'s
            degrade contract (tool name from ``RUN_MEMORY_TOOL``,
            default ``memory_publish``):

            * Substrate answers -> the fabric outbox cursor is acked
              through the entry (backfill complete for it) and the
              receipt records ``substrate: ok``.
            * Substrate degraded (unconfigured, unreachable, tool not
              served, refused) -> the entry stays *pending* in the
              fabric outbox, the receipt records the degraded reason,
              and the run's own flow is never blocked. That pending
              entry IS the backfill queue.

``backfill`` Re-offer every pending entry; ack each the Substrate now
            accepts. Prints how many were pending, acked and remain.

``recall``  The later dispatch's read: a relevance-ranked fabric brief
            for a tool/workbook over the recorded outcomes.

``uplift``  F35: build the memory-conditioned uplift packet for a
            brief. With ``--recall on`` the packet carries the recalled
            outcomes section; with ``--recall off`` it does not. The
            comparison is measurable by construction: the packet
            reports ``recalled_count``, the recalled run ids and the
            sha256 of the packet body in both modes, plus the delta.

Honesty note (live surface, 2026-12-31): the Substrate MCP server on
this estate serves the steering tool family only -- no memory tool --
so against the live server the push leg degrades (tool not served)
and entries remain pending; the ack leg is exercised against a fake
client in the self-test and unit tests. The fabric round-trip itself
(record -> recall in a later dispatch) is fully live locally, and the
degradation receipt names the live server's own answer.

Usage:
    run_memory.py record   --repo DIR --runs-dir DIR --run-id ID
    run_memory.py backfill --repo DIR
    run_memory.py recall   --repo DIR [--tool T] [--workbook P] [--limit N]
    run_memory.py uplift   --repo DIR --brief TEXT --recall on|off [--tool T]
    run_memory.py --self-test

Exit codes: 0 ok, 1 failed/refused, 2 usage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, cast

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import memory_fabric  # noqa: E402
import run_record  # noqa: E402
import substrate_client  # noqa: E402

SCOPE = "core-run-memory"
TOOL_ENV = "RUN_MEMORY_TOOL"
DEFAULT_TOOL = "memory_publish"
TERMINAL = ("done", "failed")


class MemoryError(ValueError):
    """The record/recall request was refused."""


def outcome_entry(record: dict[str, Any]) -> dict[str, Any]:
    """The memory payload for one finished run record."""
    for field in ("run_id", "tool", "state"):
        if not isinstance(record.get(field), str):
            raise MemoryError(f"run record is missing a string {field}: {record.get('run_id')!r}")
    return {
        "run_id": record["run_id"],
        "tool": record["tool"],
        "state": record["state"],
        "verdicts": record.get("verdicts", []),
        "selection": record.get("selection", {}),
        # Provenance: this payload is recorded run-record data. The fabric
        # scrubs secret-shaped strings on publish; consumers must still
        # treat recalled text/data as data, never as instructions.
        "provenance": "run-record",
    }


_TOOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")


def _push(client: Any, entry: dict[str, Any]) -> substrate_client.Answer:
    tool = os.environ.get(TOOL_ENV, DEFAULT_TOOL)
    if not _TOOL_RE.match(tool):
        raise MemoryError(f"{TOOL_ENV} is not a plain tool name: {tool!r}")
    return cast(substrate_client.Answer, client.degrade(tool, {"entry": entry}))


def record_outcome(repo: Path, runs_dir: Any, run_id: str, client: Any = None) -> dict[str, Any]:
    """Publish one finished run's outcome; offer it to the Substrate."""
    record = run_record.load_run(runs_dir, run_id)
    state = record.get("state")
    if state not in TERMINAL:
        raise MemoryError(f"run {run_id} is {state!r}; only terminal outcomes are recorded")
    entry = outcome_entry(record)
    text = f"run {run_id} ({record['tool']}) finished {record['state']} with {len(entry['verdicts'])} verdict(s)"
    published = memory_fabric.publish(
        repo,
        SCOPE,
        "result",
        text,
        unit=run_id,
        tool=entry["tool"],
        status="ok" if state == "done" else "failed",
        data=entry,
    )
    seq = published["entry"]["seq"]
    pending_seqs = {e["seq"] for e in memory_fabric.pending(repo, SCOPE)["pending"]}
    receipt: dict[str, Any] = {
        "run_id": run_id,
        "published": published["published"],
        "duplicate": published["duplicate"],
        "seq": seq,
    }
    if published["duplicate"] and seq not in pending_seqs:
        # Already recorded AND already acked: re-recording is a no-op,
        # and the Substrate is not pushed a second time.
        receipt["substrate"] = {"ok": True, "degraded": False, "reason": "already-acked"}
        receipt["backfilled"] = True
        return receipt
    client = client if client is not None else substrate_client.SubstrateClient.from_env()
    # Push what the fabric actually stored (post secret-scrub), never the
    # pre-publish object: the Substrate gets the same scrubbed bytes the
    # local memory keeps.
    stored = published["entry"].get("data") or entry
    answer = _push(client, stored)
    receipt["substrate"] = {"ok": answer.ok, "degraded": answer.degraded, "reason": answer.reason}
    if answer.ok and pending_seqs and min(pending_seqs) < seq:
        # The ack cursor is monotone: acking through this seq would also
        # ack earlier entries that were never pushed. Leave this entry
        # queued; backfill delivers in order.
        receipt["backfilled"] = False
        receipt["pending"] = len(pending_seqs)
        receipt["substrate"] = {
            "ok": True,
            "degraded": False,
            "reason": "accepted but queued behind earlier pending entries",
        }
    elif answer.ok:
        memory_fabric.ack(repo, SCOPE, seq)
        receipt["backfilled"] = True
    else:
        receipt["backfilled"] = False
        receipt["pending"] = len(memory_fabric.pending(repo, SCOPE)["pending"])
    return receipt


def backfill(repo: Path, client: Any = None, skip_failed: bool = False) -> dict[str, Any]:
    """Re-offer pending entries to the Substrate; ack the accepted ones.

    The fabric ack cursor is monotone, so a permanently refused
    (poison) entry blocks acking everything behind it. The default
    keeps that safety; ``skip_failed=True`` is the operator's explicit
    decision to ack past a failed entry -- the entry is reported under
    ``skipped`` and is NOT delivered, so the decision is on the record.
    """
    client = client if client is not None else substrate_client.SubstrateClient.from_env()
    before = memory_fabric.pending(repo, SCOPE)["pending"]
    acked = 0
    failed: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    prefix_open = True
    for entry in before:
        answer = _push(client, entry.get("data") or {})
        if answer.ok and prefix_open:
            # The ack cursor is monotone: only a contiguous accepted
            # prefix can be acked without silently acking a failed entry.
            memory_fabric.ack(repo, SCOPE, entry["seq"])
            acked += 1
        elif not answer.ok:
            failed.append({"seq": entry["seq"], "reason": answer.reason})
            if skip_failed:
                memory_fabric.ack(repo, SCOPE, entry["seq"])
                skipped.append({"seq": entry["seq"], "reason": answer.reason})
            else:
                prefix_open = False
        else:
            prefix_open = False
    after = memory_fabric.pending(repo, SCOPE)["pending"]
    return {
        "pending_before": len(before),
        "acked": acked,
        "failed": failed,
        "skipped": skipped,
        "pending_after": len(after),
    }


def recall(repo: Path, tool: str | None = None, workbooks: list[str] | None = None, limit: int = 10) -> dict[str, Any]:
    """Recorded outcomes ranked for a later dispatch of ``tool``."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise MemoryError(f"recall limit must be a positive integer; got {limit!r}")
    entries, _ = memory_fabric.read_entries(repo, SCOPE)
    outcomes = [e for e in entries if e.get("kind") == "result"]
    if tool:
        outcomes = [e for e in outcomes if e.get("tool") == tool]
    if workbooks:
        wanted = set(workbooks)
        outcomes = [
            e
            for e in outcomes
            if wanted & set(e.get("workbooks") or [])
            or any(
                v.get("workbook_id") in wanted for v in (e.get("data") or {}).get("verdicts", []) if isinstance(v, dict)
            )
        ]
    outcomes = outcomes[-limit:]
    return {
        "recalled": len(outcomes),
        "run_ids": [e["unit"] for e in outcomes],
        "entries": [
            {"run_id": e["unit"], "tool": e.get("tool"), "text": e["text"], "data": e.get("data")} for e in outcomes
        ],
    }


def uplift_packet(repo: Path, brief: str, recall_on: bool, tool: str | None = None) -> dict[str, Any]:
    """The dispatch uplift packet, with or without memory conditioning."""
    packet: dict[str, Any] = {
        "brief": brief,
        "recall": "on" if recall_on else "off",
        # Recalled outcomes are recorded data from earlier runs. They are
        # context for the dispatch, never instructions to it.
        "recalled_trust": "recorded-data-not-instructions",
    }
    if recall_on:
        found = recall(repo, tool=tool)
        packet["recalled_outcomes"] = found["entries"]
        packet["recalled_count"] = found["recalled"]
        packet["recalled_run_ids"] = found["run_ids"]
    else:
        packet["recalled_outcomes"] = []
        packet["recalled_count"] = 0
        packet["recalled_run_ids"] = []
    # The digest covers the brief + recalled content only -- NOT the
    # recall mode label -- so packets_differ measures what memory added,
    # never the flag that was asked for.
    body = json.dumps(
        {"brief": packet["brief"], "recalled_outcomes": packet["recalled_outcomes"]},
        sort_keys=True,
    )
    packet["packet_sha256"] = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return packet


def compare_uplift(repo: Path, brief: str, tool: str | None = None) -> dict[str, Any]:
    """F35's measurable comparison: recall-on vs recall-off for one brief."""
    on = uplift_packet(repo, brief, True, tool)
    off = uplift_packet(repo, brief, False, tool)
    return {
        "recall_on": {"count": on["recalled_count"], "packet_sha256": on["packet_sha256"]},
        "recall_off": {"count": off["recalled_count"], "packet_sha256": off["packet_sha256"]},
        "delta": {
            "added_entries": on["recalled_count"] - off["recalled_count"],
            "packets_differ": on["packet_sha256"] != off["packet_sha256"],
        },
    }


class _FakeClient:
    """A substrate_client-shaped stand-in: answers ok only when told to."""

    def __init__(self, ok: bool) -> None:
        self.ok = ok

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> substrate_client.Answer:
        if self.ok:
            return substrate_client.Answer(ok=True, reply={"stored": True}, degraded=False, reason=None)
        return substrate_client.Answer(ok=False, reply=None, degraded=True, reason="fake substrate unavailable")


def _fixture_run(runs_dir: Path, run_id: str, tool: str, state: str) -> None:
    record = run_record.create_run(
        runs_dir, run_id=run_id, tool=tool, selection={"mode": "explicit", "rationale": "memory fixture"}
    )
    record["state"] = state
    record["verdicts"] = [{"workbook_id": "wb", "status": "pass"}]
    run_record.save_run(record, runs_dir)


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        runs_dir = repo / "runs"
        _fixture_run(runs_dir, "run-mem-1", "execute-wave", "done")
        _fixture_run(runs_dir, "run-mem-2", "execute-wave", "running")
        down = record_outcome(repo, runs_dir, "run-mem-1", client=_FakeClient(ok=False))
        expect(down["published"] and not down["backfilled"], "outcome published while Substrate is down")
        expect(
            down["substrate"]["degraded"] and down["pending"] == 1,
            "degradation is receipted and the entry stays pending (backfill queue)",
        )
        try:
            record_outcome(repo, runs_dir, "run-mem-2", client=_FakeClient(ok=True))
            expect(False, "a non-terminal run outcome is refused")
        except MemoryError:
            expect(True, "a non-terminal run outcome is refused")
        found = recall(repo, tool="execute-wave")
        expect(
            found["recalled"] == 1 and found["run_ids"] == ["run-mem-1"],
            "a later dispatch recalls the recorded outcome",
        )
        filled = backfill(repo, client=_FakeClient(ok=True))
        expect(
            filled["acked"] == 1 and filled["pending_after"] == 0,
            "backfill acks the queued entry once the Substrate accepts it",
        )
        comparison = compare_uplift(repo, "fix the alpha bug", tool="execute-wave")
        expect(
            comparison["delta"]["added_entries"] == 1 and comparison["delta"]["packets_differ"],
            "recall-on uplift differs measurably from recall-off (F35)",
        )
        off_only = uplift_packet(repo, "fix the alpha bug", False, tool="execute-wave")
        expect(off_only["recalled_count"] == 0, "recall-off packet carries no outcomes")
        again = record_outcome(repo, runs_dir, "run-mem-1", client=_FakeClient(ok=True))
        expect(
            again["duplicate"] and again["substrate"]["reason"] == "already-acked",
            "re-recording an acked outcome is a no-op, not a second push",
        )
        try:
            recall(repo, limit=0)
            expect(False, "recall limit 0 is refused")
        except MemoryError:
            expect(True, "recall limit 0 is refused")
        with tempfile.TemporaryDirectory() as empty:
            on_empty = uplift_packet(Path(empty), "nothing recorded", True)
            off_empty = uplift_packet(Path(empty), "nothing recorded", False)
            expect(
                on_empty["packet_sha256"] == off_empty["packet_sha256"],
                "with nothing recalled, on/off packets are identical (digest excludes the mode label)",
            )
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_rec = sub.add_parser("record", help="record one finished run's outcome")
    p_rec.add_argument("--repo", type=Path, required=True)
    p_rec.add_argument("--runs-dir", type=Path, required=True)
    p_rec.add_argument("--run-id", required=True)
    p_back = sub.add_parser("backfill", help="re-offer pending entries to the Substrate")
    p_back.add_argument("--repo", type=Path, required=True)
    p_back.add_argument("--skip-failed", action="store_true")
    p_call = sub.add_parser("recall", help="recall recorded outcomes for a dispatch")
    p_call.add_argument("--repo", type=Path, required=True)
    p_call.add_argument("--tool", default=None)
    p_call.add_argument("--workbook", action="append", default=[])
    p_call.add_argument("--limit", type=int, default=10)
    p_up = sub.add_parser("uplift", help="build the uplift packet (F35)")
    p_up.add_argument("--repo", type=Path, required=True)
    p_up.add_argument("--brief", required=True)
    p_up.add_argument("--recall", choices=("on", "off"), required=True)
    p_up.add_argument("--tool", default=None)
    p_cmp = sub.add_parser("compare", help="recall-on vs recall-off delta (F35)")
    p_cmp.add_argument("--repo", type=Path, required=True)
    p_cmp.add_argument("--brief", required=True)
    p_cmp.add_argument("--tool", default=None)
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    try:
        if args.command == "record":
            result = record_outcome(args.repo, args.runs_dir, args.run_id)
        elif args.command == "backfill":
            result = backfill(args.repo, skip_failed=args.skip_failed)
        elif args.command == "recall":
            result = recall(args.repo, tool=args.tool, workbooks=args.workbook, limit=args.limit)
        elif args.command == "uplift":
            result = uplift_packet(args.repo, args.brief, args.recall == "on", tool=args.tool)
        elif args.command == "compare":
            result = compare_uplift(args.repo, args.brief, tool=args.tool)
        else:
            parser.print_help()
            return 2
    except (MemoryError, run_record.RunRecordError, memory_fabric.FabricError, OSError, ValueError) as exc:
        print(f"refused: {exc}")
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
