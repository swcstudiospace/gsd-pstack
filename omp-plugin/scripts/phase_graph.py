#!/usr/bin/env python3
"""Persisted phase-graph kernel (stdlib only).

A port of the estate phase machine (``@continuum/kernel`` 1.1.0) over an
append-only JSON-lines log. Every unit of work is a node; its state is the
fold of its recorded transitions and nothing else.

States: ``proposed``, ``active``, ``gated``, ``held``, ``landed`` (terminal).
Events: ACTIVATE, GATE, GATE_APPROVE, GATE_REJECT, HOLD, BLOCK, RESUME,
REPROPOSE, LAND (needs a non-empty evidence ref). A hold records the state it
was entered from and RESUME returns only there.

A graph lives in ``<root>/.gsd/_graph/<graph>.jsonl``. Writers hold an
exclusive ``flock`` on a sidecar lock while they fold, check and append, so a
transition is always judged against the latest state. A line without its
newline is an interrupted write: readers ignore it and the next writer drops
it. Any other unreadable or illegal line fails closed as ``GraphError``.

:func:`read_jsonl` and :func:`append_jsonl` are the shared helpers for other
append-only stores; they pair with ``fsio.locked``.

CLI::

    python3 phase_graph.py show [--root PATH] [--graph NAME]
    python3 phase_graph.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import TracebackType
from typing import Any

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

GRAPH_DIR = (".gsd", "_graph")
GRAPH_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,60}$")
STATES = ("proposed", "active", "gated", "held", "landed")
EVENTS = ("ACTIVATE", "GATE", "GATE_APPROVE", "GATE_REJECT", "HOLD", "BLOCK",
          "RESUME", "REPROPOSE", "LAND")
# (state, event) -> next state; RESUME's target is the recorded hold origin.
TRANSITIONS = {
    ("proposed", "ACTIVATE"): "active",
    ("active", "GATE"): "gated",
    ("active", "LAND"): "landed",
    ("active", "HOLD"): "held",
    ("active", "BLOCK"): "held",
    ("gated", "GATE_APPROVE"): "active",
    ("gated", "GATE_REJECT"): "held",
    ("gated", "HOLD"): "held",
    ("gated", "BLOCK"): "held",
    ("held", "RESUME"): None,
    ("held", "REPROPOSE"): "proposed",
}


class GraphError(ValueError):
    """Unreadable or inconsistent graph log, or bad arguments."""


class Refused(GraphError):
    """The machine refuses the event; nothing was appended."""


class LockBusy(GraphError, fsio.LockBusy):
    """A non-blocking lock is held elsewhere (catchable as GraphError too)."""


class locked:
    """``fsio.locked`` re-exported, raising this module's ``LockBusy``.

    A fresh ``fsio.locked`` context is created on every ``__enter__`` (and
    cleared on ``__exit__``/failed entry), so one ``locked`` object can be
    re-entered sequentially and retried after a busy failure.
    """

    def __init__(self, path: str | os.PathLike[str], *, blocking: bool = True) -> None:
        self._path = path
        self._blocking = blocking
        self._ctx: Any = None

    def __enter__(self) -> None:
        ctx = fsio.locked(self._path, blocking=self._blocking)
        self._ctx = ctx
        try:
            return ctx.__enter__()
        except fsio.LockBusy as exc:
            self._ctx = None
            # Preserve args exactly; the result is catchable as both
            # GraphError and fsio.LockBusy (dual inheritance above), so
            # every lock path for graph stores must go through here.
            raise LockBusy(*exc.args) from exc

    def __exit__(self, exc_type: type[BaseException] | None,
                 exc: BaseException | None,
                 tb: TracebackType | None) -> bool | None:
        ctx, self._ctx = self._ctx, None
        if ctx is None:
            return None
        return ctx.__exit__(exc_type, exc, tb)


def read_jsonl(path) -> list:
    """Complete lines of an append-only log (an unterminated tail is ignored)."""
    path = Path(path)
    if not path.is_file():
        return []
    data = path.read_bytes()
    return data[:data.rfind(b"\n") + 1].decode("utf-8").splitlines()


def append_jsonl(path, records) -> None:
    """Durably append records; the caller holds the store's lock."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(record, sort_keys=True) + "\n" for record in records)
    with open(path, "a+b") as handle:
        size = handle.seek(0, os.SEEK_END)
        if size:
            handle.seek(size - 1)
            if handle.read(1) != b"\n":
                handle.seek(0)
                handle.truncate(handle.read().rfind(b"\n") + 1)
        handle.write(text.encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())


