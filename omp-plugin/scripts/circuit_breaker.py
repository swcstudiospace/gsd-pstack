#!/usr/bin/env python3
"""Circuit breakers on tool calls (Core 40 F17).

Wraps a tool callable so repeated failures stop reaching the tool:

* CLOSED    -- calls pass through; ``failure_threshold`` consecutive
               failures trip the breaker OPEN.
* OPEN      -- calls fail fast with :class:`BreakerOpen` and never touch
               the tool, until ``reset_seconds`` have elapsed on the
               (injectable) clock.
* HALF-OPEN -- the next call is a single trial: success closes the
               breaker (counters reset), failure re-opens it.

Every state change is appended to an in-memory cycle log
(``{"seq", "from", "to", "at", "reason"}``) -- the breaker cycle log the
F17 exercise files as evidence. The log carries no wall-clock timestamps
unless the caller injects a clock, so a fault-injection run with a fixed
clock is byte-deterministic.

Standard library only. Exit codes: 0 ok, 1 failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

__all__ = ["BreakerOpen", "CircuitBreaker", "fault_inject", "self_test", "main"]

CLOSED = "closed"
OPEN = "open"
HALF_OPEN = "half-open"


class BreakerOpen(RuntimeError):
    """A call was refused because the breaker is open."""


class CircuitBreaker:
    """One breaker per protected tool (or tool family)."""

    def __init__(
        self,
        name: str,
        *,
        failure_threshold: int = 3,
        reset_seconds: float = 30.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if not name or not isinstance(name, str):
            raise ValueError("breaker name must be a non-empty string")
        if isinstance(failure_threshold, bool) or not isinstance(failure_threshold, int):
            raise ValueError("failure_threshold must be an integer >= 1")
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if isinstance(reset_seconds, bool) or not isinstance(reset_seconds, (int, float)):
            raise ValueError("reset_seconds must be a finite number >= 0")
        if not math.isfinite(reset_seconds) or reset_seconds < 0:
            raise ValueError("reset_seconds must be a finite number >= 0")
        self.name = name
        self.failure_threshold = failure_threshold
        self.reset_seconds = float(reset_seconds)
        self._clock = clock or time.monotonic
        self.state = CLOSED
        self.consecutive_failures = 0
        self.opened_at: float | None = None
        self.cycle_log: list[dict[str, Any]] = []
        # Admission and completion bookkeeping are serialized; the
        # protected call itself runs outside the lock. In HALF_OPEN
        # exactly one trial is reserved at a time.
        self._lock = threading.Lock()
        self._trial_in_flight = False

    def _advance(self, to_state: str, reason: str) -> None:
        entry = {
            "seq": len(self.cycle_log) + 1,
            "from": self.state,
            "to": to_state,
            "at": self._clock(),
            "reason": reason,
        }
        self.state = to_state
        self.cycle_log.append(entry)

    def call(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Run fn under breaker protection; re-raises its failures.

        Thread-safe: admission (including the single half-open trial
        reservation) and completion bookkeeping hold the lock; fn
        itself runs outside it, so a slow tool never blocks admission
        decisions for other callers.
        """
        trial = False
        with self._lock:
            if self.state == OPEN:
                if self.opened_at is None:  # invariant: OPEN implies opened_at is set
                    raise BreakerOpen(f"breaker {self.name!r} is open; call refused")
                if self._clock() - self.opened_at >= self.reset_seconds:
                    self._advance(HALF_OPEN, "reset elapsed; trial call admitted")
                else:
                    raise BreakerOpen(f"breaker {self.name!r} is open; call refused without reaching the tool")
            if self.state == HALF_OPEN:
                if self._trial_in_flight:
                    raise BreakerOpen(f"breaker {self.name!r} is half-open; a trial call is already in flight")
                self._trial_in_flight = True
                trial = True
        try:
            result = fn(*args, **kwargs)
        except BaseException:
            # Bookkeeping must run for EVERY exit path (including
            # KeyboardInterrupt/SystemExit): a leaked trial reservation
            # would wedge the breaker half-open forever.
            with self._lock:
                if trial:
                    self._trial_in_flight = False
                self._on_failure(trial)
            raise
        with self._lock:
            if trial:
                self._trial_in_flight = False
            self._on_success(trial)
        return result

    def _on_success(self, trial: bool) -> None:
        # Completion is judged by the ADMISSION context, not whatever
        # state the breaker has since moved to: a stale non-trial
        # completion landing after the breaker opened must not close
        # or rewire it.
        if trial:
            self.consecutive_failures = 0
            self._advance(CLOSED, "trial call succeeded")
        elif self.state == CLOSED:
            self.consecutive_failures = 0
        # else: stale completion from before a state change; ignored.

    def _on_failure(self, trial: bool) -> None:
        if trial:
            self.opened_at = self._clock()
            self._advance(OPEN, "trial call failed; re-opened")
            return
        if self.state != CLOSED:
            # Stale failure from a call admitted in an earlier state;
            # the breaker's current state already reflects newer facts.
            return
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.failure_threshold:
            self.opened_at = self._clock()
            self._advance(OPEN, f"{self.consecutive_failures} consecutive failures")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "name": self.name,
                "state": self.state,
                "consecutive_failures": self.consecutive_failures,
                "failure_threshold": self.failure_threshold,
                "reset_seconds": self.reset_seconds,
                "cycle_log": [dict(entry) for entry in self.cycle_log],
            }


