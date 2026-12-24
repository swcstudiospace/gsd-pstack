#!/usr/bin/env python3
"""Spawn adapters for gsd-poteto subagents (P5 primitives, SPE-47139).

Every kind returns the frozen Common Result shape::

    {"kind": "swarm"|"gsd-core"|"task",
     "status": "ok"|"error"|"timeout"|"cancelled",
     "output": str, "evidence": [str paths], "error": str|None,
     "duration_s": float, "skills": [str], "run_id": str|None}

* run_subagent(kind, prompt, skills=(), timeout_s=..., executor=None,
  run_id=None, *, cancel_event=None, model=None) validates its inputs
  (kind in KINDS, skills a sequence of non-empty strings, timeout_s a
  required finite number > 0), echoes the declared skills in the result,
  and passes them to the executor. The executor protocol is
  ``callable(prompt, skills, timeout_s) -> {"output": str, "evidence": [str]}``
  (extra ``status``/``error`` keys, as returned by omp_print_executor, are
  honoured). Executor output is never truncated.
* kind="task" defaults to omp_print_executor, a real subprocess adapter
  running ``omp -p --no-session [--model M] <prompt>``. kinds "swarm" and
  "gsd-core" are host-routed (spawning lives outside this repo), so they
  REQUIRE an injected executor; without one run_subagent raises
  SubagentRunnerError naming the kind rather than faking success.
* Timeout is enforced here: the executor runs on a daemon thread joined
  against timeout_s, so a sleeping executor still reports "timeout".
  The thread itself cannot be killed (cooperative executors should raise
  CancelledError / TimeoutError; omp_print_executor maps its subprocess
  timeout to a timeout result). cancel_event (threading.Event-like, with
  is_set()) is checked before dispatch and polled while waiting; an
  executor raising CancelledError also maps to "cancelled".
* This module writes no run records and no files at all.

Usage:
    subagent_runner.py run --kind task --prompt "..." [--timeout 120]
                           [--skill x]... [--run-id ID] [--model M]
    subagent_runner.py --self-test

Exit codes: 0 = result ok / self-test passes, 1 = non-ok result status /
self-test failure, 2 = refused (validation).
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import subprocess
import sys
import threading
import time
from collections.abc import Mapping
from functools import partial
from typing import Any, Protocol

KINDS = ("swarm", "gsd-core", "task")
HOST_ROUTED_KINDS = frozenset({"swarm", "gsd-core"})
STATUSES = ("ok", "error", "timeout", "cancelled")
COMMON_RESULT_KEYS = (
    "kind",
    "status",
    "output",
    "evidence",
    "error",
    "duration_s",
    "skills",
    "run_id",
)
DEFAULT_TIMEOUT_S = 120.0


class SubagentRunnerError(Exception):
    """An input or adapter-boundary violation (never a fake result)."""


class CancelledError(Exception):
    """An executor raises this to report cooperative cancellation."""


class Executor(Protocol):
    """callable(prompt, skills, timeout_s) -> {"output", "evidence"}."""

    def __call__(self, prompt: str, skills: list[str], timeout_s: float) -> Any: ...


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _validate_kind(kind: Any) -> str:
    if not isinstance(kind, str) or kind not in KINDS:
        raise SubagentRunnerError(
            f"kind must be one of {list(KINDS)}; got {kind!r}"
        )
    return kind


def _validate_prompt(prompt: Any) -> str:
    if not isinstance(prompt, str) or not prompt.strip():
        raise SubagentRunnerError(
            f"prompt must be a non-empty string; got {prompt!r}"
        )
    return prompt


def _validate_skills(skills: Any) -> list[str]:
    if skills is None or isinstance(skills, (str, bytes)):
        raise SubagentRunnerError(
            "skills must be a sequence of strings, not a single string; "
            f"got {skills!r}"
        )
    try:
        items = list(skills)
    except TypeError as exc:
        raise SubagentRunnerError(
            f"skills must be a sequence of strings; got {skills!r}"
        ) from exc
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise SubagentRunnerError(
                f"every skill must be a non-empty string; got {item!r}"
            )
    return items


def _validate_timeout(timeout_s: Any) -> float:
    if timeout_s is None:
        raise SubagentRunnerError(
            "timeout_s is required and must be a finite number > 0"
        )
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)):
        raise SubagentRunnerError(
            f"timeout_s must be a finite number > 0; got {timeout_s!r}"
        )
    value = float(timeout_s)
    if not math.isfinite(value) or value <= 0:
        raise SubagentRunnerError(
            f"timeout_s must be a finite number > 0; got {timeout_s!r}"
        )
    return value


def _validate_optional_label(value: Any, label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise SubagentRunnerError(
            f"{label} must be None or a non-empty string; got {value!r}"
        )
    return value


def _validate_cancel_event(cancel_event: Any) -> None:
    if cancel_event is None:
        return
    if not callable(getattr(cancel_event, "is_set", None)):
        raise SubagentRunnerError(
            "cancel_event must be None or an object with a callable "
            f"is_set(); got {cancel_event!r}"
        )


def _result(
    kind: str,
    status: str,
    output: str,
    evidence: list[str],
    error: str | None,
    duration_s: float,
    skills: list[str],
    run_id: str | None,
) -> dict[str, Any]:
    """Build a Common Result with exactly the frozen key set."""
    return {
        "kind": kind,
        "status": status,
        "output": output,
        "evidence": evidence,
        "error": error,
        "duration_s": float(duration_s),
        "skills": skills,
        "run_id": run_id,
    }


def _coerce_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


# ---------------------------------------------------------------------------
# Default ``task`` executor: real omp subprocess adapter
# ---------------------------------------------------------------------------


def omp_print_executor(
    prompt: str,
    skills: Any = (),
    timeout_s: Any = None,
    model: str | None = None,
    *,
    run_fn: Any = None,
) -> dict[str, Any]:
    """Run ``omp -p --no-session [--model M] <prompt>`` via subprocess.

    A prompt starting with ``-`` or ``@`` is refused: omp takes the prompt
    as a positional argument and would read it as a flag or a file.

    Returns {"output", "evidence": [], "status", "error"}: a subprocess
    timeout maps to status "timeout", a non-zero exit to "error" (with
    the exit code and stderr in the message). ``skills`` is accepted for
    protocol compatibility and validated; skill discovery is the host's
    job, so it is not forwarded to the omp CLI. ``run_fn`` injects a
    subprocess.run replacement (used by tests/self-test); a missing omp
    binary raises SubagentRunnerError.
    """
    prompt = _validate_prompt(prompt)
    if prompt.startswith(("-", "@")):
        raise SubagentRunnerError(
            "prompt must not start with '-' or '@': omp would read it as a "
            "flag or a file inclusion")
    _validate_skills(skills)
    timeout = _validate_timeout(timeout_s)
    model = _validate_optional_label(model, "model")
    run = subprocess.run if run_fn is None else run_fn
    if not callable(run):
        raise SubagentRunnerError(f"run_fn must be callable; got {run_fn!r}")
    argv = ["omp", "-p", "--no-session"]
    if model is not None:
        argv += ["--model", model]
    argv.append(prompt)
    try:
        completed = run(
            argv, capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "output": _coerce_text(getattr(exc, "stdout", None)),
            "evidence": [],
            "status": "timeout",
            "error": f"timeout after {timeout}s waiting for omp",
        }
    except FileNotFoundError as exc:
        raise SubagentRunnerError(f"omp executable not found: {exc}") from exc
    stdout = _coerce_text(getattr(completed, "stdout", None))
    stderr = _coerce_text(getattr(completed, "stderr", None)).strip()
    returncode = getattr(completed, "returncode", None)
    if returncode != 0:
        message = f"omp exited with status {returncode}"
        if stderr:
            message += f": {stderr}"
        return {
            "output": stdout,
            "evidence": [],
            "status": "error",
            "error": message,
        }
    return {"output": stdout, "evidence": [], "status": "ok", "error": None}


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


def _interpret_executor_value(
    kind: str,
    value: Any,
    skills: list[str],
    run_id: str | None,
    duration_s: float,
    timeout_s: float,
) -> dict[str, Any]:
    """Map an executor return value onto the Common Result shape."""

    def fail(message: str) -> dict[str, Any]:
        return _result(kind, "error", "", [], message, duration_s, skills, run_id)

    if isinstance(value, str):
        return _result(kind, "ok", value, [], None, duration_s, skills, run_id)
    if not isinstance(value, Mapping):
        return fail(
            "executor must return a mapping with output/evidence; "
            f"got {type(value).__name__}"
        )
    status = value.get("status", "ok")
    if status not in STATUSES:
        return fail(f"executor returned invalid status {status!r}")
    output = value.get("output", "")
    if output is None:
        output = ""
    if not isinstance(output, str):
        return fail(
            f"executor returned non-string output: {type(output).__name__}"
        )
    evidence = value.get("evidence", [])
    if evidence is None:
        evidence_list: list[str] = []
    elif isinstance(evidence, str):
        evidence_list = [evidence]
    elif isinstance(evidence, (list, tuple)) and all(
        isinstance(item, str) for item in evidence
    ):
        evidence_list = list(evidence)
    else:
        return fail("executor returned invalid evidence (expected list of str)")
    error = value.get("error")
    if error is not None and not isinstance(error, str):
        return fail("executor returned a non-string error")
    if status == "ok":
        error = None
    elif error is None:
        error = {
            "error": "executor reported error",
            "timeout": f"timeout after {timeout_s}s",
            "cancelled": "cancelled by executor",
        }[status]
    return _result(
        kind, status, output, evidence_list, error, duration_s, skills, run_id
    )


def run_subagent(
    kind: str,
    prompt: str,
    skills: Any = (),
    timeout_s: Any = None,
    executor: Any = None,
    run_id: str | None = None,
    *,
    cancel_event: Any = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Run one subagent through its adapter; return a Common Result.

    Raises SubagentRunnerError for invalid kind/prompt/skills/timeout/
    run_id/model/cancel_event/executor, and for host-routed kinds
    ("swarm", "gsd-core") called without an injected executor. Executor
    failures are reported in the result (status error/timeout/cancelled),
    never raised. Output is returned verbatim (no truncation).
    """
    started = time.monotonic()

    def elapsed() -> float:
        return time.monotonic() - started

    kind = _validate_kind(kind)
    prompt = _validate_prompt(prompt)
    skills_list = _validate_skills(skills)
    timeout = _validate_timeout(timeout_s)
    run_id = _validate_optional_label(run_id, "run_id")
    model = _validate_optional_label(model, "model")
    _validate_cancel_event(cancel_event)
    if executor is not None and not callable(executor):
        raise SubagentRunnerError(f"executor must be callable; got {executor!r}")
    if executor is None and kind in HOST_ROUTED_KINDS:
        raise SubagentRunnerError(
            f"kind={kind!r} requires an injected executor: host-routed "
            "spawning lives outside this repo and no default adapter exists"
        )
    effective: Any = (
        executor if executor is not None else partial(omp_print_executor, model=model)
    )

    def cancelled(message: str) -> dict[str, Any]:
        return _result(
            kind, "cancelled", "", [], message, elapsed(), list(skills_list), run_id
        )

    if cancel_event is not None and cancel_event.is_set():
        return cancelled("cancelled before dispatch")

    outcome: dict[str, Any] = {}

    def _target() -> None:
        try:
            outcome["value"] = effective(prompt, list(skills_list), timeout)
        except Exception as exc:  # mapped onto the result below
            outcome["error"] = exc

    thread = threading.Thread(target=_target, name="subagent-runner", daemon=True)
    thread.start()
    deadline = started + timeout
    cancelled_during = False
    while thread.is_alive():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        thread.join(min(0.05, remaining))
        if not thread.is_alive():
            break
        if cancel_event is not None and cancel_event.is_set():
            cancelled_during = True
            break
    duration = elapsed()
    if cancelled_during:
        return _result(
            kind,
            "cancelled",
            "",
            [],
            "cancelled via cancel_event",
            duration,
            list(skills_list),
            run_id,
        )
    if thread.is_alive():
        return _result(
            kind,
            "timeout",
            "",
            [],
            f"timeout after {timeout}s",
            duration,
            list(skills_list),
            run_id,
        )
    exc = outcome.get("error")
    if exc is not None:
        detail = str(exc) or type(exc).__name__
        if isinstance(exc, CancelledError):
            return _result(
                kind,
                "cancelled",
                "",
                [],
                f"cancelled by executor: {detail}",
                duration,
                list(skills_list),
                run_id,
            )
        if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
            return _result(
                kind,
                "timeout",
                "",
                [],
                f"timeout after {timeout}s: {detail}",
                duration,
                list(skills_list),
                run_id,
            )
        return _result(
            kind, "error", "", [], detail, duration, list(skills_list), run_id
        )
    return _interpret_executor_value(
        kind, outcome.get("value"), list(skills_list), run_id, duration, timeout
    )


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------


