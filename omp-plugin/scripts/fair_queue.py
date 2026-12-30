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
import threading
from collections import deque
from typing import Any

__all__ = ["BackpressureError", "FairQueue", "load_test", "self_test", "main"]

DEFAULT_BOUND = 0.05


class BackpressureError(RuntimeError):
    """A submission was refused: that programme's queue is full."""


class FairQueue:
    """Weighted-fair, per-programme-bounded task queue.

    Thread-safe: register/submit/drain hold the queue lock, so the
    capacity check and the append are one atomic step and concurrent
    submitters cannot overshoot the bound. The round-robin cursor
    persists across drain calls, so chunked drains keep rotating
    instead of restarting at the first programme every time.
    """

    def __init__(self, *, capacity_per_programme: int = 64) -> None:
        if isinstance(capacity_per_programme, bool) or not isinstance(capacity_per_programme, int):
            raise ValueError("capacity_per_programme must be an integer >= 1")
        if capacity_per_programme < 1:
            raise ValueError("capacity_per_programme must be >= 1")
        self.capacity = capacity_per_programme
        self._queues: dict[str, deque[Any]] = {}
        self._weights: dict[str, int] = {}
        self.refused: dict[str, int] = {}
        self._lock = threading.Lock()
        self._cursor = 0
        self._deficit: dict[str, int] = {}

    def register(self, programme: str, *, weight: int = 1) -> None:
        if not programme or not isinstance(programme, str):
            raise ValueError("programme must be a non-empty string")
        if isinstance(weight, bool) or not isinstance(weight, int):
            raise ValueError("weight must be an integer >= 1")
        if weight < 1:
            raise ValueError("weight must be >= 1")
        with self._lock:
            if programme in self._weights and self._weights[programme] != weight:
                raise ValueError(f"programme {programme!r} already registered with another weight")
            self._weights[programme] = weight
            self._queues.setdefault(programme, deque())
            self.refused.setdefault(programme, 0)
            self._deficit.setdefault(programme, 0)

    def submit(self, programme: str, task: Any) -> None:
        """Enqueue ``task`` or raise :class:`BackpressureError` (counted)."""
        with self._lock:
            if programme not in self._queues:
                raise KeyError(f"unregistered programme {programme!r}")
            queue = self._queues[programme]
            if len(queue) >= self.capacity:
                self.refused[programme] += 1
                raise BackpressureError(f"programme {programme!r} queue full ({self.capacity}); submission refused")
            queue.append(task)

    def pending(self, programme: str) -> int:
        with self._lock:
            return len(self._queues[programme])

    def drain(self, *, max_tasks: int | None = None) -> list[tuple[str, Any]]:
        """Serve tasks in weighted round-robin order until queues empty.

        Returns ``(programme, task)`` pairs in service order. Each round
        visits programmes in registration order (starting at the
        persistent cursor) and serves up to ``weight`` tasks from each
        backlogged queue. ``max_tasks=0`` serves nothing; a negative
        limit is a usage error.
        """
        if max_tasks is not None:
            if isinstance(max_tasks, bool) or not isinstance(max_tasks, int):
                raise ValueError("max_tasks must be an integer >= 0")
            if max_tasks < 0:
                raise ValueError("max_tasks must be >= 0")
            if max_tasks == 0:
                return []
        served: list[tuple[str, Any]] = []
        with self._lock:
            order = list(self._queues)
            if not order:
                return served
            # Deficit round robin: each visit adds the programme's
            # weight to its deficit and serves up to the deficit.
            # Deficits persist across drain calls, so a chunked drain
            # that stops mid-programme does NOT discard the rest of
            # that programme's quantum (no fairness loss at chunk
            # boundaries).
            idx = self._cursor % len(order)
            idle_visits = 0
            while any(self._queues[p] for p in order):
                programme = order[idx % len(order)]
                queue = self._queues[programme]
                if queue:
                    idle_visits = 0
                    # Top up only when starting a fresh quantum: a
                    # resumption mid-quantum (deficit left over from a
                    # chunked drain) must not add the weight twice.
                    if self._deficit[programme] == 0:
                        self._deficit[programme] += self._weights[programme]
                    budget = self._deficit[programme]
                    while queue and budget > 0:
                        served.append((programme, queue.popleft()))
                        budget -= 1
                        if max_tasks is not None and len(served) >= max_tasks:
                            self._deficit[programme] = budget if queue else 0
                            # Quantum exhausted: rotate to the next
                            # programme; quantum remaining: resume here.
                            self._cursor = (idx + 1) % len(order) if budget == 0 else idx % len(order)
                            return served
                    self._deficit[programme] = budget if queue else 0
                else:
                    self._deficit[programme] = 0
                    idle_visits += 1
                    if idle_visits >= len(order):
                        break
                idx += 1
            self._cursor = idx % len(order)
        return served


