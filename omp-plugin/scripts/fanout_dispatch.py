#!/usr/bin/env python3
"""Fan-out dispatch binding for /gsd-poteto Swarm workpools (v8 phase 36,
multi-workbook units v10 phase 44).

Binds an N-unit assignment to N recorded subcommand runs, each worker
brief carrying exactly ONE workbook's steps, and gates join-time
completion on per-unit evidenced verdicts. This is the mechanical
execution chain v7 left prose-only: selection (runner.select_tool) ->
record-before-work (runner.dispatch) -> workbook-bound worker brief ->
join verdict gate (runner.validate_verdict + transition).

A unit binds one subcommand; the subcommand declares K >= 1 steps
workbooks (its ordered ``verification.playbooks``). The unit still gets
ONE recorded run and ONE verdict, and K assignment briefs, one workbook
verbatim per brief, run in order by the unit's worker. A single-workbook
unit (K == 1) is byte-identical to the v8 behaviour.

It does NOT spawn workers: spawning stays with the orchestrator (the
Agent tool / subagent_runner). fanout-dispatch produces the kickoffs
and assignment briefs the orchestrator hands to workers, and verifies
their evidence at join.

Data shape
----------
assignment (input JSON)::

    {"goal": str,
     "units": [{"id": str, "task": str, "tool": str|null,
                "verify": str|[str]|null}]}

``verify`` is the ORCHESTRATOR-supplied verification predicate for the
unit's task (a command join re-executes at join time). For a unit with
K > 1 workbooks it is a list of exactly K commands, one per workbook in
workbook order. It is trusted because the orchestrator authors the
assignment; it is stored in the dispatcher-created manifest and is never
taken from the verdict author.

manifest (real dispatch output, under .gsd/fanout-dispatch/<id>/)::

    {"fanout_id", "goal", "registry_tools",
     "units": [{"id", "tool", "run_id", "workbook", "workbooks",
                "selection_mode", "status": "bound"|"parked", "reason",
                "kickoff", "assignment", "assignments", "verify"}],
     "bound": int, "parked": int}

``workbooks`` / ``assignments`` are the ordered lists (always present on
bound units); the singular ``workbook`` / ``assignment`` are set only
when K == 1 (null otherwise). Historical manifests carry only the
singular keys; ``unit_workbooks`` reads both.

join results (input JSON)::

    {"fanout_id": str,
     "results": [{"id": str, "verdict": {leg, result, checks}}]}

Binding rules (per unit, in order; never guesses)
-------------------------------------------------
1. id matches ^[a-z0-9][a-z0-9_-]{0,40}$, task non-empty, ids unique.
2. tool given -> explicit selection (unknown name is a usage error);
   else autonomous selection on the task. Parked (material ambiguity)
   or fallback (no confident subcommand) -> unit parked, NO run record.
3. The selected tool must declare one or more playbook legs, every one
   under a playbooks/ directory and resolving under the repo -> else
   unit parked (a fan-out worker needs steps workbooks, not an artefact
   leg or the workbook-select routing doc). With K > 1 a non-null
   ``verify`` must be a list of exactly K commands, else the unit parks.
4. Same-tool collision: the first unit wins the tool's active slot;
   a later unit selecting the same tool parks (intra-assignment), and
   runner.dispatch additionally refuses against any live non-terminal
   run of that tool from a prior fan-out (holder named).
5. A bound unit is recorded via runner.dispatch (record-before-work),
   then one assignment brief per workbook (steps copied verbatim with
   source attribution) and one kickoff (exact line-1 contract) are written.

Join
----
For each bound unit with a result: validate the verdict against the
tool's declared legs (runner.validate_verdict) BEFORE any transition,
then VERIFY the work by re-executing EVERY one of the unit's
ORCHESTRATOR-supplied ``verify`` predicates (from the manifest, only
when they match the digest dispatch stored in the run record; in
workbook order, no short-circuit) to exit 0. Join NEVER
executes the verdict author's command — the verdict author is the
untrusted self-certifier, so executing its input would convert forgery
into arbitrary shell execution in the orchestrator context. A unit
without orchestrator predicates, or any of whose predicates re-executes
non-zero, is refused with the record untouched (a multi-workbook result
lists each workbook's outcome under ``steps``); join events for K > 1 carry
``workbooks`` and post-verification ``steps`` [{workbook, ok}]; the verdict's checks
evidence is an attestation, not an execution source. A clean verdict
drives selected -> running -> verifying -> done. Units without a result
are reported no-result (run untouched).

A run record with neither the predicate digest nor the unit binding
(dispatched before predicate binding) is refused unless join is given
``--accept-unverified`` (off by default), which runs that unit's manifest
predicate unauthenticated and warns on stderr per accepted unit. A digest or
binding that is present but does not match is refused either way.

Determinism / safety
--------------------
plan and dispatch --dry-run mutate nothing (no run records, no selection
log, no files) and are byte-identical on re-run (no clock, no uuid).
Real dispatch mints one fanout_id, creates the fanout dir with O_EXCL
(never overwrites), writes files atomically. The manifest is rewritten
after every recorded unit, and a dispatch that raises moves the runs it
recorded to ``failed`` and marks the manifest ``aborted`` (join refuses
it). Assignment/task text is DATA: never executed,
never interpolated into a shell command; all paths confined under
repo/.gsd/fanout-dispatch/. The only commands join executes are the
orchestrator-supplied ``verify`` predicates (trusted author), each in its
own process group (timed out after COMMAND_TIMEOUT_S; the group is killed
while the leader is still unreaped — cleanup, not a sandbox), output
discarded. No
.planning/ writes; run records are created by runner.dispatch, and
dispatch adds only the predicate digest to them. Standard library only.

Usage
-----
    fanout_dispatch.py [--repo ROOT] plan     --assignment FILE [--registry PATH]
    fanout_dispatch.py [--repo ROOT] dispatch --assignment FILE [--registry PATH] [--dry-run]
    fanout_dispatch.py [--repo ROOT] join     --fanout ID --results FILE [--registry PATH]
                                              [--accept-unverified]
    fanout_dispatch.py --self-test

Exit codes: plan 0 all bound / 1 any parked / 2 usage; dispatch 0 all
bound / 1 any parked / 2 usage / 3 refused (fanout dir exists); join
0 all done / 1 any refused or no-result / 2 usage. --self-test 0 pass /
1 fail. Errors go to stderr as JSON; results to stdout as JSON.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, cast

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

KICKOFF_LINE1 = "Read your Omp worker brief (assignment + ROLE/directives) before anything else."
UNIT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
FANOUT_ID_RE = re.compile(r"^fanout-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$")
STATE_ROOT = ".gsd"
FANOUT_SUBDIR = "fanout-dispatch"
WORKER_BRIEF = "omp-plugin/skills/gsd-poteto/worker-omp.md"
DEFAULT_REGISTRY = Path(__file__).resolve().parent.parent / "registry" / "tools.json"
# Join re-executes command evidence to verify it (prove-it-works); bound
# each re-execution so a hung verification command cannot stall the join.
COMMAND_TIMEOUT_S = 120
# Bound on reaping a predicate after SIGKILL.
KILL_WAIT_S = 10
# Run-record field holding the digest of the unit's ``verify`` at dispatch.
VERIFY_DIGEST_KEY = "fanout_verify_sha256"
# Run-record field naming the [fanout_id, unit_id] the run was dispatched for.
FANOUT_UNIT_KEY = "fanout_unit"
# Forward-only path from each live run state to ``verifying`` (join never
# regresses a state, so the audit trail carries no spurious transitions).
_PATH_TO_VERIFYING = {
    "selected": ("running", "verifying"),
    "parked-hitl": ("running", "verifying"),
    "running": ("verifying",),
    "verifying": (),
}


class FanoutError(Exception):
    """A usage-class violation (exit 2)."""


def _load_sibling(name: str) -> ModuleType:
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"fanout_{name}", path)
    if spec is None or spec.loader is None:
        raise FanoutError(f"sibling module {name}.py not loadable from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import runner
    import skill_chains
    import superpowers_overlay as superpowers
    import tool_registry
else:
    runner = _load_sibling("runner")
    tool_registry = _load_sibling("tool_registry")
    superpowers = _load_sibling("superpowers_overlay")
    skill_chains = _load_sibling("skill_chains")

_emit_module: ModuleType | None = None


def _emit(repo: Path, fanout_id: str, type_: str, **fields: object) -> bool:
    """Append one event to the fan-out's log; failure-isolated.

    Any failure (sibling not loadable, unwritable log, ...) returns False and
    never reaches the caller: emission cannot change a dispatch/join result.
    """
    global _emit_module
    try:
        if _emit_module is None:
            _emit_module = _load_sibling("dispatch_events")
        return bool(_emit_module.emit(repo, fanout_id, type_, **fields))
    except Exception:
        return False


def _now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _mint_fanout_id() -> str:
    return f"fanout-{_now_stamp()}-{uuid.uuid4().hex[:8]}"


def load_registry(path: str | Path) -> dict[str, Any]:
    try:
        return tool_registry.load_registry(Path(path))
    except (OSError, ValueError) as exc:
        raise FanoutError(f"registry unreadable: {exc}") from exc


def validate_assignment(data: object) -> tuple[str, list[dict[str, Any]]]:
    if not isinstance(data, dict):
        raise FanoutError("assignment must be a JSON object")
    goal = data.get("goal")
    if not isinstance(goal, str) or not goal.strip():
        raise FanoutError("assignment.goal must be a non-empty string")
    units = data.get("units")
    if not isinstance(units, list) or not units:
        raise FanoutError("assignment.units must be a non-empty list")
    seen: set[str] = set()
    clean: list[dict[str, Any]] = []
    for i, unit in enumerate(units):
        if not isinstance(unit, dict):
            raise FanoutError(f"unit {i} must be an object")
        uid = unit.get("id")
        if not isinstance(uid, str) or not UNIT_ID_RE.fullmatch(uid):
            raise FanoutError(f"unit {i} id must match {UNIT_ID_RE.pattern}; got {uid!r}")
        if uid in seen:
            raise FanoutError(f"duplicate unit id {uid!r}")
        seen.add(uid)
        task = unit.get("task")
        if not isinstance(task, str) or not task.strip():
            raise FanoutError(f"unit {uid} task must be a non-empty string")
        tool = unit.get("tool")
        if tool is not None and (not isinstance(tool, str) or not UNIT_ID_RE.fullmatch(tool)):
            raise FanoutError(f"unit {uid} tool must be a registry name or null")
        verify = unit.get("verify")
        commands = verify if isinstance(verify, list) and verify else [verify]
        if verify is not None and (
            not isinstance(verify, (str, list)) or not all(isinstance(c, str) and c.strip() for c in commands)
        ):
            raise FanoutError(
                f"unit {uid} verify must be a non-empty command string, a non-empty list of command strings, or null"
            )
        clean.append({"id": uid, "task": task, "tool": tool, "verify": verify})
    return goal, clean


def unit_workbooks(unit: dict[str, Any]) -> list[str]:
    """Ordered workbook paths of a manifest or binding unit.

    New manifests carry ``workbooks``; historical ones only ``workbook``.
    """
    workbooks = unit.get("workbooks")
    if isinstance(workbooks, list) and workbooks:
        return [w for w in workbooks if isinstance(w, str)]
    workbook = unit.get("workbook")
    return [workbook] if isinstance(workbook, str) else []


def _parked(uid: str, reason: str) -> dict[str, Any]:
    return {
        "id": uid,
        "status": "parked",
        "tool": None,
        "run_id": None,
        "workbook": None,
        "selection_mode": None,
        "reason": reason,
        "kickoff": None,
        "assignment": None,
    }


def resolve_binding(
    repo: Path, registry: dict[str, Any], unit: dict[str, Any], by_name: dict[str, Any]
) -> dict[str, Any]:
    """Pure selection + workbook resolution for one unit (no writes)."""
    uid, task, explicit = unit["id"], unit["task"], unit["tool"]
    if explicit is not None and explicit not in by_name:
        raise FanoutError(f"unknown tool {explicit!r} for unit {uid!r}")
    selection = runner.select_tool(registry, task, explicit)
    mode = selection["mode"]
    if mode == "parked":
        candidates = ", ".join(c["tool"] for c in selection.get("candidates", []))
        return _parked(uid, f"ambiguous-selection: {candidates}")
    if mode == "fallback":
        return _parked(uid, "no confident subcommand (router fallback)")
    tool = by_name[selection["tool"]]
    playbooks = (tool.get("verification") or {}).get("playbooks") or []
    if not playbooks or (len(playbooks) == 1 and "/playbooks/" not in playbooks[0]):
        return _parked(uid, f"tool {tool['name']} has no single steps-playbook leg")
    for path in playbooks:
        if "/playbooks/" not in path:
            return _parked(uid, f"tool {tool['name']} declares a non-steps playbook leg: {path}")
    for path in playbooks:
        if not (repo / path).is_file():
            return _parked(uid, f"workbook leg {path} does not resolve")
    count = len(playbooks)
    verify = unit.get("verify")
    if count > 1 and verify is not None and not (isinstance(verify, list) and len(verify) == count):
        return _parked(uid, f"tool {tool['name']} has {count} workbooks: verify must be a list of {count} predicates")
    return {
        "id": uid,
        "status": "bound",
        "tool": tool["name"],
        "run_id": None,
        "workbook": playbooks[0] if count == 1 else None,
        "workbooks": list(playbooks),
        "selection_mode": mode,
        "reason": selection["rationale"],
        "kickoff": None,
        "assignment": None,
        "assignments": [],
        "verify": verify,
    }


def _render_assignment(
    unit: dict[str, Any],
    binding: dict[str, Any],
    goal: str,
    playbook_text: str,
    workbook: str | None = None,
    index: int = 1,
    count: int = 1,
    discipline: str = "",
    skill_refs: str = "",
) -> str:
    workbook = workbook if workbook is not None else binding["workbook"]
    label = f"{workbook} ({index} of {count})" if count > 1 else workbook
    return (
        f"# Unit {unit['id']} — subcommand {binding['tool']}\n\n"
        f"Worker brief: {WORKER_BRIEF}\n"
        f"Run record: {binding['run_id']} "
        f"(.gsd/{binding['tool']}/runs/{binding['run_id']}.json)\n"
        f"Workbook: {label}\n\n"
        f"## Workbook steps (verbatim source: {workbook})\n\n"
        f"{playbook_text}\n\n"
        f"## Goal\n\n{goal}\n\n"
        f"## Task\n\n{unit['task']}\n\n"
        + (f"{skill_refs}\n" if skill_refs else "")
        + (f"{discipline}\n" if discipline else "")
        + "## Bar\n\n"
        "No bar stated: the change must be no worse than its base and "
        "pass its own tests. The kickoff bar is the whole bar.\n"
    )


def _render_kickoff(
    unit: dict[str, Any], goal: str, assignment_rel: str, assignment_rels: list[str] | None = None
) -> str:
    head = f"{KICKOFF_LINE1}\n\nGoal: {goal}\nTask: {unit['task']}\n"
    if assignment_rels is None:
        return head + f"Assignment: {assignment_rel}\n"
    lines = "".join(f"  {i}. {rel}\n" for i, rel in enumerate(assignment_rels, start=1))
    return head + "Assignments (run in order, one workbook each):\n" + lines


def _verify_digest(fanout_id: str, unit_id: str, verify: object) -> str:
    """Digest binding a unit's predicate(s) to this fan-out and unit.

    Detects manifest edits; it is unkeyed, so not a defence against a writer
    of the run records (join's trust anchor).
    """
    blob = json.dumps([fanout_id, unit_id, verify], sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _record_dispatch(repo: Path, run_id: str, fanout_id: str, unit_id: str, verify: object) -> None:
    record, path = runner.find_run(repo, run_id)
    record[FANOUT_UNIT_KEY] = [fanout_id, unit_id]
    record[VERIFY_DIGEST_KEY] = _verify_digest(fanout_id, unit_id, verify)
    runner.atomic_write_json(path, record)


def _predates_binding(record: dict[str, Any]) -> bool:
    """True when the record carries neither dispatch-time binding field."""
    return VERIFY_DIGEST_KEY not in record and FANOUT_UNIT_KEY not in record


def _warn_unverified(unit_id: str, run_id: str) -> None:
    print(
        f"WARNING: --accept-unverified: unit {unit_id} (run {run_id}) has no "
        "dispatch-time binding; its manifest is not authenticated",
        file=sys.stderr,
    )


def _fail_aborted_runs(repo: Path, registry: dict[str, Any], run_ids: list[str]) -> None:
    """Release the tool slots of an aborted dispatch; never masks its error."""
    for run_id in run_ids:
        try:
            runner.transition(repo, registry, run_id, "failed", note="fan-out dispatch aborted")
        except Exception as exc:
            print(f"WARNING: aborted dispatch left run {run_id} live: {exc}", file=sys.stderr)


def _fanout_dir(repo: Path, fanout_id: str) -> Path:
    return repo / STATE_ROOT / FANOUT_SUBDIR / fanout_id


def plan(repo: Path, registry: dict[str, Any], assignment: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Pure binding plan: zero writes, deterministic."""
    goal, units = validate_assignment(assignment)
    by_name = tool_registry.tools_by_name(registry)
    claimed: dict[str, str] = {}
    out_units: list[dict[str, Any]] = []
    for unit in units:
        binding = resolve_binding(repo, registry, unit, by_name)
        if binding["status"] == "bound":
            tool = binding["tool"]
            if tool in claimed:
                binding = _parked(unit["id"], f"same-tool collision with unit {claimed[tool]} ({tool})")
            else:
                claimed[tool] = unit["id"]
        out_units.append(binding)
    bound = sum(1 for u in out_units if u["status"] == "bound")
    payload = {
        "goal": goal,
        "registry_tools": len(registry["tools"]),
        "units": out_units,
        "bound": bound,
        "parked": len(out_units) - bound,
        "would_persist": False,
    }
    return (0 if bound == len(out_units) else 1), payload


def dispatch(
    repo: Path, registry: dict[str, Any], assignment: dict[str, Any], dry_run: bool = False
) -> tuple[int, dict[str, Any]]:
    goal, units = validate_assignment(assignment)
    by_name = tool_registry.tools_by_name(registry)
    # Pre-validate ALL explicit tool names before any side effect: an
    # unknown name in a later unit must not leave earlier units recorded
    # or a fanout dir without a manifest (usage errors are atomic).
    for unit in units:
        if unit["tool"] is not None and unit["tool"] not in by_name:
            raise FanoutError(f"unknown tool {unit['tool']!r} for unit {unit['id']!r}")
    try:
        overlay, overlay_warnings = superpowers.load(repo)
    except superpowers.OverlayError as exc:
        raise FanoutError(str(exc)) from exc
    for warning in overlay_warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    fanout_id = None if dry_run else _mint_fanout_id()
    claimed: dict[str, str] = {}
    out_units: list[dict[str, Any]] = []
    fdir = _fanout_dir(repo, fanout_id) if fanout_id else None
    if fdir is not None:
        fdir.parent.mkdir(parents=True, exist_ok=True)
        try:
            fdir.mkdir(exist_ok=False)
        except FileExistsError:
            return 3, {"error": f"fanout dir already exists: {fdir}"}

    def build_payload() -> dict[str, Any]:
        bound = sum(1 for u in out_units if u["status"] == "bound")
        payload: dict[str, Any] = {
            "fanout_id": fanout_id,
            "goal": goal,
            "registry_tools": len(registry["tools"]),
            "units": out_units,
            "bound": bound,
            "parked": len(out_units) - bound,
            "would_persist": dry_run,
        }
        if overlay_warnings:
            payload["warnings"] = overlay_warnings
        return payload

    def write_manifest() -> None:
        fsio.atomic_write_json(cast("Path", fdir) / "manifest.json", build_payload(), mode=0o644)

    recorded: list[str] = []
    # A killed dispatcher leaves null assignment/kickoff fields for briefs not
    # yet written; a dispatch that raises also marks the manifest ``aborted``.
    try:
        for unit in units:
            binding = resolve_binding(repo, registry, unit, by_name)
            if binding["status"] == "parked":
                out_units.append(binding)
                continue
            tool = binding["tool"]
            applied = superpowers.skills_for(overlay, tool)
            if applied:
                binding["superpowers"] = applied
            if tool in claimed:
                out_units.append(_parked(unit["id"], f"same-tool collision with unit {claimed[tool]} ({tool})"))
                continue
            if dry_run:
                holders = runner._lock_holders(repo, {tool})
                if holders:
                    out_units.append(_parked(unit["id"], f"same-tool live holder {holders[0]['run_id']} ({tool})"))
                    continue
                claimed[tool] = unit["id"]
                out_units.append(binding)
                continue
            # Contract: a runner.dispatch that raises owns its own record (it
            # returns no run_id to clean up here); runs it returned are ours.
            code, out = runner.dispatch(repo, registry, prompt=unit["task"], explicit=unit["tool"])
            if code == runner.EXIT_BLOCKED:
                refusal = out.get("refusal") or {}
                holder = refusal.get("existing_run_id") or "live holder"
                out_units.append(_parked(unit["id"], f"same-tool live holder {holder} ({tool})"))
                continue
            run_id = out["work_order"]["run_id"]
            recorded.append(run_id)
            _record_dispatch(repo, run_id, cast("str", fanout_id), unit["id"], binding["verify"])
            binding["run_id"] = run_id
            binding["selection_mode"] = out["selection"]["mode"]
            claimed[tool] = unit["id"]
            out_units.append(binding)
            # The manifest names the run before any brief work, so even a
            # killed dispatcher leaves a run that join can close.
            write_manifest()
            workbooks = binding["workbooks"]
            count = len(workbooks)
            base = f"{STATE_ROOT}/{FANOUT_SUBDIR}/{fanout_id}/unit-{unit['id']}"
            names = (
                [f"{base}.assignment.md"]
                if count == 1
                else [f"{base}.workbook-{i}.assignment.md" for i in range(1, count + 1)]
            )
            for i, (workbook, rel) in enumerate(zip(workbooks, names), start=1):
                text = (repo / workbook).read_text(encoding="utf-8")
                fsio.atomic_write(
                    repo / rel,
                    _render_assignment(
                        unit,
                        binding,
                        goal,
                        text,
                        workbook,
                        i,
                        count,
                        superpowers.render(repo, overlay, tool),
                        skill_chains.render_tool_refs(repo, by_name[tool]),
                    ),
                    mode=0o644,
                )
            kickoff_rel = f"{base}.kickoff.txt"
            fsio.atomic_write(
                repo / kickoff_rel, _render_kickoff(unit, goal, names[0], names if count > 1 else None), mode=0o644
            )
            binding["assignments"] = names
            binding["assignment"] = names[0] if count == 1 else None
            binding["kickoff"] = kickoff_rel
        if not dry_run:
            write_manifest()
    except BaseException:
        _fail_aborted_runs(repo, registry, recorded)
        if fdir is not None:
            try:
                fsio.atomic_write_json(fdir / "manifest.json", {**build_payload(), "aborted": True}, mode=0o644)
            except Exception as exc:  # never masks the dispatch error
                print(f"WARNING: could not mark {fanout_id} aborted: {exc}", file=sys.stderr)
        raise
    payload = build_payload()
    bound = payload["bound"]
    if not dry_run:
        _emit(repo, cast("str", fanout_id), "run.started", detail={"units": len(out_units)})
        for entry in out_units:
            if entry["status"] == "bound":
                _emit(
                    repo,
                    cast("str", fanout_id),
                    "unit.bound",
                    unit_id=entry.get("id"),
                    subcommand=entry.get("tool"),
                    workbook=entry.get("workbook"),
                    workbooks=entry.get("workbooks"),
                    record_id=entry.get("run_id"),
                )
            else:
                _emit(
                    repo,
                    cast("str", fanout_id),
                    "unit.parked",
                    unit_id=entry.get("id"),
                    error={"code": "parked", "summary": entry.get("reason")},
                )
    return (0 if bound == len(out_units) else 1), payload


def _steps_field(steps: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-workbook results are reported only for multi-workbook units."""
    return {"steps": steps} if len(steps) > 1 else {}


def _event_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """Event payload for per-workbook results: workbook + ok, K > 1 only."""
    if len(steps) <= 1:
        return None
    return [{"workbook": step["workbook"], "ok": bool(step["ok"])} for step in steps]


def _verify_unit_steps(repo: Path, unit: dict[str, Any]) -> tuple[bool, str, list[dict[str, Any]]]:
    """(ok, reason, steps) — re-execute EVERY orchestrator predicate of ``unit``.

    ``verify`` is a string (or one-element list) for a single workbook and a
    list with one predicate per workbook otherwise. All predicates run, in
    workbook order, with no short-circuit, so each workbook's outcome is
    reported; the unit passes only if every one exits 0. A single-workbook
    unit keeps the historical reason text unchanged.
    """
    workbooks: Sequence[str | None] = unit_workbooks(unit) or [None]
    count = len(workbooks)
    verify = unit.get("verify")
    if isinstance(verify, list):
        predicates = verify
    elif verify is None:
        predicates = [None] * count
    else:
        predicates = [verify]
    if len(predicates) != count:
        return (False, f"verify does not match the unit's {count} workbooks", [])
    steps: list[dict[str, Any]] = []
    for workbook, predicate in zip(workbooks, predicates):
        ok, why = _verify_unit_predicate(repo, predicate)
        steps.append({"workbook": workbook, "ok": ok, "reason": why})
    if count == 1:
        return steps[0]["ok"], steps[0]["reason"], steps
    failed = "; ".join(
        f"workbook {i}/{count} {step['workbook']}: {step['reason']}"
        for i, step in enumerate(steps, start=1)
        if not step["ok"]
    )
    if failed:
        return False, failed, steps
    return (True, f"orchestrator verification predicates re-executed exit 0 ({count} workbooks)", steps)


def _verify_unit_predicate(repo: Path, verify: object) -> tuple[bool, str]:
    """(ok, reason) — fanout join verifies work by RE-EXECUTING the
    ORCHESTRATOR-supplied verification predicate (it comes from the
    assignment via the manifest, join has matched it against the digest
    recorded at dispatch, and it is never taken from the verdict author).
    The verdict author is the
    untrusted self-certifier F-2/F-3 defend against, so join NEVER
    executes the verdict author's command — doing so would convert
    forgery into arbitrary shell execution in the orchestrator context.

    A unit completes only if its orchestrator predicate re-executes to
    exit 0. A unit without a predicate cannot be verified and is refused.
    The verdict itself is still shape/leg-validated (runner.validate_verdict);
    its checks evidence is an attestation, not an execution source.
    """
    if not isinstance(verify, str) or not verify.strip():
        return False, "no orchestrator verification predicate for this unit"
    try:
        proc = subprocess.Popen(  # code-quality: allow[shell-true] - orchestrator-supplied predicate
            verify,
            shell=True,
            cwd=str(repo),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except (OSError, ValueError) as exc:
        return False, f"verification predicate unrunnable: {exc}"
    try:
        exited = _await_exit(proc, COMMAND_TIMEOUT_S)
    except ChildProcessError:  # SIGCHLD ignored: the exit status is lost
        return False, "verification predicate could not be reaped"
    finally:
        returncode = _kill_group_and_reap(proc)
    if not exited:
        return False, f"verification predicate timed out ({COMMAND_TIMEOUT_S}s)"
    if returncode is None:
        return False, "verification predicate could not be reaped"
    if returncode != 0:
        return False, f"verification predicate exit {returncode} (not 0)"
    return True, "orchestrator verification predicate re-executed exit 0"


def _await_exit(proc: subprocess.Popen[bytes], timeout_s: float) -> bool:
    """True once the group leader exits within ``timeout_s``.

    Where ``os.waitid`` exists the leader stays unreaped, so its pid (the
    pgid) cannot be recycled before the group is killed.
    """
    if not hasattr(os, "waitid"):
        try:
            proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            return False
        return True
    deadline = time.monotonic() + timeout_s
    delay = 0.0005
    while os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        delay = min(delay * 2, 0.05)
        time.sleep(min(delay, remaining))
    return True


def _kill_group_and_reap(proc: subprocess.Popen[bytes]) -> int | None:
    """Kill the predicate's process group and reap the leader; bounded.

    The group is signalled only while the leader is unreaped, so its pgid
    cannot belong to anyone else. Without ``os.waitid`` a leader that exited
    is already reaped, and what it backgrounded is left running.

    This is cleanup, not a sandbox: a predicate that starts a new session
    (``setsid``) leaves the group and survives. The predicate is trusted
    orchestrator code that already runs with join's privileges, and its
    digest is checked before it runs.
    """
    if proc.returncode is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:  # group gone, or EPERM: at least kill the leader
            try:
                proc.kill()
            except OSError:
                pass
    try:
        return proc.wait(timeout=KILL_WAIT_S)
    except subprocess.TimeoutExpired:
        return None


def join(
    repo: Path, registry: dict[str, Any], fanout_id: str, results: dict[str, Any], accept_unverified: bool = False
) -> tuple[int, dict[str, Any]]:
    if not isinstance(fanout_id, str) or not FANOUT_ID_RE.fullmatch(fanout_id):
        raise FanoutError(f"invalid fanout id {fanout_id!r}")
    fdir = _fanout_dir(repo, fanout_id)
    manifest_path = fdir / "manifest.json"
    if not manifest_path.is_file():
        raise FanoutError(f"no manifest for {fanout_id}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("aborted"):
        raise FanoutError(f"{fanout_id} was aborted during dispatch; dispatch again")
    if not isinstance(results, dict) or results.get("fanout_id") != fanout_id:
        raise FanoutError("results.fanout_id does not match")
    by_id = {}
    for item in results.get("results") or []:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            by_id[item["id"]] = item.get("verdict")
    by_name = tool_registry.tools_by_name(registry)
    out_units: list[dict[str, Any]] = []
    done = refused = no_result = 0
    events = 0  # unit events emitted by this call (idempotent re-join: 0)
    for unit in manifest["units"]:
        if unit["status"] != "bound":
            continue
        uid, run_id = unit["id"], unit["run_id"]
        if uid not in by_id:
            out_units.append(
                {"id": uid, "run_id": run_id, "status": "no-result", "reason": "no verdict supplied for this unit"}
            )
            no_result += 1
            continue
        verdict = by_id[uid]
        record, _ = runner.find_run(repo, run_id)
        if record["tool"] not in by_name:
            raise runner.RunnerError(f"run {run_id} names tool {record['tool']!r} absent from the registry")
        tool = by_name[record["tool"]]
        unverified = accept_unverified and _predates_binding(record)
        if record["status"] in runner.TERMINAL:
            # Terminal runs are final: no predicate re-execution, no
            # transition (done -> running is illegal and would mislabel an
            # idempotent re-join as a refusal). A `done` status alone is not
            # authority: the record must carry a verdict that still
            # satisfies the tool's evidence rules, else the (unsigned) run
            # file was edited or replayed and the unit is refused.
            if record["status"] == "done":
                # A record with no FANOUT_UNIT_KEY is refused by default: it
                # cannot be told apart from another unit's replayed run.
                recorded = runner.validate_verdict(repo, tool, record.get("verdict"))
                if record.get(FANOUT_UNIT_KEY) != [fanout_id, uid] and not unverified:
                    out_units.append(
                        {
                            "id": uid,
                            "run_id": run_id,
                            "status": "refused",
                            "reason": "run was not dispatched for this fan-out unit "
                            "(a done run is final: dispatch the unit again, "
                            "or pass --accept-unverified if it was "
                            "dispatched before unit binding)",
                        }
                    )
                    refused += 1
                    continue
                if recorded:
                    out_units.append(
                        {
                            "id": uid,
                            "run_id": run_id,
                            "status": "refused",
                            "reason": "run marked done without a valid recorded verdict: " + "; ".join(recorded),
                        }
                    )
                    refused += 1
                    continue
                if unverified:
                    _warn_unverified(uid, run_id)
                out_units.append(
                    {"id": uid, "run_id": run_id, "status": "done", "reason": "run already done (idempotent re-join)"}
                )
                done += 1
            else:
                out_units.append(
                    {
                        "id": uid,
                        "run_id": run_id,
                        "status": "refused",
                        "reason": f"run already {record['status']} (terminal)",
                    }
                )
                refused += 1
            continue
        unit_wbs = unit_workbooks(unit)
        ident = {
            "unit_id": uid,
            "subcommand": unit.get("tool"),
            "workbook": unit.get("workbook"),
            "workbooks": list(unit_wbs) if len(unit_wbs) > 1 else None,
            "record_id": run_id,
        }
        errors = runner.validate_verdict(repo, tool, verdict)
        # Fail closed: a missing digest is indistinguishable from a stripped
        # one, so only the operator's explicit flag accepts an unbound record.
        digest = record.get(VERIFY_DIGEST_KEY)
        if digest is None:
            if not unverified:
                errors.append(
                    "run record has no dispatch-time predicate digest; move the "
                    "run to failed (runner.py transition) and dispatch again, or "
                    "pass --accept-unverified if it was dispatched before "
                    "predicate binding"
                )
        elif digest != _verify_digest(fanout_id, uid, unit.get("verify")):
            errors.append("manifest verify predicate differs from the one recorded at dispatch")
        if errors:
            out_units.append({"id": uid, "run_id": run_id, "status": "refused", "reason": "; ".join(errors)})
            refused += 1
            events += 1
            _emit(repo, fanout_id, "unit.failed", **ident, error={"code": "refused", "summary": "; ".join(errors)})
            continue
        if unverified:
            _warn_unverified(uid, run_id)
        events += 1
        _emit(repo, fanout_id, "unit.started", **ident)
        ok, reason, steps = _verify_unit_steps(repo, unit)
        if not ok:
            out_units.append(
                {"id": uid, "run_id": run_id, "status": "refused", "reason": reason, **_steps_field(steps)}
            )
            refused += 1
            _emit(
                repo,
                fanout_id,
                "unit.failed",
                **ident,
                error={"code": "refused", "summary": reason},
                steps=_event_steps(steps),
            )
            continue
        try:
            for state in _PATH_TO_VERIFYING.get(record["status"], ()):
                runner.transition(repo, registry, run_id, state)
            runner.transition(repo, registry, run_id, "done", verdict=verdict)
            out_units.append(
                {
                    "id": uid,
                    "run_id": run_id,
                    "status": "done",
                    "reason": "verdict passed; run completed",
                    **_steps_field(steps),
                }
            )
            done += 1
            _emit(repo, fanout_id, "unit.succeeded", **ident, steps=_event_steps(steps))
        except runner.GateRefused as exc:
            out_units.append(
                {"id": uid, "run_id": run_id, "status": "refused", "reason": str(exc), **_steps_field(steps)}
            )
            refused += 1
            _emit(
                repo,
                fanout_id,
                "unit.failed",
                **ident,
                error={"code": "refused", "summary": str(exc)},
                steps=_event_steps(steps),
            )
    if no_result == 0 and events:
        parked = sum(1 for u in manifest["units"] if u["status"] != "bound")
        _emit(
            repo,
            fanout_id,
            "run.finished",
            detail={"succeeded": done, "failed": refused, "parked": parked, "pending": 0},
        )
    payload = {"fanout_id": fanout_id, "units": out_units, "done": done, "refused": refused, "no_result": no_result}
    return (0 if refused == 0 and no_result == 0 else 1), payload


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------


def _fixture_registry() -> dict[str, Any]:
    def tool(name: str, playbook: str | None) -> dict[str, Any]:
        return {
            "name": name,
            "kind": "task",
            "suite_entry": None,
            "workflow": f"{name} workflow",
            "subagent": "single worker",
            "skills": [],
            "cues": [[rf"\b{name.replace('-', ' ')}\b", 5, "capability"]],
            "verification": {
                "playbooks": [playbook] if playbook else [],
                "artefacts": [],
                "done_check": f"{name} done",
                "ww_task": None,
            },
            "termination": f"{name} terminates",
            "failure": f"{name} parks",
            "coverage": "covered",
            "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md"},
            "state_dir": f".gsd/{name}",
        }

    return {
        "registry_version": 1,
        "tools": [
            tool("alpha-fix", "plugins/pstack/skills/poteto-mode/playbooks/bug-fix.md"),
            tool("beta-build", "plugins/pstack/skills/poteto-mode/playbooks/feature.md"),
            tool("gamma-watch", "plugins/pstack/skills/poteto-mode/playbooks/babysit.md"),
            tool("no-leg", None),
            tool("workbook-select", "omp-plugin/docs/workbook-routing.md"),
        ],
    }


def self_test() -> int:
    failures: list[str] = []

    def expect(cond: object, label: str) -> None:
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
        assignment = {
            "goal": "ship the thing",
            "units": [
                {"id": "u1", "task": "alpha fix the crash", "tool": None, "verify": "exit 0"},
                {"id": "u2", "task": "beta build the feature", "tool": None, "verify": "exit 0"},
                {"id": "u3", "task": "gamma watch the pr", "tool": None, "verify": "exit 0"},
            ],
        }
        code, plan_out = plan(repo, registry, assignment)
        expect(code == 0 and plan_out["bound"] == 3, "plan: 3 bound")
        expect(plan_out["would_persist"] is False, "plan: would_persist false")
        expect(not (repo / ".gsd").exists(), "plan: zero writes")

        code, dry = dispatch(repo, registry, assignment, dry_run=True)
        expect(code == 0 and dry["bound"] == 3, "dry-run: 3 bound")
        expect(not (repo / ".gsd").exists(), "dry-run: zero writes")
        _, dry2 = dispatch(repo, registry, assignment, dry_run=True)
        expect(json.dumps(dry, sort_keys=True) == json.dumps(dry2, sort_keys=True), "dry-run: byte-identical re-run")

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

        # join: the ORCHESTRATOR predicate (manifest verify) decides; the
        # verdict author's command is NEVER executed.
        results = {
            "fanout_id": fid,
            "results": [
                {
                    "id": u["id"],
                    "verdict": {
                        "leg": u["workbook"],
                        "result": "pass",
                        "checks": [{"name": "verify", "evidence": {"command": "exit 0", "exit_code": 0}}],
                    },
                }
                for u in real["units"]
            ],
        }
        code, join_out = join(repo, registry, fid, results)
        expect(code == 0 and join_out["done"] == 3, "join: 3 done via orchestrator predicate")

        # F-1: a unit WITHOUT an orchestrator predicate cannot be verified.
        code3, real3 = dispatch(
            repo, registry, {"goal": "g", "units": [{"id": "t1", "task": "alpha fix no predicate", "tool": None}]}
        )
        fid3 = real3["fanout_id"]
        u3 = real3["units"][0]
        nopred = {
            "fanout_id": fid3,
            "results": [
                {
                    "id": "t1",
                    "verdict": {
                        "leg": u3["workbook"],
                        "result": "pass",
                        "checks": [{"name": "v", "evidence": {"command": "exit 0", "exit_code": 0}}],
                    },
                }
            ],
        }
        code, jout3 = join(repo, registry, fid3, nopred)
        expect(code == 1 and jout3["refused"] == 1, "join: no orchestrator predicate refused")
        rec3, _ = runner.find_run(repo, u3["run_id"])
        expect(rec3["status"] == "selected", "join: no-predicate refusal record untouched")

        # F-1: a FAILING orchestrator predicate is refused (beta-build free).
        code4, real4 = dispatch(
            repo,
            registry,
            {
                "goal": "g",
                "units": [{"id": "t2", "task": "beta build failing predicate", "tool": None, "verify": "exit 1"}],
            },
        )
        fid4 = real4["fanout_id"]
        u4 = real4["units"][0]
        failpred = {
            "fanout_id": fid4,
            "results": [
                {
                    "id": "t2",
                    "verdict": {
                        "leg": u4["workbook"],
                        "result": "pass",
                        "checks": [{"name": "v", "evidence": {"command": "exit 0", "exit_code": 0}}],
                    },
                }
            ],
        }
        code, jout4 = join(repo, registry, fid4, failpred)
        expect(code == 1 and jout4["refused"] == 1, "join: failing orchestrator predicate refused")

        # F-1: the verdict author's command is NEVER executed — a verdict
        # whose command would fail still completes when the orchestrator
        # predicate passes (gamma-watch free, verify exit 0).
        code5, real5 = dispatch(
            repo,
            registry,
            {
                "goal": "g",
                "units": [{"id": "t3", "task": "gamma watch injected verdict", "tool": None, "verify": "exit 0"}],
            },
        )
        fid5 = real5["fanout_id"]
        u5 = real5["units"][0]
        injected = {
            "fanout_id": fid5,
            "results": [
                {
                    "id": "t3",
                    "verdict": {
                        "leg": u5["workbook"],
                        "result": "pass",
                        "checks": [{"name": "v", "evidence": {"command": "exit 1", "exit_code": 0}}],
                    },
                }
            ],
        }
        code, jout5 = join(repo, registry, fid5, injected)
        expect(code == 0 and jout5["done"] == 1, "join: verdict-author command not executed (predicate decides)")

        # F-1: an unknown explicit tool in a LATER unit is a usage error
        # before any side effect — no fanout dir, no run records.
        before = sorted(str(p) for p in repo.rglob("*"))
        try:
            dispatch(
                repo,
                registry,
                {
                    "goal": "g",
                    "units": [
                        {"id": "ok1", "task": "alpha fix ok", "tool": None},
                        {"id": "bad1", "task": "anything", "tool": "no-such-tool"},
                    ],
                },
            )
            expect(False, "F-1: unknown later tool refused")
        except FanoutError:
            expect(True, "F-1: unknown later tool refused")
        expect(sorted(str(p) for p in repo.rglob("*")) == before, "F-1: no side effects before pre-validation")

        # failing verdict (result=fail) refused, record untouched
        # (gamma-watch slot free: t3 completed above)
        code2, real2 = dispatch(
            repo,
            registry,
            {"goal": "g", "units": [{"id": "v1", "task": "gamma watch again", "tool": None, "verify": "exit 0"}]},
        )
        fid2 = real2["fanout_id"]
        run_id2 = real2["units"][0]["run_id"]
        bad = {
            "fanout_id": fid2,
            "results": [
                {
                    "id": "v1",
                    "verdict": {
                        "leg": real2["units"][0]["workbook"],
                        "result": "fail",
                        "checks": [{"name": "x", "evidence": {"artefact": "nope"}}],
                    },
                }
            ],
        }
        code, jout = join(repo, registry, fid2, bad)
        expect(code == 1 and jout["refused"] == 1, "join: failing verdict refused")
        rec, _ = runner.find_run(repo, run_id2)
        expect(rec["status"] == "selected", "join: refused record untouched")

        # parked: no-leg tool, fallback, same-tool collision
        park_assign = {
            "goal": "g",
            "units": [
                {"id": "p1", "task": "no leg work", "tool": "no-leg"},
                {"id": "p2", "task": "frobnicate", "tool": None},
                {"id": "p3", "task": "alpha fix one", "tool": None},
                {"id": "p4", "task": "alpha fix two", "tool": None},
            ],
        }
        code, pout = plan(repo, registry, park_assign)
        expect(code == 1 and pout["parked"] == 3 and pout["bound"] == 1, "plan: 3 parked, 1 bound")
        expect("no single steps-playbook" in pout["units"][0]["reason"], "parked: no-leg reason")
        expect("fallback" in pout["units"][1]["reason"], "parked: fallback reason")
        expect("same-tool" in pout["units"][3]["reason"], "parked: same-tool reason")

        # usage errors
        for bad_assign in (
            {"goal": "", "units": []},
            {"goal": "g", "units": [{"id": "BAD", "task": "t"}]},
            {"goal": "g", "units": [{"id": "a", "task": "t"}, {"id": "a", "task": "t"}]},
        ):
            try:
                plan(repo, registry, bad_assign)
                expect(False, "usage: bad assignment refused")
            except FanoutError:
                expect(True, "usage: bad assignment refused")
        try:
            plan(repo, registry, {"goal": "g", "units": [{"id": "x", "task": "t", "tool": "no-such"}]})
            expect(False, "usage: unknown tool refused")
        except FanoutError:
            expect(True, "usage: unknown tool refused")
    return 1 if failures else 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _error(message: str) -> None:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Fan-out dispatch binding: N units -> N recorded "
        "subcommand runs -> N workbook-bound worker briefs; join gates "
        "completion on per-unit evidence.",
        epilog="Exit codes: plan/dispatch 0 all bound, 1 any parked, "
        "2 usage, 3 refused (dispatch: fanout dir exists); join 0 all "
        "done, 1 any refused/no-result, 2 usage. --self-test 0/1.",
    )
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
    p_join.add_argument(
        "--accept-unverified",
        action="store_true",
        help="join units dispatched before predicate binding (runs their manifest predicate unauthenticated)",
    )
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
                code, payload = dispatch(repo, registry, assignment, dry_run=args.dry_run)
        else:
            results = json.loads(Path(args.results).read_text(encoding="utf-8"))
            code, payload = join(repo, registry, args.fanout, results, accept_unverified=args.accept_unverified)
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