def self_test() -> int:
    """Drill every adapter mode with fake executors; 0 only if all behave."""
    failures: list[str] = []
    seen: dict[str, Any] = {}

    def report(label: str, ok: bool) -> None:
        print(f"{'PASS' if ok else 'FAIL'}: {label}")
        if not ok:
            failures.append(label)

    def expect_refused(label: str, fn: Any, needle: str = "") -> None:
        try:
            fn()
        except SubagentRunnerError as exc:
            ok = needle in str(exc)
            print(f"{'PASS' if ok else 'FAIL'}: {label} refused: {exc}")
            if not ok:
                failures.append(label)
            return
        print(f"FAIL: {label} was accepted")
        failures.append(label)

    def ok_executor(prompt: str, skills: list[str], timeout_s: float) -> dict[str, Any]:
        seen["prompt"] = prompt
        seen["skills"] = list(skills)
        seen["timeout_s"] = timeout_s
        return {"output": f"did: {prompt}", "evidence": ["ev-1.txt"]}

    common = set(COMMON_RESULT_KEYS)
    for kind in KINDS:
        result = run_subagent(
            kind,
            f"work for {kind}",
            skills=("alpha", "beta"),
            timeout_s=5.0,
            executor=ok_executor,
            run_id="run-selftest",
        )
        report(
            f"{kind} ok result has the common shape",
            set(result) == common
            and result["kind"] == kind
            and result["status"] == "ok"
            and result["output"] == f"did: work for {kind}"
            and result["evidence"] == ["ev-1.txt"]
            and result["error"] is None
            and result["skills"] == ["alpha", "beta"]
            and result["run_id"] == "run-selftest"
            and isinstance(result["duration_s"], float)
            and seen.get("skills") == ["alpha", "beta"],
        )
    expect_refused(
        "swarm without executor",
        lambda: run_subagent("swarm", "p", timeout_s=1.0),
        "swarm",
    )
    expect_refused(
        "gsd-core without executor",
        lambda: run_subagent("gsd-core", "p", timeout_s=1.0),
        "gsd-core",
    )
    expect_refused(
        "invalid kind",
        lambda: run_subagent("bogus", "p", timeout_s=1.0, executor=ok_executor),
    )
    expect_refused(
        "timeout zero",
        lambda: run_subagent("task", "p", timeout_s=0, executor=ok_executor),
    )
    expect_refused(
        "timeout infinite",
        lambda: run_subagent("task", "p", timeout_s=math.inf, executor=ok_executor),
    )

    def boom_executor(prompt: str, skills: list[str], timeout_s: float) -> Any:
        raise RuntimeError("kaboom")

    boom = run_subagent("task", "p", timeout_s=5.0, executor=boom_executor)
    report(
        "executor raising -> error with message",
        set(boom) == common
        and boom["status"] == "error"
        and "kaboom" in (boom["error"] or ""),
    )

    def timeout_executor(prompt: str, skills: list[str], timeout_s: float) -> Any:
        raise TimeoutError("executor deadline")

    timed_out = run_subagent("task", "p", timeout_s=5.0, executor=timeout_executor)
    report(
        "executor TimeoutError -> timeout",
        set(timed_out) == common and timed_out["status"] == "timeout",
    )

    def sleepy_executor(prompt: str, skills: list[str], timeout_s: float) -> Any:
        time.sleep(2.0)
        return {"output": "late", "evidence": []}

    slept = run_subagent("task", "p", timeout_s=0.2, executor=sleepy_executor)
    report(
        "sleeping executor -> timeout at the deadline",
        set(slept) == common
        and slept["status"] == "timeout"
        and slept["duration_s"] < 1.5,
    )

    calls: list[str] = []

    def counting_executor(prompt: str, skills: list[str], timeout_s: float) -> Any:
        calls.append(prompt)
        return {"output": "should not run", "evidence": []}

    preset = threading.Event()
    preset.set()
    cancelled = run_subagent(
        "task", "p", timeout_s=5.0, executor=counting_executor, cancel_event=preset
    )
    report(
        "pre-set cancel_event -> cancelled before dispatch",
        set(cancelled) == common
        and cancelled["status"] == "cancelled"
        and calls == [],
    )

    def cancelling_executor(prompt: str, skills: list[str], timeout_s: float) -> Any:
        raise CancelledError("operator stop")

    raised_cancel = run_subagent(
        "task", "p", timeout_s=5.0, executor=cancelling_executor
    )
    report(
        "executor CancelledError -> cancelled",
        set(raised_cancel) == common and raised_cancel["status"] == "cancelled",
    )

    def fake_run_ok(argv: list[str], **kwargs: Any) -> Any:
        seen["argv"] = list(argv)
        seen["run_kwargs"] = dict(kwargs)
        return subprocess.CompletedProcess(argv, 0, stdout="hello\n", stderr="")

    omp_ok = omp_print_executor("say hi", ["s1"], 3.0, model="m-x", run_fn=fake_run_ok)
    report(
        "omp_print_executor runs omp -p --no-session --model <prompt>",
        omp_ok["status"] == "ok"
        and omp_ok["output"] == "hello\n"
        and seen.get("argv")
        == ["omp", "-p", "--no-session", "--model", "m-x", "say hi"]
        and seen["run_kwargs"].get("timeout") == 3.0
        and seen["run_kwargs"].get("text") is True,
    )

    def fake_run_fail(argv: list[str], **kwargs: Any) -> Any:
        return subprocess.CompletedProcess(argv, 3, stdout="", stderr="bad thing")

    omp_fail = omp_print_executor("p", (), 3.0, run_fn=fake_run_fail)
    report(
        "omp_print_executor non-zero exit -> error",
        omp_fail["status"] == "error" and "3" in (omp_fail["error"] or ""),
    )

    def fake_run_timeout(argv: list[str], **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(argv, kwargs.get("timeout"))

    omp_timeout = omp_print_executor("p", (), 0.5, run_fn=fake_run_timeout)
    report(
        "omp_print_executor subprocess timeout -> timeout",
        omp_timeout["status"] == "timeout",
    )

    with contextlib.redirect_stderr(io.StringIO()):
        cli_refused = main(
            ["run", "--kind", "swarm", "--prompt", "p", "--timeout", "1"]
        )
    report("CLI swarm without executor refused (exit 2)", cli_refused == 2)
    return 1 if failures else 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Subagent runner: common-result spawn adapters per kind.",
    )
    parser.add_argument(
        "--self-test", action="store_true", help="run in-process adapter drills"
    )
    sub = parser.add_subparsers(dest="command")
    run = sub.add_parser("run", help="run one subagent and print its result JSON")
    run.add_argument("--kind", required=True, choices=list(KINDS))
    run.add_argument("--prompt", required=True)
    run.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S)
    run.add_argument("--skill", action="append", default=None, dest="skills")
    run.add_argument("--run-id", default=None)
    run.add_argument("--model", default=None)
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.command == "run":
        try:
            result = run_subagent(
                args.kind,
                args.prompt,
                skills=tuple(args.skills or ()),
                timeout_s=args.timeout,
                run_id=args.run_id,
                model=args.model,
            )
        except SubagentRunnerError as exc:
            print(f"SubagentRunnerError: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["status"] == "ok" else 1
    parser.error("a run subcommand or --self-test is required")
    return 2


if __name__ == "__main__":
    sys.exit(main())