@dataclass
class Node:
    """One node folded from its transitions."""

    node_id: str
    state: str = "proposed"
    hold_origin: str | None = None
    hold_reason: str | None = None
    hold_kind: str | None = None
    evidence_ref: str | None = None
    history: list = field(default_factory=list)

    def attempts(self) -> int:
        """Entries into ``active`` for work since the last REPROPOSE."""
        count = 0
        for row in self.history:
            if row["event"] == "REPROPOSE":
                count = 0
            elif row["to"] == "active" and row["event"] in ("ACTIVATE", "RESUME"):
                count += 1
        return count


def _target(node: Node, event: str, evidence_ref) -> str:
    if (node.state, event) not in TRANSITIONS:
        raise Refused(f"node {node.node_id!r}: {event} is illegal from {node.state!r}")
    if event == "LAND" and not (isinstance(evidence_ref, str) and evidence_ref.strip()):
        raise Refused(f"node {node.node_id!r}: LAND needs an evidence ref")
    if event == "RESUME":
        return node.hold_origin or "active"
    return TRANSITIONS[(node.state, event)]


def _apply(node: Node, row: dict) -> None:
    node.state = row["to"]
    if row["to"] == "held":
        node.hold_origin = row["from"]
        node.hold_reason = row.get("note")
        node.hold_kind = row.get("kind")
    else:
        node.hold_origin = node.hold_reason = node.hold_kind = None
    if row["event"] == "LAND":
        node.evidence_ref = row.get("evidence_ref")
    node.history.append(row)


