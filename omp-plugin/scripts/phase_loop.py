#!/usr/bin/env python3
"""Phase-loop attachment dispatch and worker failure routing (v20, stdlib only).

The /gsd-poteto phase loop runs a phase as steps (discuss -> plan -> execute
-> audit) with one worker per phase step. Around those steps the loop
dispatches the skill-chains manifest's attachments at the four invocation
points, in this order: pre-discuss, post-plan, post-execute, phase-audit.
Each attachment is the entry's skills followed by its pstack workbook
(``skill_chains.run_chain``); an attachment never spawns a second worker for
the step itself.

Rules:
- No manifest at all -> every point reports ``no_manifest`` (exit 0): the
  plain /gsd-poteto behaviour is unchanged (empty-registry regression).
- A point with no entry for the subcommand reports ``not_attached`` with a
  reason (never a silent drop).
- A failure is never downgraded: a verification-participating entry that
  fails is a ``verification_failed`` gate failure (exit 5); an entry with
  ``failure_policy: degrade`` (non-verification) is recorded ``degraded``
  with its reason and the point continues; other failures return their class
  code from the skill_chains table.
- Worker/step failures are classified through core_contract: transient ->
  bounded retry (max_attempts with backoff), deterministic -> escalate with
  the evidence, blocked_on_human -> route to HITL, config -> preflight stop.

Exit codes (core_contract module "phase_loop"): 0 ok, 1 findings, 2 usage,
3 skill_failed, 4 workbook_failed, 5 verification_failed, 6 chain_error.
CLI::

    python3 phase_loop.py points
    python3 phase_loop.py dispatch --point post-plan --goal "..." --phase 83 [--subcommand NAME]
    python3 phase_loop.py dispatch-phase --goal "..." --phase 83
    python3 phase_loop.py classify --exit 3
    python3 phase_loop.py --self-test
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
import time
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, Callable, cast

if TYPE_CHECKING:
    from phase_graph import PhaseGraph

SCHEMA_VERSION = 1
PHASE_POINTS = ("pre-discuss", "post-plan", "post-execute", "phase-audit")
POINT_STEP = {"pre-discuss": "discuss", "post-plan": "plan",
              "post-execute": "execute", "phase-audit": "audit"}
BACKOFF_SECONDS = (1, 2, 4)
EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_SKILL = 3
EXIT_WORKBOOK = 4
EXIT_VERIFICATION = 5
EXIT_CHAIN = 6

_CONTRACT: ModuleType | None = None
_SKILL_CHAINS: ModuleType | None = None


class PhaseLoopError(ValueError):
    """Bad usage (unknown point, unwritable state)."""


def _load_module(tag: str, filename: str) -> ModuleType:
    path = Path(__file__).resolve().parent / filename
    spec = importlib.util.spec_from_file_location(tag, path)
    if spec is None or spec.loader is None:
        raise PhaseLoopError(f"cannot load {filename} at {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _contract() -> ModuleType:
    global _CONTRACT
    if _CONTRACT is None:
        _CONTRACT = _load_module("phase_loop_core_contract", "core_contract.py")
    return _CONTRACT


def _skill_chains() -> ModuleType:
    global _SKILL_CHAINS
    if _SKILL_CHAINS is None:
        _SKILL_CHAINS = _load_module("phase_loop_skill_chains", "skill_chains.py")
    return _SKILL_CHAINS


def _point_subcommands(data: dict[str, Any], point: str) -> list[str]:
    """Distinct subcommands with an entry declared at this invocation point."""
    names: list[str] = []
    for entry in data.get("entries") or []:
        if not isinstance(entry, dict) or entry.get("invocation_point") != point:
            continue
        name = entry.get("subcommand")
        if isinstance(name, str) and name not in names:
            names.append(name)
    return names


_SEVERITY_RANK = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 6: 5, 5: 6}


def _worse(current: int, candidate: int) -> int:
    """Return the more severe of two exit codes (verification fails hardest)."""
    if _SEVERITY_RANK.get(candidate, 0) > _SEVERITY_RANK.get(current, 0):
        return candidate
    return current


def _entry_view(name: str, point: str, chosen: list[dict[str, Any]], env: dict[str, Any]) -> dict[str, Any]:
    """One attachment record from the chosen entries and the run envelope."""
    runs = [rec for rec in (env.get("entries") or []) if isinstance(rec, dict)]
    skill_ids = sorted({skill["id"] for rec in runs
                        for skill in (rec.get("skills") or [])
                        if isinstance(skill, dict) and isinstance(skill.get("id"), str)})
    workbooks = sorted({rec["workbook"]["path"] for rec in runs
                        if isinstance(rec.get("workbook"), dict)
                        and isinstance(rec["workbook"].get("path"), str)})
    return {
        "subcommand": name,
        "point": point,
        "entry_ids": [entry["id"] for entry in chosen],
        "verification_participating": any(bool(entry.get("verification_participating"))
                                          for entry in chosen),
        "failure_policy": chosen[0]["failure_policy"] if chosen else None,
        "skills": skill_ids,
        "workbooks": workbooks,
        "run_status": env.get("status"),
        "exit_code": None,
        "status": "pending",
    }


def dispatch_point(root: str | Path, point: str, *, goal: str | None = None,
                   phase: int | None = None, subcommand: str | None = None,
                   runner: Any = None) -> tuple[int, dict[str, Any]]:
    """Dispatch the manifest attachments declared at one invocation point.

    Returns (exit_code, payload); payload is deterministic JSON with the
    attachment records and the skipped (lower-precedence) entries + reasons.
    """
    root = Path(root)
    if point not in PHASE_POINTS:
        raise PhaseLoopError(f"point must be one of {', '.join(PHASE_POINTS)}")
    if phase is not None and (isinstance(phase, bool)
                              or not isinstance(phase, int) or phase < 1):
        raise PhaseLoopError("phase must be a positive integer")
    contract = _contract()
    sc = runner or _skill_chains()
    payload: dict[str, Any] = {"schema_version": SCHEMA_VERSION, "point": point,
               "subcommand": subcommand, "phase": phase, "goal": goal,
               "status": "ok", "attachments": [], "skipped": []}
    try:
        data = sc.load(root)
    except sc.ChainError as exc:
        payload.update({"status": "findings", "findings": [str(exc)]})
        return EXIT_FINDINGS, payload
    if data is None:
        if sc.manifest_path(root).is_file():
            payload.update({"status": "findings",
                            "findings": ["manifest is JSON null (expected an object)"]})
            return EXIT_FINDINGS, payload
        payload["status"] = "no_manifest"
        payload["skipped"].append({"point": point, "reason": "no_manifest"})
        return EXIT_OK, payload
    findings = sc.validate(root, data)
    if findings:
        payload.update({"status": "findings", "findings": findings})
        return EXIT_FINDINGS, payload
    names = _point_subcommands(data, point)
    if subcommand is not None:
        if subcommand not in names:
            payload["status"] = "not_attached"
            payload["skipped"].append({"point": point, "subcommand": subcommand,
                                       "reason": "no_entry_at_point"})
            return EXIT_OK, payload
        names = [subcommand]
    if not names:
        payload["status"] = "not_attached"
        payload["skipped"].append({"point": point, "reason": "no_entry_at_point"})
        return EXIT_OK, payload

    worst = EXIT_OK
    degraded: list[str] = []
    for name in names:
        chosen, skipped = sc.chosen_entries(data, name, point)
        for item in skipped:
            payload["skipped"].append({"point": point, "subcommand": name,
                                       "entry": item["id"],
                                       "reason": item["reason"]})
        if not chosen:
            continue
        try:
            code, env = sc.run_chain(root, name, goal=goal, phase=phase, point=point)
        except (sc.ChainError, OSError) as exc:
            view = _entry_view(name, point, chosen, {})
            view["exit_code"] = EXIT_FINDINGS
            view["status"] = "findings"
            view["reason"] = str(exc)
            payload["attachments"].append(view)
            worst = _worse(worst, EXIT_FINDINGS)
            continue
        view = _entry_view(name, point, chosen, env)
        view["exit_code"] = code
        if code == EXIT_OK:
            if env.get("status") == "partial":
                view["status"] = "degraded"
                details = [f"{rec.get('id')}: {rec.get('degraded')}"
                           for rec in env.get("entries") or []
                           if isinstance(rec, dict) and rec.get("degraded")]
                view["reason"] = "degraded: " + ("; ".join(details) or
                                                 ", ".join(env.get("degraded") or []))
                degraded.append(name)
            else:
                view["status"] = "invoked"
            payload["attachments"].append(view)
            continue
        findings = env.get("findings")
        reason = env.get("error")
        if not reason and isinstance(findings, list) and findings:
            reason = "; ".join(str(item) for item in findings)
        view["reason"] = str(reason or env.get("status") or "failed")
        if isinstance(env.get("failed_entry"), str):
            view["failed_entry"] = env["failed_entry"]
        if code == EXIT_VERIFICATION:
            view["status"] = "verification_failed"
            view["verification_participating"] = True
        elif code == EXIT_WORKBOOK:
            view["status"] = "workbook_failed"
        elif code == EXIT_CHAIN:
            view["status"] = "chain_error"
        elif code == EXIT_USAGE:
            view["status"] = "usage_error"
        elif code == EXIT_FINDINGS:
            view["status"] = "findings"
        else:
            view["status"] = "skill_failed"
        payload["attachments"].append(view)
        worst = _worse(worst, code)
    if worst != EXIT_OK:
        payload["status"] = contract.module_outcome("phase_loop", worst)
        return worst, payload
    if degraded:
        payload["status"] = "partial"
        payload["degraded"] = sorted(degraded)
    return EXIT_OK, payload


def dispatch_phase(root: str | Path, *, goal: str | None = None, phase: int | None = None,
                   subcommand: str | None = None,
                   runner: Any = None) -> tuple[int, dict[str, Any]]:
    """Dispatch all four invocation points in phase order for one phase."""
    root = Path(root)
    contract = _contract()
    report: dict[str, Any] = {"schema_version": SCHEMA_VERSION, "phase": phase, "goal": goal,
              "status": "ok", "points": []}
    worst = EXIT_OK
    for point in PHASE_POINTS:
        code, payload = dispatch_point(root, point, goal=goal, phase=phase,
                                       subcommand=subcommand, runner=runner)
        report["points"].append(payload)
        worst = _worse(worst, code)
        if code != EXIT_OK:
            break
    report["exit_code"] = worst
    if worst != EXIT_OK:
        report["status"] = contract.module_outcome("phase_loop", worst)
    elif any(point_payload.get("status") == "partial"
             for point_payload in report["points"]):
        report["status"] = "partial"
    return worst, report


def step_report() -> list[dict[str, Any]]:
    """The phase steps and the invocation point each one is wrapped by."""
    return [{"step": POINT_STEP[point], "point": point,
             "workers": 1} for point in PHASE_POINTS]


def classify_worker_failure(exit_code: int, payload: dict[str, Any] | None = None) -> str | None:
    """None for ok; otherwise a core_contract failure class for the failure."""
    contract = _contract()
    if exit_code == 0:
        return None
    if isinstance(payload, dict):
        declared = payload.get("failure_class")
        if isinstance(declared, str) and declared in contract.FAILURE_CLASSES:
            return declared
    if exit_code == EXIT_USAGE:
        return "config"
    return "deterministic"


def route_worker_failure(exit_code: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Route spec for a worker failure: retry | escalate | hitl | preflight_stop."""
    contract = _contract()
    failure_class = classify_worker_failure(exit_code, payload)
    if failure_class is None:
        return {"failure_class": None, "route": "continue"}
    route: dict[str, Any] = contract.route_for_failure(failure_class)
    return route


