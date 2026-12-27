#!/usr/bin/env python3
"""Bounded milestone-goal loop for Omp workers (ralph-milestone).

Milestone-as-goal coupling: a GSD milestone is the goal of this loop.
init records milestone_id and goal with the ordered work units decomposed
from that milestone.  This module is a pure state machine: it never
executes arbitrary shell and never does the work itself.  The calling
worker reads the next unit from step, does that one unit itself, then
reports back through complete.  The milestone (goal, via plan_hash) is
thus coupled to bounded worker iterations with no execution power here.

Frozen plan hash: plan_hash is sha256(milestone_id + goal)[:12] hex,
computed once at init and stored.  Plan edits inside the loop are
forbidden (ralph-exec hardening); changing milestone or goal requires a
fresh init and a new hash.  resume_key is plan_hash, a colon, and the
iteration count, so it is stable within an iteration and reruns skip
completed iterations.

HITL escape: when BLOCKED (cap reached, or stall: stall_limit step calls
without an intervening complete), step emits JSON with status BLOCKED,
reason, plan_hash, iteration, resume_key, next_unit, remaining, and a
hitl object asking the worker to yield for human approval instead of
prompting interactively.

Exit codes: 0 ok/next, 3 BLOCKED, 4 COMPLETE, 2 usage/missing-state.
State lives in .gsd/ralph-milestone/state.json under the repo, written
atomically (temp file in same dir, fsync, rename).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

STATE_REL = Path(".gsd") / "ralph-milestone" / "state.json"
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_BLOCKED = 3
EXIT_COMPLETE = 4
DEFAULT_MAX_TOTAL = 50
DEFAULT_STALL_LIMIT = 2


class StateError(Exception):
    """Missing or unreadable ralph-milestone state."""


def state_path(repo: str | Path) -> Path:
    return Path(repo) / STATE_REL


def plan_hash_for(milestone_id: str, goal: str) -> str:
    return hashlib.sha256((milestone_id + goal).encode("utf-8")).hexdigest()[:12]


def resume_key_for(plan_hash: str, iteration: int) -> str:
    return plan_hash + ":" + str(iteration)


def save_state(repo: str | Path, state: dict[str, Any]) -> None:
    fsio.atomic_write_json(state_path(repo), state)


def load_state(repo: str | Path) -> dict[str, Any]:
    path = state_path(repo)
    if not path.is_file():
        raise StateError("missing state: " + str(path))
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise StateError("unreadable state: " + str(path)) from exc
    if not isinstance(state, dict):
        raise StateError("unreadable state: " + str(path))
    for key in ("milestone_id", "goal", "plan_hash", "units", "pointer", "iteration"):
        if key not in state:
            raise StateError("incomplete state, missing " + key + ": " + str(path))
    return state


def next_unit(state: dict[str, Any]) -> Any:
    pointer = int(state["pointer"])
    units = state["units"]
    if pointer >= len(units):
        return None
    return units[pointer]


def remaining_count(state: dict[str, Any]) -> int:
    return len(state["units"]) - int(state["pointer"])


def base_payload(state: dict[str, Any], status: str) -> dict[str, Any]:
    return {
        "status": status,
        "plan_hash": state["plan_hash"],
        "iteration": int(state["iteration"]),
        "resume_key": resume_key_for(state["plan_hash"], int(state["iteration"])),
        "next_unit": next_unit(state),
        "remaining": remaining_count(state),
    }


def blocked_payload(state: dict[str, Any], reason: str) -> dict[str, Any]:
    payload = base_payload(state, "BLOCKED")
    payload["reason"] = reason
    if reason == "stall":
        payload["stall"] = int(state.get("stall", 0))
        payload["stall_limit"] = int(state.get("stall_limit", DEFAULT_STALL_LIMIT))
    if reason == "cap":
        payload["max_total"] = int(state.get("max_total", DEFAULT_MAX_TOTAL))
    payload["hitl"] = {
        "action": "yield",
        "needs": "human-approval",
        "reason": reason,
        "resume_key": payload["resume_key"],
    }
    return payload


def init_state(
    repo: str | Path,
    milestone_id: str,
    goal: str,
    units: list[Any],
    max_total: int = DEFAULT_MAX_TOTAL,
    stall_limit: int = DEFAULT_STALL_LIMIT,
) -> tuple[int, dict[str, Any]]:
    if not milestone_id or not milestone_id.strip():
        raise StateError("milestone-id must not be empty")
    if not goal or not goal.strip():
        raise StateError("goal must not be empty")
    if not units:
        raise StateError("at least one --unit is required")
    if not int(max_total) >= 1:
        raise StateError("max-total must be at least 1")
    if not int(stall_limit) >= 1:
        raise StateError("stall-limit must be at least 1")
    plan_hash = plan_hash_for(milestone_id, goal)
    state = {
        "milestone_id": milestone_id,
        "goal": goal,
        "plan_hash": plan_hash,
        "units": list(units),
        "completed": [],
        "pointer": 0,
        "iteration": 1,
        "max_total": int(max_total),
        "stall_limit": int(stall_limit),
        "stall": 0,
        "status": "active",
        "resume_key": resume_key_for(plan_hash, 1),
    }
    save_state(repo, state)
    return (EXIT_OK, dict(state))


def step_state(repo: str | Path) -> tuple[int, dict[str, Any]]:
    state = load_state(repo)
    if int(state["pointer"]) >= len(state["units"]):
        return (EXIT_COMPLETE, base_payload(state, "COMPLETE"))
    if int(state["iteration"]) > int(state.get("max_total", DEFAULT_MAX_TOTAL)):
        return (EXIT_BLOCKED, blocked_payload(state, "cap"))
    state["stall"] = int(state.get("stall", 0)) + 1
    state["resume_key"] = resume_key_for(state["plan_hash"], int(state["iteration"]))
    save_state(repo, state)
    if state["stall"] >= int(state.get("stall_limit", DEFAULT_STALL_LIMIT)):
        return (EXIT_BLOCKED, blocked_payload(state, "stall"))
    return (EXIT_OK, base_payload(state, "NEXT"))


def complete_state(repo: str | Path) -> tuple[int, dict[str, Any]]:
    state = load_state(repo)
    if int(state["pointer"]) >= len(state["units"]):
        return (EXIT_COMPLETE, base_payload(state, "COMPLETE"))
    if int(state["iteration"]) > int(state.get("max_total", DEFAULT_MAX_TOTAL)):
        return (EXIT_BLOCKED, blocked_payload(state, "cap"))
    unit = state["units"][int(state["pointer"])]
    state["completed"] = list(state.get("completed", [])) + [unit]
    state["pointer"] = int(state["pointer"]) + 1
    state["iteration"] = int(state["iteration"]) + 1
    state["stall"] = 0
    state["resume_key"] = resume_key_for(state["plan_hash"], int(state["iteration"]))
    if int(state["pointer"]) >= len(state["units"]):
        state["status"] = "complete"
    else:
        state["status"] = "active"
    save_state(repo, state)
    payload = base_payload(state, "COMPLETE" if state["status"] == "complete" else "NEXT")
    payload["completed_unit"] = unit
    payload["stall"] = 0
    return (EXIT_OK, payload)


def status_state(repo: str | Path) -> tuple[int, dict[str, Any]]:
    state = load_state(repo)
    return (EXIT_OK, dict(state))


def self_test() -> int:
    failures: list[str] = []

    def check(label: str, condition: object) -> None:
        if condition:
            print("PASS: " + label)
        else:
            print("FAIL: " + label)
            failures.append(label)

    try:
        with tempfile.TemporaryDirectory(prefix="ralph-milestone-") as tmp:
            base = Path(tmp)
            repo = str(base / "happy")
            code, state = init_state(repo, "m1", "ship v1", ["a", "b", "c"])
            expected = hashlib.sha256("m1ship v1".encode("utf-8")).hexdigest()[:12]
            check("init writes frozen plan_hash", code == EXIT_OK and state["plan_hash"] == expected)
            check("init defaults max_total 50 stall_limit 2", state["max_total"] == 50 and state["stall_limit"] == 2)
            code, s1 = step_state(repo)
            check("step emits next unit a", code == EXIT_OK and s1["next_unit"] == "a" and s1["remaining"] == 3)
            rk1 = s1["resume_key"]
            check("resume_key stable per iteration", status_state(repo)[1]["resume_key"] == rk1)
            code, c1 = complete_state(repo)
            check(
                "complete marks a and bumps iteration",
                code == EXIT_OK and c1["completed_unit"] == "a" and c1["iteration"] == 2,
            )
            code, s2 = step_state(repo)
            check(
                "step after complete emits b new key",
                code == EXIT_OK and s2["next_unit"] == "b" and s2["resume_key"] != rk1,
            )
            check("resume_key is plan_hash colon iteration", s2["resume_key"] == expected + ":" + str(s2["iteration"]))
            code, c2 = complete_state(repo)
            check("second complete marks b", code == EXIT_OK and c2["completed_unit"] == "b")
            code, s3 = step_state(repo)
            check("step emits c", code == EXIT_OK and s3["next_unit"] == "c" and s3["remaining"] == 1)
            code, c3 = complete_state(repo)
            check("complete marks c", code == EXIT_OK and c3["completed_unit"] == "c")
            code, s4 = step_state(repo)
            check(
                "finish all exits COMPLETE 4",
                code == EXIT_COMPLETE and s4["status"] == "COMPLETE" and s4["remaining"] == 0,
            )
            repo2 = str(base / "stall")
            init_state(repo2, "m2", "goal two", ["a", "b"])
            code, st1 = step_state(repo2)
            rk = st1["resume_key"]
            code, st2 = step_state(repo2)
            check(
                "stall path exits BLOCKED 3",
                code == EXIT_BLOCKED and st2["status"] == "BLOCKED" and st2["reason"] == "stall",
            )
            check(
                "stall keeps resume_key and HITL escape",
                st2["resume_key"] == rk and st2.get("hitl", {}).get("needs") == "human-approval",
            )
            code, rec = complete_state(repo2)
            check("complete recovers from stall", code == EXIT_OK and rec["completed_unit"] == "a")
            code, st3 = step_state(repo2)
            check("step after recovery emits b", code == EXIT_OK and st3["next_unit"] == "b")
            repo3 = str(base / "cap")
            init_state(repo3, "m3", "goal three", ["a", "b", "c"], max_total=2)
            step_state(repo3)
            complete_state(repo3)
            step_state(repo3)
            complete_state(repo3)
            code, cap = step_state(repo3)
            check(
                "cap path exits BLOCKED 3",
                code == EXIT_BLOCKED and cap["reason"] == "cap" and cap["status"] == "BLOCKED",
            )
            missing_ok = False
            try:
                step_state(str(base / "empty"))
            except StateError:
                missing_ok = True
            check("missing state is StateError exit 2", missing_ok)
    except Exception as exc:
        print("FAIL: self-test raised " + repr(exc))
        failures.append("exception")
    if failures:
        return 1
    print("PASS: self-test")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ralph_milestone.py", description="Bounded milestone-goal loop state machine.", allow_abbrev=False
    )
    parser.add_argument("--self-test", action="store_true", help="run tempfile self-test and exit")
    sub = parser.add_subparsers(dest="command")
    p_init = sub.add_parser("init", allow_abbrev=False, help="create state")
    p_init.add_argument("--milestone-id", required=True)
    p_init.add_argument("--goal", required=True)
    p_init.add_argument("--unit", action="append", required=True, metavar="NAME", help="work unit, repeatable")
    p_init.add_argument("--repo", default=".")
    p_init.add_argument("--max-total", type=int, default=DEFAULT_MAX_TOTAL)
    p_init.add_argument("--stall-limit", type=int, default=DEFAULT_STALL_LIMIT)
    for name in ("step", "complete", "status"):
        p = sub.add_parser(name, allow_abbrev=False, help=name + " state")
        p.add_argument("--repo", default=".")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.command is None:
        parser.print_usage(sys.stderr)
        return EXIT_USAGE
    try:
        if args.command == "init":
            code, payload = init_state(
                args.repo,
                args.milestone_id,
                args.goal,
                list(args.unit or []),
                max_total=args.max_total,
                stall_limit=args.stall_limit,
            )
        elif args.command == "step":
            code, payload = step_state(args.repo)
        elif args.command == "complete":
            code, payload = complete_state(args.repo)
        elif args.command == "status":
            code, payload = status_state(args.repo)
        else:
            parser.print_usage(sys.stderr)
            return EXIT_USAGE
    except StateError as exc:
        print(
            json.dumps({"status": "error", "error": "missing-state", "message": str(exc)}, sort_keys=True),
            file=sys.stderr,
        )
        return EXIT_USAGE
    print(json.dumps(payload, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
