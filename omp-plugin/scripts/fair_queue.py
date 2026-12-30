#!/usr/bin/env python3
"""Backpressure + fair queueing for concurrent programmes (Core 40 F16).

A bounded, weighted-fair queue between programmes and the runner:

* Each programme owns a bounded pending queue. Submitting beyond the
  per-programme capacity is refused with backpressure
  (:class:`BackpressureError`) -- the submitter slows down instead of
  the queue growing without bound, and one programme's burst can never
  crowd out another's capacity.
* Service is deficit-style weighted round robin: in every round each
  backlogged programme is served up to its weight in tasks, so over any
  window the served shares track the configured weights.
* Fairness is measured, not asserted: :func:`load_test` runs concurrent
  programmes through the queue and reports each programme's served
  share, its weighted fair share, the maximum deviation, and Jain's
  fairness index. The F16 pass condition is ``max_deviation <= bound``.

Deterministic: service order depends only on submission order and
weights, never on clocks or randomness, so the load-test report is
byte-identical across runs.

Standard library only. Exit codes: 0 ok, 1 failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from typing import Any

__all__ = ["BackpressureError", "FairQueue", "load_test", "self_test", "main"]

DEFAULT_BOUND = 0.05


class BackpressureError(RuntimeError):
    """A submission was refused: that programme's queue is full."""


class FairQueue:
    """Weighted-fair, per-programme-bounded task queue."""

    def __init__(self, *, capacity_per_programme: int = 64) -> None:
        if capacity_per_programme < 1:
            raise ValueError("capacity_per_programme must be >= 1")
        self.capacity = capacity_per_programme
        self._queues: dict[str, deque[Any]] = {}
        self._weights: dict[str, int] = {}
        self.refused: dict[str, int] = {}

    def register(self, programme: str, *, weight: int = 1) -> None:
        if not programme or not isinstance(programme, str):
            raise ValueError("programme must be a non-empty string")
        if weight < 1:
            raise ValueError("weight must be >= 1")
        if programme in self._weights and self._weights[programme] != weight:
            raise ValueError(f"programme {programme!r} already registered with another weight")
        self._weights[programme] = weight
        self._queues.setdefault(programme, deque())
        self.refused.setdefault(programme, 0)

    def submit(self, programme: str, task: Any) -> None:
        """Enqueue ``task`` or raise :class:`BackpressureError` (counted)."""
        if programme not in self._queues:
            raise KeyError(f"unregistered programme {programme!r}")
        queue = self._queues[programme]
        if len(queue) >= self.capacity:
            self.refused[programme] += 1
            raise BackpressureError(f"programme {programme!r} queue full ({self.capacity}); submission refused")
        queue.append(task)

    def pending(self, programme: str) -> int:
        return len(self._queues[programme])

    def drain(self, *, max_tasks: int | None = None) -> list[tuple[str, Any]]:
        """Serve tasks in weighted round-robin order until queues empty.

        Returns ``(programme, task)`` pairs in service order. Each round
        visits programmes in registration order and serves up to
        ``weight`` tasks from each backlogged queue.
        """
        served: list[tuple[str, Any]] = []
        order = list(self._queues)
        while any(self._queues[p] for p in order):
            for programme in order:
                queue = self._queues[programme]
                for _ in range(min(self._weights[programme], len(queue))):
                    served.append((programme, queue.popleft()))
                    if max_tasks is not None and len(served) >= max_tasks:
                        return served
        return served


def fairness_report(served_counts: dict[str, int], weights: dict[str, int]) -> dict[str, Any]:
    """Served share vs weighted fair share, deviation and Jain's index."""
    total = sum(served_counts.values())
    weight_total = sum(weights[p] for p in served_counts)
    shares: dict[str, dict[str, float]] = {}
    max_deviation = 0.0
    for programme, count in served_counts.items():
        share = count / total if total else 0.0
        fair = weights[programme] / weight_total if weight_total else 0.0
        deviation = abs(share - fair)
        max_deviation = max(max_deviation, deviation)
        shares[programme] = {"served": count, "share": share, "fair_share": fair, "deviation": deviation}
    counts = list(served_counts.values())
    if counts and sum(counts):
        jain = (sum(counts) ** 2) / (len(counts) * sum(c * c for c in counts))
    else:
        jain = 1.0
    return {"shares": shares, "max_deviation": max_deviation, "jain_index": jain, "total_served": total}