def run_with_retry(fn: Callable[[int], tuple[int, dict[str, Any]]], *,
                   classify: Callable[[int, dict[str, Any]], str | None] | None = None,
                   sleep: Callable[[float], object] = time.sleep,
                   graph: PhaseGraph | None = None,
                   node: str | None = None) -> tuple[int, dict[str, Any], int]:
    """Call fn(attempt) -> (exit_code, payload); retry transient failures only.

    Returns (exit_code, payload, attempts) with attempts 1-based. The retry is
    bounded by core_contract's max_attempts and the backoff is bounded by
    BACKOFF_SECONDS; a deterministic, blocked_on_human or config failure is
    never retried.

    With a ``phase_graph.PhaseGraph`` and ``node``, every attempt is a
    recorded transition and every failure a hold, so the attempt count is
    folded from history and survives a restart. A spent budget returns
    EXIT_FINDINGS without calling ``fn``; the caller reproposes the node to
    start a new cycle.
    """
    contract = _contract()
    classify = classify or classify_worker_failure
    attempts = 0
    if graph is not None:
        attempts = graph.node(cast(str, node)).attempts()
        limit = contract.route_for_failure("transient")["max_attempts"]
        if attempts >= limit:
            return (EXIT_FINDINGS,
                    {"error": "retry budget spent: %d recorded attempts" % attempts},
                    attempts)
    while True:
        attempts = attempts + 1 if graph is None else graph.begin_attempt(cast(str, node))
        code, payload = fn(attempts)
        if code == 0:
            return code, payload, attempts
        failure_class = classify(code, payload)
        if graph is not None:
            graph.hold(cast(str, node), "attempt %d: exit %d (%s)" % (attempts, code, failure_class),
                       kind="attempt_failed")
        if failure_class is None:
            return code, payload, attempts
        route = contract.route_for_failure(failure_class)
        if route["route"] != "retry" or attempts >= route["max_attempts"]:
            return code, payload, attempts
        sleep(BACKOFF_SECONDS[min(attempts - 1, len(BACKOFF_SECONDS) - 1)])


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _print(payload: object) -> None:
    print(json.dumps(payload, sort_keys=True, indent=2))


