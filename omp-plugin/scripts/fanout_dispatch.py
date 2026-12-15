#!/usr/bin/env python3
"""Fan-out dispatch binding for /gsd-poteto Swarm workpools (v8 phase 36).

Binds an N-unit assignment to N recorded subcommand runs, each worker
brief carrying exactly ONE workbook's steps, and gates join-time
completion on per-unit evidenced verdicts. This is the mechanical
execution chain v7 left prose-only: selection (runner.select_tool) ->
record-before-work (runner.dispatch) -> workbook-bound worker brief ->
join verdict gate (runner.validate_verdict + transition).

It does NOT spawn workers: spawning stays with the orchestrator (the
Agent tool / subagent_runner). fanout-dispatch produces the kickoffs
and assignment briefs the orchestrator hands to workers, and verifies
their evidence at join.

Data shape
----------
assignment (input JSON)::

    {"goal": str,
     "units": [{"id": str, "task": str, "tool": str|null}]}

manifest (real dispatch output, under .gsd/fanout-dispatch/<id>/)::

    {"fanout_id", "goal", "registry_tools",
     "units": [{"id", "tool", "run_id", "workbook", "selection_mode",
                "status": "bound"|"parked", "reason",
                "kickoff", "assignment"}],
     "bound": int, "parked": int}

join results (input JSON)::

    {"fanout_id": str,
     "results": [{"id": str, "verdict": {leg, result, checks}}]}

Binding rules (per unit, in order; never guesses)
-------------------------------------------------
1. id matches ^[a-z0-9][a-z0-9_-]{0,40}$, task non-empty, ids unique.
2. tool given -> explicit selection (unknown name is a usage error);
   else autonomous selection on the task. Parked (material ambiguity)
   or fallback (no confident subcommand) -> unit parked, NO run record.
3. The selected tool must declare exactly ONE playbook leg under a
   playbooks/ directory that resolves under the repo -> else unit
   parked (a fan-out worker needs a steps workbook, not an artefact
   leg or the workbook-select routing doc).
4. Same-tool collision: the first unit wins the tool's active slot;
   a later unit selecting the same tool parks (intra-assignment), and
   runner.dispatch additionally refuses against any live non-terminal
   run of that tool from a prior fan-out (holder named).
5. A bound unit is recorded via runner.dispatch (record-before-work),
   then its assignment brief (workbook steps copied verbatim with
   source attribution) and kickoff (exact line-1 contract) are written.

Join
----
For each bound unit with a result: validate the verdict against the
tool's declared legs (runner.validate_verdict) BEFORE any transition;
a failing/evidence-free verdict is refused with the record untouched.
A clean verdict drives selected -> running -> verifying -> done. Units
without a result are reported no-result (run untouched).

Determinism / safety
--------------------
plan and dispatch --dry-run mutate nothing (no run records, no selection
log, no files) and are byte-identical on re-run (no clock, no uuid).
Real dispatch mints one fanout_id, creates the fanout dir with O_EXCL
(never overwrites), writes files atomically. Assignment/task text is
DATA: never executed, never interpolated into a shell command; all
paths confined under repo/.gsd/fanout-dispatch/. No .planning/ writes;
run records are written only by runner.dispatch (the single writer).
Standard library only.

Usage
-----
    fanout_dispatch.py [--repo ROOT] plan     --assignment FILE [--registry PATH]
    fanout_dispatch.py [--repo ROOT] dispatch --assignment FILE [--registry PATH] [--dry-run]
    fanout_dispatch.py [--repo ROOT] join     --fanout ID --results FILE [--registry PATH]
    fanout_dispatch.py --self-test

Exit codes: plan 0 all bound / 1 any parked / 2 usage; dispatch 0 all
bound / 1 any parked / 2 usage / 3 refused (fanout dir exists); join
0 all done / 1 any refused or no-result / 2 usage. --self-test 0 pass /
1 fail. Errors go to stderr as JSON; results to stdout as JSON.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

KICKOFF_LINE1 = (
    "Read your Omp worker brief (assignment + ROLE/directives) "
    "before anything else."
)
UNIT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
FANOUT_ID_RE = re.compile(r"^fanout-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$")
STATE_ROOT = ".gsd"
FANOUT_SUBDIR = "fanout-dispatch"
WORKER_BRIEF = "omp-plugin/skills/gsd-poteto/worker-omp.md"
DEFAULT_REGISTRY = Path(__file__).resolve().parent.parent / "registry" / "tools.json"


class FanoutError(Exception):
    """A usage-class violation (exit 2)."""


def _load_sibling(name: str):
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"fanout_{name}", path)
    if spec is None or spec.loader is None:
        raise FanoutError(f"sibling module {name}.py not loadable from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load_sibling("runner")
tool_registry = _load_sibling("tool_registry")


def _now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _mint_fanout_id() -> str:
    return f"fanout-{_now_stamp()}-{uuid.uuid4().hex[:8]}"


def load_registry(path) -> dict:
    try:
        return tool_registry.load_registry(Path(path))
    except (OSError, ValueError) as exc:
        raise FanoutError(f"registry unreadable: {exc}") from exc


def validate_assignment(data) -> tuple[str, list[dict]]:
    if not isinstance(data, dict):
        raise FanoutError("assignment must be a JSON object")
    goal = data.get("goal")
    if not isinstance(goal, str) or not goal.strip():
        raise FanoutError("assignment.goal must be a non-empty string")
    units = data.get("units")
    if not isinstance(units, list) or not units:
        raise FanoutError("assignment.units must be a non-empty list")
    seen: set[str] = set()
    clean: list[dict] = []
    for i, unit in enumerate(units):
        if not isinstance(unit, dict):
            raise FanoutError(f"unit {i} must be an object")
        uid = unit.get("id")
        if not isinstance(uid, str) or not UNIT_ID_RE.match(uid):
            raise FanoutError(
                f"unit {i} id must match {UNIT_ID_RE.pattern}; got {uid!r}")
        if uid in seen:
            raise FanoutError(f"duplicate unit id {uid!r}")
        seen.add(uid)
        task = unit.get("task")
        if not isinstance(task, str) or not task.strip():
            raise FanoutError(f"unit {uid} task must be a non-empty string")
        tool = unit.get("tool")
        if tool is not None and (not isinstance(tool, str)
                                 or not UNIT_ID_RE.match(tool)):
            raise FanoutError(f"unit {uid} tool must be a registry name or null")
        clean.append({"id": uid, "task": task, "tool": tool})
    return goal, clean


def _parked(uid: str, reason: str) -> dict:
    return {"id": uid, "status": "parked", "tool": None, "run_id": None,
            "workbook": None, "selection_mode": None, "reason": reason,
            "kickoff": None, "assignment": None}


def resolve_binding(repo: Path, registry: dict, unit: dict,
                    by_name: dict) -> dict:
    """Pure selection + workbook resolution for one unit (no writes)."""
    uid, task, explicit = unit["id"], unit["task"], unit["tool"]
    if explicit is not None and explicit not in by_name:
        raise FanoutError(f"unknown tool {explicit!r} for unit {uid!r}")
    selection = runner.select_tool(registry, task, explicit)
    mode = selection["mode"]
    if mode == "parked":
        candidates = ", ".join(
            c["tool"] for c in selection.get("candidates", []))
        return _parked(uid, f"ambiguous-selection: {candidates}")
    if mode == "fallback":
        return _parked(uid, "no confident subcommand (router fallback)")
    tool = by_name[selection["tool"]]
    playbooks = (tool.get("verification") or {}).get("playbooks") or []
    if len(playbooks) != 1 or "/playbooks/" not in playbooks[0]:
        return _parked(
            uid, f"tool {tool['name']} has no single steps-playbook leg")
    workbook = playbooks[0]
    if not (repo / workbook).is_file():
        return _parked(uid, f"workbook leg {workbook} does not resolve")
    return {"id": uid, "status": "bound", "tool": tool["name"],
            "run_id": None, "workbook": workbook, "selection_mode": mode,
            "reason": selection["rationale"], "kickoff": None,
            "assignment": None}


def _render_assignment(unit: dict, binding: dict, goal: str,
                       playbook_text: str) -> str:
    return (
        f"# Unit {unit['id']} — subcommand {binding['tool']}\n\n"
        f"Worker brief: {WORKER_BRIEF}\n"
        f"Run record: {binding['run_id']} "
        f"(.gsd/{binding['tool']}/runs/{binding['run_id']}.json)\n"
        f"Workbook: {binding['workbook']}\n\n"
        f"## Workbook steps (verbatim source: {binding['workbook']})\n\n"
        f"{playbook_text}\n\n"
        f"## Goal\n\n{goal}\n\n"
        f"## Task\n\n{unit['task']}\n\n"
        "## Bar\n\n"
        "No bar stated: the change must be no worse than its base and "
        "pass its own tests. The kickoff bar is the whole bar.\n"
    )


def _render_kickoff(unit: dict, goal: str, assignment_rel: str) -> str:
    return (
        f"{KICKOFF_LINE1}\n\n"
        f"Goal: {goal}\n"
        f"Task: {unit['task']}\n"
        f"Assignment: {assignment_rel}\n"
    )


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _fanout_dir(repo: Path, fanout_id: str) -> Path:
    return repo / STATE_ROOT / FANOUT_SUBDIR / fanout_id


def plan(repo: Path, registry: dict, assignment: dict) -> tuple[int, dict]:
    """Pure binding plan: zero writes, deterministic."""
    goal, units = validate_assignment(assignment)
    by_name = tool_registry.tools_by_name(registry)
    claimed: dict[str, str] = {}
    out_units: list[dict] = []
    for unit in units:
        binding = resolve_binding(repo, registry, unit, by_name)
        if binding["status"] == "bound":
            tool = binding["tool"]
            if tool in claimed:
                binding = _parked(
                    unit["id"],
                    f"same-tool collision with unit {claimed[tool]} "
                    f"({tool})")
            else:
                claimed[tool] = unit["id"]
        out_units.append(binding)
    bound = sum(1 for u in out_units if u["status"] == "bound")
    payload = {"goal": goal, "registry_tools": len(registry["tools"]),
               "units": out_units, "bound": bound,
               "parked": len(out_units) - bound, "would_persist": False}
    return (0 if bound == len(out_units) else 1), payload


def dispatch(repo: Path, registry: dict, assignment: dict,
             dry_run: bool = False) -> tuple[int, dict]:
    goal, units = validate_assignment(assignment)
    by_name = tool_registry.tools_by_name(registry)
    # Pre-validate ALL explicit tool names before any side effect: an
    # unknown name in a later unit must not leave earlier units recorded
    # or a fanout dir without a manifest (usage errors are atomic).
    for unit in units:
        if unit["tool"] is not None and unit["tool"] not in by_name:
            raise FanoutError(
                f"unknown tool {unit['tool']!r} for unit {unit['id']!r}")
    fanout_id = None if dry_run else _mint_fanout_id()
    claimed: dict[str, str] = {}
    out_units: list[dict] = []
    fdir = _fanout_dir(repo, fanout_id) if fanout_id else None
    if fdir is not None:
        fdir.parent.mkdir(parents=True, exist_ok=True)
        try:
            fdir.mkdir(exist_ok=False)
        except FileExistsError:
            return 3, {"error": f"fanout dir already exists: {fdir}"}
    for unit in units:
        binding = resolve_binding(repo, registry, unit, by_name)
        if binding["status"] == "parked":
            out_units.append(binding)
            continue
        tool = binding["tool"]
        if tool in claimed:
            out_units.append(_parked(
                unit["id"],
                f"same-tool collision with unit {claimed[tool]} ({tool})"))
            continue
        if dry_run:
            holders = runner._lock_holders(repo, {tool})
            if holders:
                out_units.append(_parked(
                    unit["id"],
                    f"same-tool live holder {holders[0]['run_id']} ({tool})"))
                continue
            claimed[tool] = unit["id"]
            out_units.append(binding)
            continue
        code, out = runner.dispatch(
            repo, registry, prompt=unit["task"], explicit=unit["tool"])
        if code == runner.EXIT_BLOCKED:
            refusal = out.get("refusal") or {}
            holder = refusal.get("existing_run_id") or "live holder"
            out_units.append(_parked(
                unit["id"],
                f"same-tool live holder {holder} ({tool})"))
            continue
        run_id = out["work_order"]["run_id"]
        binding["run_id"] = run_id
        binding["selection_mode"] = out["selection"]["mode"]
        claimed[tool] = unit["id"]
        playbook_text = (repo / binding["workbook"]).read_text(
            encoding="utf-8")
        assignment_rel = (
            f"{STATE_ROOT}/{FANOUT_SUBDIR}/{fanout_id}/"
            f"unit-{unit['id']}.assignment.md")
        kickoff_rel = (
            f"{STATE_ROOT}/{FANOUT_SUBDIR}/{fanout_id}/"
            f"unit-{unit['id']}.kickoff.txt")
        _atomic_write(fdir / f"unit-{unit['id']}.assignment.md",
                      _render_assignment(unit, binding, goal, playbook_text))
        _atomic_write(fdir / f"unit-{unit['id']}.kickoff.txt",
                      _render_kickoff(unit, goal, assignment_rel))
        binding["assignment"] = assignment_rel
        binding["kickoff"] = kickoff_rel
        out_units.append(binding)
    bound = sum(1 for u in out_units if u["status"] == "bound")
    payload = {"fanout_id": fanout_id, "goal": goal,
               "registry_tools": len(registry["tools"]), "units": out_units,
               "bound": bound, "parked": len(out_units) - bound,
               "would_persist": dry_run}
    if not dry_run:
        _atomic_write(fdir / "manifest.json",
                      json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return (0 if bound == len(out_units) else 1), payload


def _verdict_is_trivial(verdict: dict, tool: dict) -> bool:
    """True when a verdict's evidence is solely the pre-existing declared
    leg(s) themselves. The playbook/artefact legs ship with the repo and
    always exist, so citing them as evidence self-certifies completion
    with zero new work product. A meaningful verdict cites a command that
    ran (exit 0) or a produced artefact distinct from the declared legs.
    """
    verification = tool.get("verification") or {}
    legs = set(verification.get("playbooks") or [])
    legs |= set(verification.get("artefacts") or [])
    for check in verdict.get("checks") or []:
        evidence = check.get("evidence") or {}
        if "command" in evidence and evidence.get("exit_code") == 0:
            return False
        artefact = evidence.get("artefact")
        if artefact and artefact not in legs:
            return False
    return True


def join(repo: Path, registry: dict, fanout_id: str,
         results: dict) -> tuple[int, dict]:
    if not isinstance(fanout_id, str) or not FANOUT_ID_RE.match(fanout_id):
        raise FanoutError(f"invalid fanout id {fanout_id!r}")
    fdir = _fanout_dir(repo, fanout_id)
    manifest_path = fdir / "manifest.json"
    if not manifest_path.is_file():
        raise FanoutError(f"no manifest for {fanout_id}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(results, dict) or results.get("fanout_id") != fanout_id:
        raise FanoutError("results.fanout_id does not match")
    by_id = {}
    for item in results.get("results") or []:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            by_id[item["id"]] = item.get("verdict")
    by_name = tool_registry.tools_by_name(registry)
    out_units: list[dict] = []
    done = refused = no_result = 0
    for unit in manifest["units"]:
        if unit["status"] != "bound":
            continue
        uid, run_id = unit["id"], unit["run_id"]
        if uid not in by_id:
            out_units.append({"id": uid, "run_id": run_id,
                              "status": "no-result",
                              "reason": "no verdict supplied for this unit"})
            no_result += 1
            continue
        verdict = by_id[uid]
        record, _ = runner.find_run(repo, run_id)
        tool = by_name[record["tool"]]
        errors = runner.validate_verdict(repo, tool, verdict)
        if errors:
            out_units.append({"id": uid, "run_id": run_id,
                              "status": "refused",
                              "reason": "; ".join(errors)})
            refused += 1
            continue
        if _verdict_is_trivial(verdict, tool):
            out_units.append({"id": uid, "run_id": run_id,
                              "status": "refused",
                              "reason": "trivial evidence: verdict cites only "
                              "the pre-existing declared leg itself; provide "
                              "work-product evidence (a produced artefact or "
                              "a command exit 0)"})
            refused += 1
            continue
        try:
            for state in ("running", "verifying"):
                if record["status"] != state:
                    runner.transition(repo, registry, run_id, state)
                    record, _ = runner.find_run(repo, run_id)
            runner.transition(repo, registry, run_id, "done", verdict=verdict)
            out_units.append({"id": uid, "run_id": run_id, "status": "done",
                              "reason": "verdict passed; run completed"})
            done += 1
        except runner.GateRefused as exc:
            out_units.append({"id": uid, "run_id": run_id,
                              "status": "refused", "reason": str(exc)})
            refused += 1
    payload = {"fanout_id": fanout_id, "units": out_units, "done": done,
               "refused": refused, "no_result": no_result}
    return (0 if refused == 0 and no_result == 0 else 1), payload


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

def _fixture_registry() -> dict:
    def tool(name, playbook):
        return {
            "name": name, "kind": "task", "suite_entry": None,
            "workflow": f"{name} workflow", "subagent": "single worker",
            "skills": [], "cues": [[rf"\b{name.replace('-', ' ')}\b", 5]],
            "verification": {
                "playbooks": [playbook] if playbook else [],
                "artefacts": [], "done_check": f"{name} done", "ww_task": None},
            "termination": f"{name} terminates", "failure": f"{name} parks",
            "coverage": "covered",
            "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md"},
            "state_dir": f".gsd/{name}",
        }
    return {"registry_version": 1, "tools": [
        tool("alpha-fix", "plugins/pstack/skills/poteto-mode/playbooks/bug-fix.md"),
        tool("beta-build", "plugins/pstack/skills/poteto-mode/playbooks/feature.md"),
        tool("gamma-watch", "plugins/pstack/skills/poteto-mode/playbooks/babysit.md"),
        tool("no-leg", None),
        tool("workbook-select", "omp-plugin/docs/workbook-routing.md"),
    ]}


def self_test() -> int:
    failures: list[str] = []

    def expect(cond, label):
        print(f"{'PASS' if cond else 'FAIL'}: {label}")
        if not cond:
            failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        for wb in ("bug-fix", "feature", "babysit"):
            p = repo / "plugins/pstack/skills/poteto-mode/playbooks" / f"{wb}.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"### {wb}\n\n1. Do the {wb} step.\n", encoding="utf-8")
        registry = _fixture_registry()
        assignment = {"goal": "ship the thing", "units": [
            {"id": "u1", "task": "alpha fix the crash", "tool": None},
            {"id": "u2", "task": "beta build the feature", "tool": None},
            {"id": "u3", "task": "gamma watch the pr", "tool": None},
        ]}
        code, plan_out = plan(repo, registry, assignment)
        expect(code == 0 and plan_out["bound"] == 3, "plan: 3 bound")
        expect(plan_out["would_persist"] is False, "plan: would_persist false")
        expect(not (repo / ".gsd").exists(), "plan: zero writes")

        code, dry = dispatch(repo, registry, assignment, dry_run=True)
        expect(code == 0 and dry["bound"] == 3, "dry-run: 3 bound")
        expect(not (repo / ".gsd").exists(), "dry-run: zero writes")
        _, dry2 = dispatch(repo, registry, assignment, dry_run=True)
        expect(json.dumps(dry, sort_keys=True) == json.dumps(dry2, sort_keys=True),
               "dry-run: byte-identical re-run")

        code, real = dispatch(repo, registry, assignment)
        expect(code == 0 and real["bound"] == 3, "dispatch: 3 bound")
        fid = real["fanout_id"]
        fdir = _fanout_dir(repo, fid)
        expect((fdir / "manifest.json").is_file(), "dispatch: manifest written")
        records = list((repo / ".gsd").glob("*/runs/*.json"))
        expect(len(records) == 3, "dispatch: 3 run records")
        kickoff = (fdir / "unit-u1.kickoff.txt").read_text(encoding="utf-8")
        expect(kickoff.splitlines()[0] == KICKOFF_LINE1, "kickoff: exact line 1")
        assign = (fdir / "unit-u1.assignment.md").read_text(encoding="utf-8")
        expect("1. Do the bug-fix step." in assign, "assignment: verbatim steps")
        expect("verbatim source:" in assign, "assignment: source attribution")

        # join with evidenced pass verdicts: evidence is the produced
        # assignment brief (work product), NOT the pre-existing playbook leg.
        results = {"fanout_id": fid, "results": [
            {"id": u["id"], "verdict": {
                "leg": u["workbook"], "result": "pass",
                "checks": [{"name": "brief", "evidence": {"artefact": u["assignment"]}}]}}
            for u in real["units"]]}
        code, join_out = join(repo, registry, fid, results)
        expect(code == 0 and join_out["done"] == 3, "join: 3 done")

        # F-2: a verdict citing only the pre-existing leg is refused
        # (self-certification with zero work product), record untouched.
        code3, real3 = dispatch(repo, registry, {"goal": "g", "units": [
            {"id": "t1", "task": "alpha fix trivial", "tool": None}]})
        fid3 = real3["fanout_id"]
        u3 = real3["units"][0]
        trivial = {"fanout_id": fid3, "results": [{"id": "t1", "verdict": {
            "leg": u3["workbook"], "result": "pass",
            "checks": [{"name": "steps", "evidence": {"artefact": u3["workbook"]}}]}}]}
        code, jout3 = join(repo, registry, fid3, trivial)
        expect(code == 1 and jout3["refused"] == 1, "join: trivial leg-only evidence refused")
        rec3, _ = runner.find_run(repo, u3["run_id"])
        expect(rec3["status"] == "selected", "join: trivial refusal record untouched")

        # F-1: an unknown explicit tool in a LATER unit is a usage error
        # before any side effect — no fanout dir, no run records.
        before = sorted(str(p) for p in repo.rglob("*"))
        try:
            dispatch(repo, registry, {"goal": "g", "units": [
                {"id": "ok1", "task": "alpha fix ok", "tool": None},
                {"id": "bad1", "task": "anything", "tool": "no-such-tool"}]})
            expect(False, "F-1: unknown later tool refused")
        except FanoutError:
            expect(True, "F-1: unknown later tool refused")
        expect(sorted(str(p) for p in repo.rglob("*")) == before,
               "F-1: no side effects before pre-validation")

        # failing verdict refused, record untouched (beta-build: its earlier
        # record is done, so the slot is free; alpha-fix is held by t1 above)
        code2, real2 = dispatch(repo, registry, {"goal": "g", "units": [
            {"id": "v1", "task": "beta build again", "tool": None}]})
        fid2 = real2["fanout_id"]
        run_id2 = real2["units"][0]["run_id"]
        bad = {"fanout_id": fid2, "results": [{"id": "v1", "verdict": {
            "leg": real2["units"][0]["workbook"], "result": "fail",
            "checks": [{"name": "x", "evidence": {"artefact": "nope"}}]}}]}
        code, jout = join(repo, registry, fid2, bad)
        expect(code == 1 and jout["refused"] == 1, "join: failing verdict refused")
        rec, _ = runner.find_run(repo, run_id2)
        expect(rec["status"] == "selected", "join: refused record untouched")

        # parked: no-leg tool, fallback, same-tool collision
        park_assign = {"goal": "g", "units": [
            {"id": "p1", "task": "no leg work", "tool": "no-leg"},
            {"id": "p2", "task": "frobnicate", "tool": None},
            {"id": "p3", "task": "alpha fix one", "tool": None},
            {"id": "p4", "task": "alpha fix two", "tool": None},
        ]}
        code, pout = plan(repo, registry, park_assign)
        expect(code == 1 and pout["parked"] == 3 and pout["bound"] == 1,
               "plan: 3 parked, 1 bound")
        expect("no single steps-playbook" in pout["units"][0]["reason"],
               "parked: no-leg reason")
        expect("fallback" in pout["units"][1]["reason"], "parked: fallback reason")
        expect("same-tool" in pout["units"][3]["reason"], "parked: same-tool reason")

        # usage errors
        for bad_assign in ({"goal": "", "units": []},
                           {"goal": "g", "units": [{"id": "BAD", "task": "t"}]},
                           {"goal": "g", "units": [{"id": "a", "task": "t"},
                                                    {"id": "a", "task": "t"}]}):
            try:
                plan(repo, registry, bad_assign)
                expect(False, "usage: bad assignment refused")
            except FanoutError:
                expect(True, "usage: bad assignment refused")
        try:
            plan(repo, registry, {"goal": "g", "units": [
                {"id": "x", "task": "t", "tool": "no-such"}]})
            expect(False, "usage: unknown tool refused")
        except FanoutError:
            expect(True, "usage: unknown tool refused")
    return 1 if failures else 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _error(message: str) -> None:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Fan-out dispatch binding: N units -> N recorded "
        "subcommand runs -> N workbook-bound worker briefs; join gates "
        "completion on per-unit evidence.",
        epilog="Exit codes: plan/dispatch 0 all bound, 1 any parked, "
        "2 usage, 3 refused (dispatch: fanout dir exists); join 0 all "
        "done, 1 any refused/no-result, 2 usage. --self-test 0/1.")
    parser.add_argument("--repo", default=".", help="repo root")
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY))
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_plan = sub.add_parser("plan", help="pure binding plan (zero writes)")
    p_plan.add_argument("--assignment", required=True)
    p_disp = sub.add_parser("dispatch", help="bind + record runs + write briefs")
    p_disp.add_argument("--assignment", required=True)
    p_disp.add_argument("--dry-run", action="store_true")
    p_join = sub.add_parser("join", help="verify per-unit evidence, complete runs")
    p_join.add_argument("--fanout", required=True)
    p_join.add_argument("--results", required=True)
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if not args.command:
        parser.error("a subcommand (plan/dispatch/join) or --self-test is required")
    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        _error(f"repo is not a directory: {args.repo}")
        return 2
    try:
        registry = load_registry(args.registry)
        if args.command in ("plan", "dispatch"):
            assignment = json.loads(Path(args.assignment).read_text(encoding="utf-8"))
            if args.command == "plan":
                code, payload = plan(repo, registry, assignment)
            else:
                code, payload = dispatch(repo, registry, assignment,
                                         dry_run=args.dry_run)
        else:
            results = json.loads(Path(args.results).read_text(encoding="utf-8"))
            code, payload = join(repo, registry, args.fanout, results)
    except FanoutError as exc:
        _error(str(exc))
        return 2
    except (OSError, ValueError) as exc:
        _error(f"I/O or JSON error: {exc}")
        return 2
    except runner.RunnerError as exc:
        _error(str(exc))
        return 2
    print(json.dumps(payload, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