def fault_inject(*, clock_start: float = 1000.0) -> dict[str, Any]:
    """The F17 live exercise: a tool that fails, recovers, fails again.

    Deterministic (injected clock). Returns the breaker cycle log plus
    counters proving the tool was NOT reached while the breaker was open.
    """
    now = [clock_start]
    breaker = CircuitBreaker("faulty-tool", failure_threshold=3, reset_seconds=10.0, clock=lambda: now[0])
    calls = {"reached": 0, "refused": 0}
    healthy = {"ok": False}

    def tool() -> str:
        calls["reached"] += 1
        if not healthy["ok"]:
            raise RuntimeError("injected tool failure")
        return "ok"

    def attempt() -> str:
        try:
            result: str = breaker.call(tool)
            return result
        except BreakerOpen:
            calls["refused"] += 1
            return "refused-open"
        except RuntimeError:
            return "failed"

    outcomes = [attempt(), attempt(), attempt()]  # 3 failures -> OPEN
    outcomes.append(attempt())  # refused fast, tool not reached
    now[0] += 10.0  # reset elapses -> next call is the half-open trial
    outcomes.append(attempt())  # trial fails -> OPEN again
    now[0] += 10.0
    healthy["ok"] = True
    outcomes.append(attempt())  # trial succeeds -> CLOSED
    outcomes.append(attempt())  # normal call through the closed breaker
    return {
        "outcomes": outcomes,
        "calls": calls,
        "final_state": breaker.state,
        "cycle_log": breaker.cycle_log,
    }


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []

    def check(name: str, cond: bool) -> None:
        checks.append((name, bool(cond)))

    report = fault_inject()
    check("breaker ends closed", report["final_state"] == CLOSED)
    check(
        "cycle is open -> half-open -> open -> half-open -> closed",
        [(e["from"], e["to"]) for e in report["cycle_log"]]
        == [
            (CLOSED, OPEN),
            (OPEN, HALF_OPEN),
            (HALF_OPEN, OPEN),
            (OPEN, HALF_OPEN),
            (HALF_OPEN, CLOSED),
        ],
    )
    check(
        "tool not reached while open",
        report["calls"]["refused"] == 1 and report["calls"]["reached"] == 6,
    )
    check(
        "outcomes narrate the cycle",
        report["outcomes"] == ["failed", "failed", "failed", "refused-open", "failed", "ok", "ok"],
    )
    # A success mid-count resets the consecutive-failure counter.
    now = [0.0]
    b = CircuitBreaker("t", failure_threshold=2, reset_seconds=5.0, clock=lambda: now[0])

    def fail() -> None:
        raise RuntimeError("x")

    steps: list[tuple[Any, bool]] = [
        (fail, False),
        (lambda: "y", False),
        (fail, False),
        (fail, True),
    ]
    for fn, expect_open in steps:
        try:
            b.call(fn)
        except RuntimeError:
            pass
        check(f"counter reset honoured (open={expect_open})", (b.state == OPEN) == expect_open)
    for kwargs in ({"failure_threshold": 0}, {"reset_seconds": -1.0}):
        try:
            CircuitBreaker("bad", **kwargs)
            check(f"rejects {kwargs}", False)
        except ValueError:
            check(f"rejects {kwargs}", True)
    # Review round 1 (PR #314): NaN/non-integer validation + single trial.
    import math as _math

    for bad_reset in (_math.nan, _math.inf):
        try:
            CircuitBreaker("bad", reset_seconds=bad_reset)
            check(f"rejects reset_seconds={bad_reset}", False)
        except ValueError:
            check(f"rejects reset_seconds={bad_reset}", True)
    try:
        CircuitBreaker("bad", failure_threshold=1.5)  # type: ignore[arg-type]
        check("rejects non-integer failure_threshold", False)
    except ValueError:
        check("rejects non-integer failure_threshold", True)
    # While a half-open trial is in flight, a nested call is refused:
    # exactly one trial reaches the tool.
    now2 = [0.0]
    b2 = CircuitBreaker("trial", failure_threshold=1, reset_seconds=5.0, clock=lambda: now2[0])

    def boom() -> None:
        raise RuntimeError("x")

    try:
        b2.call(boom)
    except RuntimeError:
        pass
    now2[0] += 5.0
    nested: list[str] = []

    def trial() -> str:
        try:
            b2.call(lambda: "nested")
            nested.append("admitted")
        except BreakerOpen:
            nested.append("refused")
        return "trial-ok"

    check("half-open trial succeeds", b2.call(trial) == "trial-ok")
    check("nested call during trial refused (single trial)", nested == ["refused"])
    check("breaker closed after trial", b2.state == CLOSED)
    # Review round 2 (PR #314): BaseException bookkeeping, stale
    # completions judged by admission context, snapshot consistency.
    now3 = [0.0]
    b3 = CircuitBreaker("leak", failure_threshold=1, reset_seconds=5.0, clock=lambda: now3[0])
    try:
        b3.call(boom)
    except RuntimeError:
        pass
    now3[0] += 5.0

    def trial_interrupt() -> None:
        raise KeyboardInterrupt

    try:
        b3.call(trial_interrupt)
        check("trial BaseException propagates", False)
    except KeyboardInterrupt:
        check("trial BaseException propagates", True)
    check("trial reservation cleared after BaseException", b3._trial_in_flight is False)
    check("breaker re-opened after interrupted trial", b3.state == OPEN)
    snap = b3.snapshot()
    check("snapshot is a consistent copy", snap["state"] == OPEN and snap["cycle_log"] is not b3.cycle_log)
    failed = [name for name, ok in checks if not ok]
    for name, ok in checks:
        print(f"{'ok' if ok else 'FAIL'}: {name}")
    print(f"circuit_breaker self-test: {len(checks) - len(failed)}/{len(checks)} checks ok")
    return 1 if failed else 0


def self_test() -> int:
    return _self_test()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Circuit breaker on tool calls (Core 40 F17).")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--fault-inject", action="store_true", help="run the F17 fault-injection exercise")
    parser.add_argument("--out", type=Path, default=None, help="write the exercise report JSON here")
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.fault_inject:
        report = fault_inject()
        text = json.dumps(report, indent=2, sort_keys=True) + "\n"
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile("w", dir=args.out.parent, delete=False, encoding="utf-8") as fh:
                fh.write(text)
                tmp = Path(fh.name)
            tmp.replace(args.out)
        print(text, end="")
        return 0 if report["final_state"] == CLOSED else 1
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