def _write_fixture(root: Path) -> None:
    reg = root / "omp-plugin" / "registry"
    reg.mkdir(parents=True, exist_ok=True)
    (reg / "tools.json").write_text(
        json.dumps({"tools": [{"name": "alpha"}, {"name": "beta"}]}),
        encoding="utf-8")
    (reg / "superpowers.json").write_text(
        json.dumps({"schema_version": 1, "enabled": True, "pack": "superpowers",
                    "precedence": ["p"], "excluded": {},
                    "skills": {"tdd": {"audience": "worker",
                                       "iron_law": "LAW",
                                       "directives": ["d"]}},
                    "always": [], "attach": {},
                    "flow": [{"step": "s", "tool": "alpha", "skills": ["tdd"]}]}),
        encoding="utf-8")
    skill = root / "superpowers" / "skills" / "tdd"
    skill.mkdir(parents=True, exist_ok=True)
    (skill / "SKILL.md").write_text(
        "---\nname: tdd\ndescription: Use when testing\n---\nLAW\n",
        encoding="utf-8")
    pb = root / "plugins/pstack/skills/poteto-mode/playbooks"
    pb.mkdir(parents=True, exist_ok=True)
    (pb / "x.md").write_text("# Workbook\n\n1. step\n", encoding="utf-8")
    manifest = {"schema_version": 1, "max_depth": 2, "entries": [{
        "id": "alpha", "subcommand": "alpha", "invocation_point": "post-plan",
        "purpose": "do the thing", "precedence": 10,
        "skills": ["superpowers:tdd"],
        "workbook": "plugins/pstack/skills/poteto-mode/playbooks/x.md",
        "expected_output": ["name", "iron_law"], "failure_policy": "fail_run",
        "verification_participating": False, "requires": ["goal"],
        "chain": []}]}
    (reg / "skill-chains.json").write_text(json.dumps(manifest), encoding="utf-8")