def fairness_report(served_counts: dict[str, int], weights: dict[str, int]) -> dict[str, Any]:
    """Served share vs weighted fair share, deviation and Jain's index."""
    missing = [p for p in served_counts if p not in weights]
    if missing:
        raise ValueError(f"served programme(s) missing from weights: {missing}")
    for programme in weights:
        served_counts.setdefault(programme, 0)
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
    # Jain over weight-normalized counts: a perfectly weighted outcome
    # (served proportional to weights) scores 1.0.
    normalized = [count / weights[p] for p, count in served_counts.items() if weights[p] > 0]
    if normalized and sum(normalized):
        jain = (sum(normalized) ** 2) / (len(normalized) * sum(c * c for c in normalized))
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
    # Scheduling fairness is measured over the service log itself, not
    # just the totals: at every full-cycle prefix (a multiple of the
    # total weight served), the prefix shares are compared against the
    # weighted fair shares. A scheduler that served one programme dry
    # before touching the others would blow this bound even with equal
    # final totals.
    cycle = sum(weights[p] for p in programmes)
    weight_total = cycle
    prefix_counts = dict.fromkeys(programmes, 0)
    max_prefix_deviation = 0.0
    prefixes_measured = 0
    # Lag is measured at EVERY prefix, in tasks: how far each
    # programme's served count sits from its fair share of the prefix.
    # Weighted round robin guarantees lag <= max weight; a scheduler
    # that starved a programme mid-stream would exceed it even if the
    # cycle-boundary shares looked fair.
    max_prefix_lag = 0.0
    for idx, programme in enumerate(service_log, start=1):
        prefix_counts[programme] += 1
        if weight_total > 0:
            for p in programmes:
                fair_so_far = idx * weights[p] / weight_total
                max_prefix_lag = max(max_prefix_lag, abs(prefix_counts[p] - fair_so_far))
        if cycle > 0 and idx % cycle == 0:
            prefix = fairness_report(prefix_counts, weights)
            max_prefix_deviation = max(max_prefix_deviation, prefix["max_deviation"])
            prefixes_measured += 1
    max_weight = max(weights[p] for p in programmes) if programmes else 0
    report.update(
        {
            "max_prefix_deviation": max_prefix_deviation,
            "prefixes_measured": prefixes_measured,
            "max_prefix_lag": max_prefix_lag,
            "lag_bound": max_weight,
            "service_log": service_log,
        }
    )
    report.update(
        {
            "programmes": list(programmes),
            "weights": weights,
            "tasks_per_programme": tasks_per_programme,
            "capacity_per_programme": capacity_per_programme,
            "refused": dict(queue.refused),
            "total_refused": sum(queue.refused.values()),
            "bound": bound,
            "within_bound": report["max_deviation"] <= bound
            and max_prefix_deviation <= bound
            and max_prefix_lag <= max_weight,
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
    # Review round 1 (PR #314): cursor, limits, validation, weighted Jain.
    q3 = FairQueue(capacity_per_programme=8)
    q3.register("a")
    q3.register("b")
    for i in range(3):
        q3.submit("a", i)
        q3.submit("b", i)
    first = q3.drain(max_tasks=1)
    second = q3.drain(max_tasks=1)
    check(
        "chunked drains rotate via the persistent cursor",
        [first[0][0], second[0][0]] == ["a", "b"],
    )
    check("drain(max_tasks=0) serves nothing", q3.drain(max_tasks=0) == [])
    try:
        q3.drain(max_tasks=-1)
        check("negative max_tasks refused", False)
    except ValueError:
        check("negative max_tasks refused", True)
    for bad_capacity in (0, 1.5):
        try:
            FairQueue(capacity_per_programme=bad_capacity)  # type: ignore[arg-type]
            check(f"capacity {bad_capacity} refused", False)
        except ValueError:
            check(f"capacity {bad_capacity} refused", True)
    try:
        FairQueue().register("x", weight=1.5)  # type: ignore[arg-type]
        check("non-integer weight refused", False)
    except ValueError:
        check("non-integer weight refused", True)
    weighted_report = fairness_report({"heavy": 30, "light": 10}, {"heavy": 3, "light": 1})
    check(
        "jain is weight-normalized (30/10 at 3:1 -> 1.0)",
        abs(weighted_report["jain_index"] - 1.0) < 1e-9,
    )
    check(
        "prefix fairness measured and within bound",
        report["prefixes_measured"] > 0 and report["max_prefix_deviation"] <= report["bound"],
    )
    # Review round 2 (PR #314): deficit carryover, lag bound, guards.
    q4 = FairQueue(capacity_per_programme=128)
    q4.register("heavy", weight=3)
    q4.register("light", weight=1)
    for i in range(100):
        q4.submit("heavy", i)
        q4.submit("light", i)
    singles = [q4.drain(max_tasks=1)[0][0] for _ in range(8)]
    check(
        "deficit carries across 1-task drains (hhhl hhhl)",
        singles == ["heavy", "heavy", "heavy", "light", "heavy", "heavy", "heavy", "light"],
    )
    check(
        "prefix lag within the WRR bound",
        report["max_prefix_lag"] <= report["lag_bound"],
    )
    try:
        fairness_report({"ghost": 1}, {"a": 1})
        check("served programme missing from weights refused", False)
    except ValueError:
        check("served programme missing from weights refused", True)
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