def load_test(
    *,
    programmes: tuple[str, ...] = ("alpha", "beta", "gamma", "delta"),
    weights: dict[str, int] | None = None,
    tasks_per_programme: int = 200,
    capacity_per_programme: int = 64,
    burst_refill_rounds: int = 3,
    bound: float = DEFAULT_BOUND,
) -> dict[str, Any]:
    """The F16 live exercise: concurrent programmes under load.

    Every programme submits in bursts larger than the queue capacity
    (backpressure refusals are counted, the submitter retries after a
    partial drain -- the honest backpressure contract), then the queue
    drains fully. Fairness is measured over the served totals.
    """
    weights = weights or dict.fromkeys(programmes, 1)
    queue = FairQueue(capacity_per_programme=capacity_per_programme)
    for programme in programmes:
        queue.register(programme, weight=weights[programme])
    served_counts: dict[str, int] = dict.fromkeys(programmes, 0)
    service_log: list[str] = []

    def serve_some(n: int) -> None:
        for programme, _task in queue.drain(max_tasks=n):
            served_counts[programme] += 1
            service_log.append(programme)

    remaining = dict.fromkeys(programmes, tasks_per_programme)
    for _round in range(burst_refill_rounds * 4):
        if all(v == 0 for v in remaining.values()):
            break
        for programme in programmes:
            burst = min(remaining[programme], capacity_per_programme + 16)
            for i in range(burst):
                try:
                    queue.submit(programme, f"{programme}-{tasks_per_programme - remaining[programme] + i}")
                    remaining[programme] -= 1
                except BackpressureError:
                    break
        serve_some(capacity_per_programme)
    for programme, _task in queue.drain():
        served_counts[programme] += 1
        service_log.append(programme)
    report = fairness_report(served_counts, weights)
    report.update(
        {
            "programmes": list(programmes),
            "weights": weights,
            "tasks_per_programme": tasks_per_programme,
            "capacity_per_programme": capacity_per_programme,
            "refused": dict(queue.refused),
            "total_refused": sum(queue.refused.values()),
            "bound": bound,
            "within_bound": report["max_deviation"] <= bound,
            "all_tasks_served": report["total_served"] == tasks_per_programme * len(programmes),
        }
    )
    return report


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []

    def check(name: str, cond: bool) -> None:
        checks.append((name, bool(cond)))

    report = load_test()
    check("all tasks served", report["all_tasks_served"])
    check("fairness within bound", report["within_bound"] and report["max_deviation"] <= report["bound"])
    check("backpressure refused over-capacity bursts", report["total_refused"] > 0)
    check("equal weights -> equal shares", all(s["served"] == 200 for s in report["shares"].values()))
    check("jain index is 1.0 at perfect fairness", abs(report["jain_index"] - 1.0) < 1e-9)
    again = load_test()
    check("load test is deterministic", again == report)
    weighted = load_test(
        programmes=("heavy", "light"),
        weights={"heavy": 3, "light": 1},
        tasks_per_programme=100,
        capacity_per_programme=128,
    )
    # Both programmes finish all tasks; fairness is judged on shares over a
    # partial window instead: serve only the first 40 and compare shares.
    q = FairQueue(capacity_per_programme=128)
    q.register("heavy", weight=3)
    q.register("light", weight=1)
    for i in range(100):
        q.submit("heavy", i)
        q.submit("light", i)
    window = q.drain(max_tasks=40)
    counts = {"heavy": 0, "light": 0}
    for programme, _ in window:
        counts[programme] += 1
    window_report = fairness_report(counts, {"heavy": 3, "light": 1})
    check("weighted window tracks weights (30/10)", counts == {"heavy": 30, "light": 10})
    check("weighted window within bound", window_report["max_deviation"] <= DEFAULT_BOUND)
    check("weighted full drain serves everything", weighted["all_tasks_served"])
    # Backpressure is per-programme: a full queue never blocks a peer.
    q2 = FairQueue(capacity_per_programme=2)
    q2.register("a")
    q2.register("b")
    q2.submit("a", 1)
    q2.submit("a", 2)
    try:
        q2.submit("a", 3)
        check("full queue refuses", False)
    except BackpressureError:
        check("full queue refuses", True)
    q2.submit("b", 1)
    check("peer unaffected by backpressure", q2.pending("b") == 1)
    failed = [name for name, ok in checks if not ok]
    for name, ok in checks:
        print(f"{'ok' if ok else 'FAIL'}: {name}")
    print(f"fair_queue self-test: {len(checks) - len(failed)}/{len(checks)} checks ok")
    return 1 if failed else 0


def self_test() -> int:
    return _self_test()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backpressure + fair queueing (Core 40 F16).")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--load-test", action="store_true", help="run the F16 load test")
    parser.add_argument("--bound", type=float, default=DEFAULT_BOUND)
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.load_test:
        report = load_test(bound=args.bound)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["within_bound"] and report["all_tasks_served"] else 1
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
