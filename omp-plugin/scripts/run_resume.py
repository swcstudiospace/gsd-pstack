#!/usr/bin/env python3
"""Checkpoint-granular resume for Core runs (Core 40 F4).

runner.resume reports where a run stopped at STATE granularity
("status: running; verify the work's real state"). Checkpoint
granularity is finer: while a run is in flight, the host records one
lifecycle-bus event per completed work step
(lifecycle_events.record_checkpoint, type "run.checkpoint", F31).
plan() joins the two sources:

* the runner's own honest state report (status, last transition,
  what is owed, next allowed transitions) -- never restated, always
  read live from the record through runner.resume;
* the run's checkpoint events on the bus, in order.

Given the run's ordered step list, the plan marks each step
checkpointed or outstanding and names the exact step to resume
from. A step counts as done only when its checkpoint event is on
the bus: the plan never invents progress. When every step is
checkpointed and the run is still in "running", the plan reports
ready_for_verifying -- the resume drives the remaining transitions
through the runner as usual (via lifecycle_events.drive_transition
when events are wanted).

The exercise (and the self-test) prove the matrix condition on
fixture runs: a run killed mid-flight (abandoned after two of four
checkpoints) resumes from the exact next step and reaches the same
verdict as an uninterrupted control run of the same brief shape.

Standard library only, like the rest of the Core tooling. Exit codes:
0 ok, 1 failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lifecycle_events  # noqa: E402
import lifecycle_fsm  # noqa: E402
import runner  # noqa: E402

FIXTURE_STEPS = ["gather", "build", "verify-leg", "report"]


def checkpoints_for(repo: Path, run_id: str) -> list[str]:
    """The run's checkpointed steps, in bus order."""
    return [
        event["step"]
        for event in lifecycle_events.events_for(repo, run_id)
        if event["type"] == "run.checkpoint" and event.get("step")
    ]


def plan(repo: Path, run_id: str, steps: list[str]) -> dict[str, Any]:
    """The checkpoint-granular resume plan for one run."""
    report = runner.resume(repo, run_id)
    done = checkpoints_for(repo, run_id)
    done_set = set(done)
    resume_from = next((step for step in steps if step not in done_set), None)
    return {
        "run_id": run_id,
        "tool": report["tool"],
        "status": report["status"],
        "terminal": report["terminal"],
        "interrupted": report["interrupted"],
        "owed": report["owed"],
        "next_allowed": report["next_allowed"],
        "steps": [{"step": step, "checkpointed": step in done_set} for step in steps],
        "checkpoints_recorded": done,
        "resume_from": resume_from,
        "ready_for_verifying": report["status"] == "running" and resume_from is None,
    }


def _complete_run(
    repo: Path, registry: dict[str, Any], run_id: str, steps: list[str], verdict: dict[str, Any]
) -> None:
    """Drive a run from running to done, checkpointing the given steps."""
    for step in steps:
        lifecycle_events.record_checkpoint(repo, run_id, step)
    lifecycle_events.drive_transition(repo, registry, run_id, "verifying", note="all steps checkpointed")
    lifecycle_events.drive_transition(repo, registry, run_id, "done", verdict=verdict, note="verdict accepted")


def exercise(repo: Path, registry: dict[str, Any]) -> dict[str, Any]:
    """Control run vs killed-and-resumed run; both must reach one verdict."""
    verdict = lifecycle_fsm.FIXTURE_VERDICT

    # Control: uninterrupted.
    _, out = runner.dispatch(repo, registry, prompt="alpha fix control run")
    control_id = out["work_order"]["run_id"]
    lifecycle_events.drive_transition(repo, registry, control_id, "running", note="work started")
    _complete_run(repo, registry, control_id, FIXTURE_STEPS, verdict)
    control, _ = runner.find_run(repo, control_id)

    # Killed: abandoned after two checkpoints (the driver simply stops;
    # the record stays in running, exactly as a killed run leaves it).
    _, out = runner.dispatch(repo, registry, prompt="alpha fix killed run")
    killed_id = out["work_order"]["run_id"]
    lifecycle_events.drive_transition(repo, registry, killed_id, "running", note="work started")
    for step in FIXTURE_STEPS[:2]:
        lifecycle_events.record_checkpoint(repo, killed_id, step)
    plan_before = plan(repo, killed_id, FIXTURE_STEPS)

    # Resume: checkpoint only the outstanding steps, then complete.
    _complete_run(repo, registry, killed_id, FIXTURE_STEPS[2:], verdict)
    resumed, _ = runner.find_run(repo, killed_id)
    plan_after = plan(repo, killed_id, FIXTURE_STEPS)

    same_verdict = (
        control.get("verdict") == resumed.get("verdict")
        and control["verdict"] is not None
    )
    return {
        "steps": FIXTURE_STEPS,
        "control_run": {"run_id": control_id, "status": control["status"], "verdict": control.get("verdict")},
        "killed_run": {"run_id": killed_id, "status_at_kill": plan_before["status"]},
        "plan_at_kill": plan_before,
        "resumed_run": {"run_id": killed_id, "status": resumed["status"], "verdict": resumed.get("verdict")},
        "plan_after_resume": plan_after,
        "same_verdict": same_verdict,
        "ok": (
            same_verdict
            and plan_before["resume_from"] == FIXTURE_STEPS[2]
            and plan_before["interrupted"]
            and resumed["status"] == "done"
            and plan_after["resume_from"] is None
        ),
    }


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    registry = runner._fixture_registry()
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        playbooks = repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        result = exercise(repo, registry)
    expect(result["plan_at_kill"]["resume_from"] == "verify-leg", "killed run resumes from the exact next step")
    expect(result["plan_at_kill"]["interrupted"], "killed run reports interrupted")
    expect(result["resumed_run"]["status"] == "done", "resumed run completes")
    expect(result["same_verdict"], "resumed run reaches the uninterrupted run's verdict")
    expect(result["ok"], "exercise ok")
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_plan = sub.add_parser("plan", help="print the resume plan for a run")
    p_plan.add_argument("--run", required=True)
    p_plan.add_argument("--steps", required=True, help="comma-separated ordered step list")
    p_cp = sub.add_parser("checkpoint", help="record a checkpoint for a run")
    p_cp.add_argument("--run", required=True)
    p_cp.add_argument("--step", required=True)
    p_cp.add_argument("--note", default="")
    sub.add_parser("exercise", help="run the matrix live exercise on a scratch repo")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if args.command == "exercise":
        registry = runner._fixture_registry()
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            playbooks = repo / "plugins/pstack/skills/poteto-mode/playbooks"
            playbooks.mkdir(parents=True)
            (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
            result = exercise(repo, registry)
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    if args.command == "plan":
        steps = [s.strip() for s in args.steps.split(",") if s.strip()]
        try:
            result = plan(args.repo, args.run, steps)
        except runner.RunnerError as exc:
            print(f"plan failed: {exc}")
            return 1
        except (OSError, ValueError) as exc:
            print(f"plan failed: {exc}")
            return 2
        print(json.dumps(result, indent=2))
        return 0
    if args.command == "checkpoint":
        try:
            event = lifecycle_events.record_checkpoint(args.repo, args.run, args.step, note=args.note)
        except runner.RunnerError as exc:
            print(f"checkpoint failed: {exc}")
            return 1
        except (OSError, ValueError) as exc:
            print(f"checkpoint failed: {exc}")
            return 2
        print(json.dumps(event, indent=2))
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(runner.run_cli(main))