def _self_test() -> int:
    failures: list[str] = []

    def expect(label: str, ok: bool) -> None:
        print(("PASS " if ok else "FAIL ") + label)
        if not ok:
            failures.append(label)

    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        _write_fixture(root)
        code, payload = dispatch_point(root, "post-plan", goal="g", phase=83)
        expect("post-plan invokes the chosen entry",
               code == EXIT_OK and payload["status"] == "ok"
               and payload["attachments"][0]["status"] == "invoked"
               and payload["attachments"][0]["skills"] == ["tdd"])
        code, payload = dispatch_point(root, "pre-discuss", goal="g", phase=83)
        expect("empty point is not_attached, never an error",
               code == EXIT_OK and payload["status"] == "not_attached")
        code, report = dispatch_phase(root, goal="g", phase=83)
        expect("phase dispatch runs all four points in order",
               [point["point"] for point in report["points"]]
               == list(PHASE_POINTS))
        expect("one worker per phase step",
               all(item["workers"] == 1 for item in step_report()))
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        code, payload = dispatch_point(root, "post-plan", goal="g", phase=83)
        expect("no manifest is no_manifest exit 0",
               code == EXIT_OK and payload["status"] == "no_manifest")
    calls = {"n": 0}

    def flaky(attempt: int) -> tuple[int, dict[str, Any]]:
        calls["n"] += 1
        if calls["n"] < 3:
            return 3, {"failure_class": "transient"}
        return 0, {"status": "ok"}

    code, payload, attempts = run_with_retry(flaky, sleep=lambda seconds: None)
    expect("transient retried up to max_attempts", code == 0 and attempts == 3)
    calls["n"] = 0

    def deterministic(attempt: int) -> tuple[int, dict[str, Any]]:
        calls["n"] += 1
        return 5, {"status": "verification_failed"}

    code, payload, attempts = run_with_retry(deterministic,
                                             sleep=lambda seconds: None)
    expect("deterministic is escalated, never retried",
           code == 5 and attempts == 1)
    expect("blocked_on_human routes to hitl",
           route_worker_failure(3, {"failure_class": "blocked_on_human"})["route"]
           == "hitl")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="phase_loop.py",
                                     description="Phase-loop attachment dispatch")
    parser.add_argument("--self-test", action="store_true")
    default_root = str(Path(__file__).resolve().parents[2])
    sub = parser.add_subparsers(dest="action")

    sub.add_parser("points")

    p_dispatch = sub.add_parser("dispatch")
    p_dispatch.add_argument("--point", required=True)
    p_dispatch.add_argument("--goal", default=None)
    p_dispatch.add_argument("--phase", type=int, default=None)
    p_dispatch.add_argument("--subcommand", default=None)
    p_dispatch.add_argument("--root", default=default_root)

    p_phase = sub.add_parser("dispatch-phase")
    p_phase.add_argument("--goal", default=None)
    p_phase.add_argument("--phase", type=int, default=None)
    p_phase.add_argument("--subcommand", default=None)
    p_phase.add_argument("--root", default=default_root)

    p_classify = sub.add_parser("classify")
    p_classify.add_argument("--exit", dest="exit_code", type=int, required=True)
    p_classify.add_argument("--failure-class", default=None)

    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.action:
        parser.print_help()
        return EXIT_USAGE
    try:
        if args.action == "points":
            _print({"schema_version": SCHEMA_VERSION,
                    "points": list(PHASE_POINTS), "steps": step_report()})
            return EXIT_OK
        if args.action == "dispatch":
            code, payload = dispatch_point(args.root, args.point, goal=args.goal,
                                           phase=args.phase,
                                           subcommand=args.subcommand)
            _print(payload)
            return code
        if args.action == "dispatch-phase":
            code, payload = dispatch_phase(args.root, goal=args.goal,
                                           phase=args.phase,
                                           subcommand=args.subcommand)
            _print(payload)
            return code
        contract = _contract()
        if (args.failure_class is not None
                and args.failure_class not in contract.FAILURE_CLASSES):
            raise PhaseLoopError(
                f"unknown failure class {args.failure_class!r}")
        try:
            outcome = contract.module_outcome("phase_loop", args.exit_code)
        except contract.ContractError:
            outcome = "unknown"
        payload = {"schema_version": SCHEMA_VERSION,
                   "exit_code": args.exit_code,
                   "outcome": outcome,
                   "failure_class": classify_worker_failure(
                       args.exit_code,
                       {"failure_class": args.failure_class}
                       if args.failure_class else None),
                   "route": route_worker_failure(
                       args.exit_code,
                       {"failure_class": args.failure_class}
                       if args.failure_class else None)}
        _print(payload)
        return EXIT_OK
    except (PhaseLoopError, ValueError) as exc:
        _print({"schema_version": SCHEMA_VERSION, "command": args.action,
                "status": "usage_error", "error": str(exc)})
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