class PhaseGraph:
    """The persisted graph ``<root>/.gsd/_graph/<graph>.jsonl``."""

    def __init__(self, root, graph: str = "flow"):
        if not isinstance(graph, str) or GRAPH_RE.fullmatch(graph) is None:
            raise GraphError(f"graph {graph!r} must match {GRAPH_RE.pattern}")
        base = Path(root).joinpath(*GRAPH_DIR)
        self.path = base / f"{graph}.jsonl"
        self.lock_path = base / f"{graph}.lock"

    def fold(self) -> dict:
        """node id -> Node for every node with history."""
        nodes: dict = {}
        try:
            for number, line in enumerate(read_jsonl(self.path), 1):
                if not line.strip():
                    continue
                row = json.loads(line)
                node = nodes.setdefault(row["node"], Node(row["node"]))
                if (row["seq"] != len(node.history) or row["from"] != node.state
                        or row["to"] != _target(node, row["event"],
                                                row.get("evidence_ref"))):
                    raise GraphError(f"graph line {number}: transition does not "
                                     f"follow node {node.node_id!r}")
                _apply(node, row)
        except GraphError:
            raise
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise GraphError(f"graph log {self.path.name} unreadable: {exc}") from exc
        return nodes

    def node(self, node_id: str) -> Node:
        return self.fold().get(node_id) or Node(node_id)

    def send(self, node_id: str, event: str, *, note: str | None = None,
             kind: str | None = None, evidence_ref: str | None = None,
             at: str | None = None, expect_seq: int | None = None) -> Node:
        """Append one transition, judged against the latest state under lock.

        ``expect_seq`` (the history length the caller decided on) refuses the
        event when another writer moved the node first.
        """
        if event not in EVENTS:
            raise GraphError(f"unknown event {event!r}")
        with locked(self.lock_path):
            node = self.node(node_id)
            if expect_seq is not None and expect_seq != len(node.history):
                raise Refused(f"node {node_id!r} moved since it was read")
            row = {"node": node_id, "seq": len(node.history), "event": event,
                   "from": node.state, "to": _target(node, event, evidence_ref),
                   "at": at or datetime.now(timezone.utc).isoformat(timespec="seconds")}
            if row["to"] == "held":
                row["origin"] = node.state
                kind = "blocked" if event == "BLOCK" else kind
            for name, value in (("note", note), ("kind", kind),
                                ("evidence_ref", evidence_ref)):
                if value is not None:
                    row[name] = value
            append_jsonl(self.path, [row])
            _apply(node, row)
        return node

    # Composite moves; each step is an ordinary recorded transition.

    def activate(self, node_id: str, *, note: str | None = None) -> Node:
        """Bring a node to ``active`` from any non-terminal state."""
        node = self.node(node_id)
        if node.state == "proposed":
            node = self.send(node_id, "ACTIVATE", note=note)
        elif node.state == "held":
            node = self.send(node_id, "RESUME", note=note)
        if node.state == "gated":
            node = self.send(node_id, "GATE_APPROVE", note=note)
        if node.state != "active":
            raise Refused(f"node {node_id!r} is {node.state}")
        return node

    def hold(self, node_id: str, reason: str, *, kind: str | None = None) -> Node:
        """Hold a node that has not landed, replacing any earlier hold reason."""
        node = self.node(node_id)
        if node.state in ("proposed", "held"):
            node = self.activate(node_id)
        return self.send(node_id, "HOLD", note=reason, kind=kind)

    def repropose(self, node_id: str, *, note: str | None = None) -> Node:
        """Start a new cycle for a node that was worked on and has not landed."""
        node = self.node(node_id)
        if node.state == "proposed":
            return node
        if node.state in ("active", "gated"):
            self.send(node_id, "HOLD", note=note or "reproposed")
        return self.send(node_id, "REPROPOSE", note=note)

    def land(self, node_id: str, evidence_ref: str) -> Node:
        node = self.node(node_id)
        if node.state == "landed":
            return node
        self.activate(node_id)
        return self.send(node_id, "LAND", evidence_ref=evidence_ref)

    def begin_attempt(self, node_id: str) -> int:
        """Record the start of one attempt and return its number.

        A node found ``active`` belongs to an attempt that never reported; it
        is held first, so the interrupted attempt stays counted.
        """
        node = self.node(node_id)
        if node.state == "active":
            self.send(node_id, "HOLD", note="interrupted before an outcome was recorded")
        elif node.state == "gated" or node.hold_origin == "gated":
            self.repropose(node_id, note="new cycle")
        return self.activate(node_id).attempts()


def _self_test() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        graph = PhaseGraph(tmp)
        graph.send("n", "ACTIVATE")
        graph.send("n", "GATE", note="which way?")
        graph.send("n", "HOLD", note="waiting")
        if graph.send("n", "RESUME").state != "gated":
            return 1
        graph.send("n", "GATE_APPROVE")
        try:
            graph.send("n", "LAND")
        except Refused:
            pass
        else:
            return 1
        graph.send("n", "LAND", evidence_ref="test:1")
        try:
            graph.send("n", "HOLD")
        except Refused:
            pass
        else:
            return 1
        if PhaseGraph(tmp).node("n").state != "landed":
            return 1
        print("ok")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="phase_graph.py",
                                     description="Persisted phase-graph kernel")
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="action")
    p_show = sub.add_parser("show")
    p_show.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    p_show.add_argument("--graph", default="flow")
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.action != "show":
        parser.print_help()
        return 2
    try:
        nodes = PhaseGraph(args.root, args.graph).fold()
    except GraphError as exc:
        print(json.dumps({"status": "usage_error", "error": str(exc)}))
        return 2
    print(json.dumps({node_id: {"state": node.state, "hold_reason": node.hold_reason,
                                "hold_kind": node.hold_kind,
                                "evidence_ref": node.evidence_ref,
                                "transitions": len(node.history)}
                      for node_id, node in sorted(nodes.items())},
                     sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
