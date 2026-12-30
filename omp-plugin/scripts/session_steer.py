#!/usr/bin/env python3
"""Session steering for pools and workflow stacks (v15 phase 64, stdlib only).

``steer`` is a PURE function of a plan, the observed unit results, an
optional breaker state, human overrides and a policy.  It returns, per unit,
what to do next and WHY, so every choice is explainable, replayable and
overridable.  ``--record`` mirrors the decisions into the memory fabric
(``kind: decision``, structured record in ``data``) so Swarm workers, the
orchestrator and the Substrate all read one history.

Data shapes (named first)
-------------------------
Plan (``workpool_plan.py`` output, or built by ``from-stack``)::

    {"pool_size": N, "sequential": bool,
     "units": [{"id", "tool", "status": "bound"|"parked", "wave",
                "worker", "workbooks": [...], "task"}]}

Results: ``{unit: {"status": "pending"|"running"|"ok"|"failed",
"attempts": int, "reason": str}}`` (a missing unit is pending).

Decision (``schema_version`` 1)::

    {"schema_version", "scope", "unit", "action", "reason_codes": [...],
     "rationale", "tool", "workbooks", "worker", "fresh_worker",
     "alternatives": [{"tool", "score"}], "evidence": [...],
     "override": null|{"by", "action", "note"}, "progress": {...}}

``fresh_worker`` means a NEW subagent with a clean context (never resume the
one that failed); ``worker`` is only the slot hint, which repeats when the pool
has a single slot.

Actions: ``accept`` ``retry`` ``escalate`` ``proceed`` ``hold`` ``wait``
``skip`` ``repin`` ``refused``.  The session verdict is ``continue``,
``done``, ``await-human`` or ``halt``.

Rules
-----
* ``ok`` -> accept.  ``failed`` with attempts <= max_retries -> ``retry`` on
  a FRESH worker (never the one that failed) carrying the failure report;
  beyond the budget -> ``escalate`` (HITL) with ranked alternative
  subcommands.  A parked unit always escalates.  Nothing re-routes itself.
* Pool mode: a pending unit proceeds once every earlier unit of the same
  subcommand is settled and a worker slot is free (``pool_size`` minus
  running units); otherwise it is held with the reason.  Sequential mode
  (stacks): a unit proceeds only after every unit of an EARLIER wave
  succeeded, so the chain stops at the first failing gate; the lanes of one
  step (units sharing a wave) run side by side on different workers.
* Pool circuit breaker: once ``min_settled`` units settled and the share of
  exhausted ones reaches ``halt_failure_ratio``, the session halts (no new
  work starts).  An open stack breaker halts too.
* Overrides come from a human and win over scoring, never over hard
  constraints: ``retry`` (beyond the budget), ``skip``, ``accept`` (records
  BOTH the failed result and the human acceptance), ``pin`` (re-plan the
  unit with a registry subcommand), ``halt``, ``resume`` (clears a
  failure-ratio halt; an open breaker stays open and the override is
  ``refused``).

Usage:
    session_steer.py steer --plan FILE --scope S [--results FILE]
        [--overrides FILE] [--breaker FILE] [--policy JSON|FILE]
        [--repo DIR] [--registry PATH] [--record]
    session_steer.py from-stack --stack ID --scope S --now TS
        [--results FILE] [--overrides FILE] [--repo DIR] [--registry PATH]
        [--record]
    session_steer.py explain --scope S [--unit U] [--limit N] [--repo DIR]
    session_steer.py --self-test

Exit codes: 0 continue/done, 1 await-human, 3 halt, 2 usage/io error.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from collections.abc import Callable, Container
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, cast

SCHEMA_VERSION = 1
POLICY_DEFAULT = {"max_retries": 1, "halt_failure_ratio": 0.5, "min_settled": 4}
RESULT_STATUSES = ("pending", "running", "ok", "failed")
OVERRIDE_ACTIONS = ("retry", "skip", "accept", "pin", "halt", "resume")
SESSION_OVERRIDES = ("halt", "resume")
UNIT_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}")
MAX_ALTERNATIVES = 3
# Worker slots are 1..pool_size and the fabric accepts workers 1..64; steer
# allocates per slot. The planners emit far less (workpool_plan.POOL_MAX, and
# 1 + workflow_stack.MAX_LANES for from-stack).
MAX_POOL_SIZE = 64
# Encoded-JSON budget per free-text field of a recorded decision, so that the
# whole record stays inside the fabric's ``MAX_DATA``.
MAX_RECORD_TEXT = 200
EXIT = {"continue": 0, "done": 0, "await-human": 1, "halt": 3}


class SteerError(Exception):
    """A validation or io violation (exit 2)."""


def _load_sibling(name: str) -> ModuleType:
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"steer_{name}", path)
    if spec is None or spec.loader is None:
        raise SteerError(f"sibling module {name}.py not loadable from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import memory_fabric as fabric
else:
    fabric = _load_sibling("memory_fabric")


def normalise_policy(policy: object) -> dict[str, Any]:
    merged: dict[str, Any] = dict(POLICY_DEFAULT)
    if policy is None:
        return merged
    if not isinstance(policy, dict) or set(policy) - set(POLICY_DEFAULT):
        raise SteerError("policy must be an object with keys " + ", ".join(sorted(POLICY_DEFAULT)))
    merged.update(policy)
    retries, ratio, settled = (merged["max_retries"], merged["halt_failure_ratio"], merged["min_settled"])
    if isinstance(retries, bool) or not isinstance(retries, int) or not 0 <= retries <= 5:
        raise SteerError("policy.max_retries must be an integer 0..5")
    if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not 0 < ratio <= 1:
        raise SteerError("policy.halt_failure_ratio must be in (0, 1]")
    if isinstance(settled, bool) or not isinstance(settled, int) or not 1 <= settled <= 100:
        raise SteerError("policy.min_settled must be an integer 1..100")
    return merged


BREAKER_STATES = ("closed", "open", "half_open")


def _check_breaker(breaker: object) -> dict[str, Any] | None:
    if breaker is None:
        return None
    if not isinstance(breaker, dict) or breaker.get("state") not in BREAKER_STATES:
        raise SteerError("breaker must be an object whose state is one of " + ", ".join(BREAKER_STATES))
    return breaker


def _check_plan(plan: object) -> list[dict[str, Any]]:
    if not isinstance(plan, dict) or not isinstance(plan.get("units"), list):
        raise SteerError("plan must be an object with a units list")
    size = plan.get("pool_size", 10)
    # Refused, not clamped: steer allocates one entry per slot, and no planner
    # emits a width near MAX_POOL_SIZE.
    if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= MAX_POOL_SIZE:
        raise SteerError(f"plan.pool_size must be an integer 1..{MAX_POOL_SIZE}")
    seen: set[str] = set()
    for unit in plan["units"]:
        uid = unit.get("id") if isinstance(unit, dict) else None
        if not isinstance(uid, str) or UNIT_RE.fullmatch(uid) is None:
            raise SteerError(f"plan unit id invalid: {uid!r}")
        if uid in seen:
            raise SteerError(f"duplicate plan unit {uid!r}")
        seen.add(uid)
        if unit.get("status") not in ("bound", "parked"):
            raise SteerError(f"plan unit {uid} status must be bound or parked")
        for key in ("wave", "worker"):
            value = unit.get(key)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
                raise SteerError(f"plan unit {uid} {key} must be an integer")
        worker = unit.get("worker")
        if worker is not None and not 1 <= worker <= MAX_POOL_SIZE:
            raise SteerError(f"plan unit {uid} worker must be 1..{MAX_POOL_SIZE}")
        # With wave, worker and workbooks, every unit field that reaches a
        # decision's structured fields; a parked "reason" is only formatted
        # into the rationale string.
        for key in ("tool", "task"):
            if unit.get(key) is not None and not isinstance(unit[key], str):
                raise SteerError(f"plan unit {uid} {key} must be a string")
        books = unit.get("workbooks")
        if books is not None and not (isinstance(books, list) and all(isinstance(book, str) for book in books)):
            raise SteerError(f"plan unit {uid} workbooks must be a list of strings")
    return cast("list[dict[str, Any]]", plan["units"])


def _check_results(results: object, ids: set[str]) -> dict[str, dict[str, Any]]:
    if results is None:
        return {}
    if not isinstance(results, dict):
        raise SteerError("results must be an object keyed by unit id")
    clean: dict[str, dict[str, Any]] = {}
    for uid, row in results.items():
        if uid not in ids:
            raise SteerError(f"results name unknown unit {uid!r}")
        if not isinstance(row, dict) or row.get("status") not in RESULT_STATUSES:
            raise SteerError(f"results.{uid}.status must be one of " + ", ".join(RESULT_STATUSES))
        attempts = row.get("attempts", 1 if row["status"] != "pending" else 0)
        if isinstance(attempts, bool) or not isinstance(attempts, int) or not 0 <= attempts <= 100:
            raise SteerError(f"results.{uid}.attempts must be an integer 0..100")
        if row["status"] == "failed" and attempts < 1:
            raise SteerError(f"results.{uid}: a failed unit needs attempts >= 1")
        reason = row.get("reason")
        if reason is not None and not isinstance(reason, str):
            raise SteerError(f"results.{uid}.reason must be a string")
        clean[uid] = {"status": row["status"], "attempts": attempts, "reason": reason or ""}
    return clean


def _check_overrides(overrides: object, ids: set[str]) -> list[dict[str, Any]]:
    if overrides is None:
        return []
    if not isinstance(overrides, list):
        raise SteerError("overrides must be a list")
    clean = []
    for index, item in enumerate(overrides):
        if not isinstance(item, dict) or item.get("action") not in OVERRIDE_ACTIONS:
            raise SteerError(f"override {index}: action must be one of " + ", ".join(OVERRIDE_ACTIONS))
        by = item.get("by", "human")
        if not isinstance(by, str) or not by.strip():
            raise SteerError(f"override {index}: by must be a non-empty string")
        for key in ("unit", "tool", "note"):
            if item.get(key) is not None and not isinstance(item[key], str):
                raise SteerError(f"override {index}: {key} must be a string")
        unit = item.get("unit")
        if item["action"] in SESSION_OVERRIDES:
            unit = None
        elif unit not in ids:
            clean.append(
                {
                    "action": item["action"],
                    "unit": unit,
                    "by": by,
                    "note": item.get("note"),
                    "tool": item.get("tool"),
                    "unknown": True,
                }
            )
            continue
        if item["action"] == "pin" and not isinstance(item.get("tool"), str):
            raise SteerError(f"override {index}: pin needs a tool name")
        clean.append(
            {
                "action": item["action"],
                "unit": unit,
                "by": by,
                "note": item.get("note"),
                "tool": item.get("tool"),
                "unknown": False,
            }
        )
    return clean


def _decision(
    scope: str, unit: dict[str, Any] | None, action: str, codes: list[str], rationale: str, **extra: object
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "scope": scope,
        "unit": unit["id"] if unit else None,
        "action": action,
        "reason_codes": codes,
        "rationale": rationale,
        "tool": unit.get("tool") if unit else None,
        "workbooks": list(unit.get("workbooks") or []) if unit else [],
        "worker": None,
        "fresh_worker": False,
        "alternatives": [],
        "evidence": [],
        "override": None,
        "progress": {},
    }
    record.update(extra)
    return record


def steer(
    plan: dict[str, Any],
    results: object = None,
    *,
    scope: str,
    breaker: object = None,
    overrides: object = None,
    policy: object = None,
    registry_tools: Container[str] | None = None,
    alternatives_for: Callable[[dict[str, Any], str | None], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Pure steering decision for one observation of a session."""
    fabric._scope(scope)
    pol = normalise_policy(policy)
    breaker = _check_breaker(breaker)
    units = _check_plan(plan)
    by_id = {u["id"]: u for u in units}
    res = _check_results(results, set(by_id))
    ovs = _check_overrides(overrides, set(by_id))
    sequential = bool(plan.get("sequential"))
    pool_size = plan.get("pool_size", 10)
    out: list[dict[str, Any]] = []

    unit_ov: dict[str, dict[str, Any]] = {}
    session_ov: dict[str, Any] | None = None
    ov: dict[str, Any] | None
    for ov in ovs:
        if ov["unknown"]:
            out.append(
                _decision(
                    scope,
                    None,
                    "refused",
                    ["unknown-unit"],
                    f"override {ov['action']} names unknown unit {ov['unit']!r}",
                    override={"by": ov["by"], "action": ov["action"], "note": ov["note"]},
                )
            )
        elif ov["action"] in SESSION_OVERRIDES:
            session_ov = ov
        else:
            unit_ov[ov["unit"]] = ov
    tools = {u["id"]: u.get("tool") for u in units}
    for uid, ov in unit_ov.items():
        if ov["action"] == "pin":
            if registry_tools is not None and ov["tool"] not in registry_tools:
                out.append(
                    _decision(
                        scope,
                        by_id[uid],
                        "refused",
                        ["unknown-tool"],
                        f"pin to {ov['tool']!r} refused: not a registry subcommand",
                        override={"by": ov["by"], "action": "pin", "note": ov["note"]},
                    )
                )
                ov["refused"] = True
            else:
                tools[uid] = ov["tool"]

    state: dict[str, str] = {}
    for unit in units:
        uid = unit["id"]
        row = res.get(uid, {"status": "pending", "attempts": 0, "reason": ""})
        ov = unit_ov.get(uid)
        pinned = ov is not None and ov["action"] == "pin" and not ov.get("refused")
        if unit["status"] == "parked" and not pinned:
            state[uid] = "parked"
        elif ov and ov["action"] == "skip":
            state[uid] = "skipped"
        elif ov and ov["action"] == "accept":
            state[uid] = "accepted"
        elif row["status"] == "ok":
            state[uid] = "ok"
        elif row["status"] == "failed":
            human_retry = ov is not None and ov["action"] == "retry"
            state[uid] = "retry-ready" if human_retry or row["attempts"] <= pol["max_retries"] else "exhausted"
        elif row["status"] == "running":
            state[uid] = "running"
        else:
            state[uid] = "pending"
    counts = {
        name: sum(1 for s in state.values() if s == name)
        for name in ("ok", "accepted", "skipped", "parked", "exhausted", "retry-ready", "running", "pending")
    }
    progress = dict(counts)
    successes = counts["ok"] + counts["accepted"]
    settled = successes + counts["exhausted"]
    breaker_open = breaker is not None and breaker["state"] == "open"
    ratio_halt = bool(
        settled >= pol["min_settled"]
        and counts["exhausted"]
        and counts["exhausted"] / settled >= pol["halt_failure_ratio"]
    )
    human_halt = session_ov is not None and session_ov["action"] == "halt"
    resumed = session_ov is not None and session_ov["action"] == "resume"
    halt_codes: list[str] = []
    if breaker_open:
        halt_codes.append("breaker-open")
    if human_halt:
        halt_codes.append("human-halt")
    if ratio_halt and not resumed:
        halt_codes.append("failure-ratio")
    if resumed and breaker_open and session_ov is not None:
        out.append(
            _decision(
                scope,
                None,
                "refused",
                ["breaker-open"],
                "resume refused: the circuit breaker is open (hard constraint)",
                override={"by": session_ov["by"], "action": "resume", "note": session_ov["note"]},
            )
        )
    halted = bool(halt_codes)

    workers_load: dict[int, int] = dict.fromkeys(range(1, pool_size + 1), 0)
    for unit in units:
        worker = unit.get("worker")
        if isinstance(worker, int) and worker in workers_load:
            workers_load[worker] += 1
    slots = pool_size - counts["running"]
    order = sorted(range(len(units)), key=lambda i: (units[i].get("wave") or 0, i))
    started: list[str] = []
    for index in order:
        unit = units[index]
        uid = unit["id"]
        st = state[uid]
        row = res.get(uid, {"status": "pending", "attempts": 0, "reason": ""})
        ov = unit_ov.get(uid)
        ov_rec = {"by": ov["by"], "action": ov["action"], "note": ov["note"]} if ov and not ov.get("refused") else None
        view = dict(unit, tool=tools[uid])
        if st == "parked":
            out.append(
                _decision(
                    scope,
                    view,
                    "escalate",
                    ["parked"],
                    f"parked, needs HITL: {unit.get('reason') or 'no reason recorded'}",
                    alternatives=_alts(alternatives_for, unit),
                )
            )
        elif st == "skipped":
            out.append(_decision(scope, view, "skip", ["human-skip"], "skipped by human override", override=ov_rec))
        elif st == "accepted":
            out.append(
                _decision(
                    scope,
                    view,
                    "accept",
                    ["human-grey-area-accept"],
                    "accepted by human despite the recorded result "
                    f"({row['status']}: {row['reason'] or 'no reason'}); both "
                    "verdicts are kept",
                    evidence=[row["reason"]] if row["reason"] else [],
                    override=ov_rec,
                )
            )
        elif st == "ok":
            out.append(_decision(scope, view, "accept", ["verified"], "result verified"))
        elif st == "exhausted":
            out.append(
                _decision(
                    scope,
                    view,
                    "escalate",
                    ["retries-exhausted"],
                    f"failed {row['attempts']} time(s), retry budget {pol['max_retries']} spent; HITL decides",
                    evidence=[row["reason"]] if row["reason"] else [],
                    alternatives=_alts(alternatives_for, unit, tools[uid]),
                )
            )
        elif st == "running":
            out.append(_decision(scope, view, "wait", ["running"], "a worker is running this unit"))
        elif st == "retry-ready":
            if halted:
                out.append(_decision(scope, view, "hold", ["halted"] + halt_codes, "retry deferred: session halted"))
            elif slots <= 0:
                out.append(_decision(scope, view, "hold", ["pool-full"], "retry deferred: no free worker slot"))
            else:
                slots -= 1
                previous = unit.get("worker")
                worker = _fresh_worker(workers_load, previous, pool_size)
                if worker is not None:
                    workers_load[worker] += 1
                started.append(uid)
                reused = worker is not None and worker == previous
                out.append(
                    _decision(
                        scope,
                        view,
                        "retry",
                        ["human-retry"] if ov_rec else ["failed-within-budget"],
                        f"failed (attempt {row['attempts']}); retry on a fresh "
                        "worker with the original brief and the failure report"
                        + (
                            "; the pool has a single slot, so the new subagent reuses slot " + str(worker)
                            if reused
                            else ""
                        ),
                        worker=worker,
                        fresh_worker=True,
                        evidence=[row["reason"]] if row["reason"] else [],
                        override=ov_rec,
                    )
                )
        else:
            blocker = _blocker(index, units, state, tools, sequential)
            if halted:
                out.append(_decision(scope, view, "hold", ["halted"] + halt_codes, "held: session halted"))
            elif blocker is not None:
                out.append(_decision(scope, view, "hold", [blocker[0]], blocker[1]))
            elif slots <= 0:
                out.append(_decision(scope, view, "hold", ["pool-full"], "held: every worker slot is busy"))
            else:
                slots -= 1
                started.append(uid)
                repin = ov is not None and ov["action"] == "pin" and not ov.get("refused")
                out.append(
                    _decision(
                        scope,
                        view,
                        "repin" if repin else "proceed",
                        ["human-pin"] if repin else ["ready"],
                        (
                            f"re-plan with subcommand {tools[uid]} (human pin), then start"
                            if repin
                            else "ready to start"
                        ),
                        worker=unit.get("worker"),
                        override=ov_rec if repin else None,
                    )
                )
    for record in out:
        record["progress"] = progress
    waiting = counts["running"] > 0 or any(d["action"] == "hold" for d in out)
    escalations = [d["unit"] for d in out if d["action"] == "escalate"]
    if halted:
        verdict, codes = "halt", halt_codes
    elif started or counts["running"]:
        verdict, codes = "continue", []
    elif escalations or (waiting and not started):
        verdict, codes = "await-human", (["escalations"] if escalations else ["gate-blocked"])
    else:
        verdict, codes = "done", []
    out.sort(key=lambda d: ((d["unit"] is None), d["unit"] or "", d["action"]))
    return {
        "scope": scope,
        "session": {"verdict": verdict, "reason_codes": codes, "progress": progress, "policy": pol},
        "decisions": out,
        "start": started,
        "escalations": escalations,
    }


def _alts(
    alternatives_for: Callable[[dict[str, Any], str | None], list[dict[str, Any]]] | None,
    unit: dict[str, Any],
    current: str | None = None,
) -> list[dict[str, Any]]:
    if alternatives_for is None:
        return []
    return alternatives_for(unit, current or unit.get("tool"))[:MAX_ALTERNATIVES]


def _fresh_worker(load: dict[int, int], previous: int | None, pool_size: int) -> int | None:
    candidates = [w for w in range(1, pool_size + 1) if w != previous]
    if not candidates:
        return previous
    return min(candidates, key=lambda w: (load[w], w))


def _blocker(
    index: int, units: list[dict[str, Any]], state: dict[str, str], tools: dict[str, Any], sequential: bool
) -> tuple[str, str] | None:
    unit = units[index]
    if sequential:
        for earlier in units[:index]:
            if (earlier.get("wave") or 0) >= (unit.get("wave") or 0):
                continue  # lanes of one step run side by side
            if state[earlier["id"]] not in ("ok", "accepted", "skipped"):
                code = "gate-failed" if state[earlier["id"]] in ("exhausted", "parked") else "gate-pending"
                return code, (f"held: earlier step {earlier['id']} has not passed ({state[earlier['id']]})")
        return None
    for earlier in units[:index]:
        if tools[earlier["id"]] == tools[unit["id"]] and state[earlier["id"]] in (
            "pending",
            "running",
            "retry-ready",
            "exhausted",
        ):
            return "same-tool-predecessor", (
                f"held: unit {earlier['id']} holds the {tools[unit['id']]} run slot until it settles"
            )
    return None


def make_alternatives(
    repo: Path, registry: dict[str, Any]
) -> Callable[[dict[str, Any], str | None], list[dict[str, Any]]]:
    """Ranked, bindable alternative subcommands for a unit's task text."""
    suite_route = _load_sibling("suite_route")
    fanout = _load_sibling("fanout_dispatch")
    by_name = fanout.tool_registry.tools_by_name(registry)

    def alternatives(unit: dict[str, Any], current: str | None) -> list[dict[str, Any]]:
        text = unit.get("task") or ""
        if not text:
            return []
        scores = suite_route.route_with_selection(text).get("scores", [])
        rows = []
        for row in scores:
            name = row["entry"]
            if name == current or name not in by_name or row["score"] < suite_route.CONFIDENCE_THRESHOLD:
                continue
            probe = {"id": unit["id"], "task": text, "tool": name, "verify": None}
            try:
                bound = fanout.resolve_binding(repo, registry, probe, by_name)
            except fanout.FanoutError:
                continue
            if bound["status"] == "bound":
                rows.append({"tool": name, "score": row["score"]})
        return rows

    return alternatives


def record(repo: Path, scope: str, result: dict[str, Any]) -> dict[str, Any]:
    """Mirror decisions into the fabric; identical decisions dedupe."""
    published = duplicates = 0
    for decision in result["decisions"]:
        if decision["action"] == "wait":
            continue
        text = f"{decision['action']}: {decision['rationale']}"
        out = fabric.publish(
            repo,
            scope,
            "decision",
            text,
            unit=decision["unit"],
            tool=decision["tool"],
            workbooks=decision["workbooks"],
            data=_compact(decision),
        )
        published += 1 if out["published"] else 0
        duplicates += 1 if out["duplicate"] else 0
    return {"published": published, "duplicates": duplicates}


def _compact(decision: dict[str, Any]) -> dict[str, Any]:
    # Free text here is only evidence and the override's by/note, all clipped.
    # The rest is bounded: fixed codes and actions, counters, and at most
    # MAX_ALTERNATIVES registry names. Rationale goes into the entry text.
    keep = {
        k: decision[k]
        for k in (
            "schema_version",
            "action",
            "reason_codes",
            "worker",
            "fresh_worker",
            "alternatives",
            "override",
            "progress",
        )
    }
    keep["evidence"] = [_clip(e) for e in decision["evidence"][:2]]
    override = keep["override"]
    if override is not None:
        note = override["note"]
        keep["override"] = dict(override, by=_clip(override["by"]), note=None if note is None else _clip(note))
    return keep


def _clip(text: str) -> str:
    """Scrub, then truncate to ``MAX_RECORD_TEXT`` bytes of encoded JSON."""
    # Scrub first: cutting a credential in half would hide it from the patterns.
    # Slicing is by code point, so no escape is ever split, and the loop below
    # runs fewer than MAX_RECORD_TEXT times.
    clipped = fabric.clean_text(text)[:MAX_RECORD_TEXT]
    while len(json.dumps(clipped)) - 2 > MAX_RECORD_TEXT:
        clipped = clipped[:-1]
    return clipped


def plan_from_stack(
    repo: Path, stack_id: str, now: str, registry_path: str | None = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Plan, breaker view and step units for one workflow stack."""
    stack_mod = _load_sibling("workflow_stack")
    try:
        plan = stack_mod.plan_stack(repo, stack_id, registry_path=registry_path)
        spec = plan["breaker"]
        state = stack_mod.load_breaker(repo / stack_mod.STATE_REL, stack_id)
        check = stack_mod.check_breaker(spec, state, now)
    except stack_mod.StackError as exc:
        raise SteerError(str(exc)) from exc
    units = []
    for step in plan["steps"]:
        lanes = step.get("lanes") or []
        units.append(
            {
                "id": f"step{step['index']}",
                "tool": step["tool"],
                "status": "bound",
                "wave": step["index"],
                "worker": 1 if lanes else None,
                "workbooks": step["workbooks"],
                "task": step["role"],
            }
        )
        for number, lane in enumerate(lanes, start=1):
            units.append(
                {
                    "id": f"step{step['index']}-l{number}",
                    "tool": lane["tool"],
                    "status": "bound",
                    "wave": step["index"],
                    "worker": number + 1,
                    "workbooks": lane["workbooks"],
                    "task": step["role"],
                }
            )
    width = max((1 + len(step.get("lanes") or []) for step in plan["steps"]), default=1)
    steering_plan = {"pool_size": width, "sequential": True, "units": units}
    breaker = {"state": "closed" if check["allowed"] else "open", "retry_at": check["retry_at"]}
    return steering_plan, breaker


def explain(repo: Path, scope: str, unit: str | None = None, limit: int = 100) -> dict[str, Any]:
    found = fabric.query(repo, scope, kind="decision", unit=unit, origin="core", limit=limit)
    rows = [
        {"seq": e["seq"], "ts": e["ts"], "unit": e["unit"], "tool": e["tool"], "text": e["text"], "data": e.get("data")}
        for e in found["entries"]
    ]
    return {"scope": scope, "decisions": rows, "total": found["total"]}


def self_test() -> int:
    failures: list[str] = []

    def expect(cond: object, label: str) -> None:
        print(f"{'PASS' if cond else 'FAIL'}: {label}")
        if not cond:
            failures.append(label)

    def unit(uid: str, tool: str, wave: int = 1, worker: int = 1, status: str = "bound") -> dict[str, Any]:
        return {
            "id": uid,
            "tool": tool,
            "status": status,
            "wave": wave,
            "worker": worker,
            "workbooks": [f"pb/{tool}.md"],
            "task": f"do {uid}",
        }

    plan = {
        "pool_size": 3,
        "units": [unit("u1", "alpha"), unit("u2", "beta", worker=2), unit("u3", "alpha", wave=2, worker=1)],
    }
    first = steer(plan, {}, scope="t")
    acts = {d["unit"]: d["action"] for d in first["decisions"]}
    expect(
        acts == {"u1": "proceed", "u2": "proceed", "u3": "hold"},
        "same-subcommand successor is held until the first settles",
    )
    expect(first["session"]["verdict"] == "continue", "session continues")
    failed = steer(plan, {"u1": {"status": "failed", "attempts": 1, "reason": "exit 1"}}, scope="t")
    retry = next(d for d in failed["decisions"] if d["unit"] == "u1")
    expect(
        retry["action"] == "retry" and retry["worker"] != 1 and retry["fresh_worker"],
        "failure retries on a fresh worker",
    )
    spent = steer(plan, {"u1": {"status": "failed", "attempts": 2, "reason": "exit 1"}}, scope="t")
    expect(any(d["unit"] == "u1" and d["action"] == "escalate" for d in spent["decisions"]), "spent budget escalates")
    again = steer(plan, {"u1": {"status": "failed", "attempts": 1, "reason": "exit 1"}}, scope="t")
    expect(json.dumps(failed, sort_keys=True) == json.dumps(again, sort_keys=True), "steering is deterministic")
    halted = steer(plan, {}, scope="t", breaker={"state": "open"})
    expect(halted["session"]["verdict"] == "halt", "open breaker halts")
    refused = steer(plan, {}, scope="t", breaker={"state": "open"}, overrides=[{"action": "resume", "by": "human"}])
    expect(
        any(d["action"] == "refused" for d in refused["decisions"]) and refused["session"]["verdict"] == "halt",
        "resume cannot override an open breaker",
    )
    if failures:
        print(f"self-test FAILED: {len(failures)} check(s)", file=sys.stderr)
        return 1
    print("self-test OK")
    return 0


def _error(message: str) -> None:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)


def _read_json(path: str) -> Any:
    try:
        text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
        return json.loads(text)
    except (OSError, ValueError) as exc:
        raise SteerError(f"cannot read {path}: {exc}") from exc


def _policy_arg(value: str | None) -> Any:
    if value is None:
        return None
    return json.loads(value) if value.lstrip().startswith("{") else _read_json(value)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="session_steer.py", description=__doc__.split("\n", 1)[0])
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    steer_p = sub.add_parser("steer")
    steer_p.add_argument("--plan", required=True)
    steer_p.add_argument("--scope", required=True)
    steer_p.add_argument("--results")
    steer_p.add_argument("--overrides")
    steer_p.add_argument("--breaker")
    steer_p.add_argument("--policy")
    steer_p.add_argument("--registry")
    stack_p = sub.add_parser("from-stack")
    stack_p.add_argument("--stack", required=True)
    stack_p.add_argument("--scope", required=True)
    stack_p.add_argument("--now", required=True)
    stack_p.add_argument("--registry")
    stack_p.add_argument("--results")
    stack_p.add_argument("--overrides")
    stack_p.add_argument("--policy")
    exp = sub.add_parser("explain")
    exp.add_argument("--scope", required=True)
    exp.add_argument("--unit")
    exp.add_argument("--limit", type=int, default=100)
    for p in (steer_p, stack_p, exp):
        p.add_argument("--repo", default=".")
    for p in (steer_p, stack_p):
        p.add_argument("--record", action="store_true")
    return parser


def _run(args: argparse.Namespace, repo: Path) -> tuple[dict[str, Any], int]:
    if args.command == "explain":
        return explain(repo, args.scope, args.unit, args.limit), 0
    results = _read_json(args.results) if args.results else None
    overrides = _read_json(args.overrides) if args.overrides else None
    policy = _policy_arg(args.policy)
    fanout = _load_sibling("fanout_dispatch")
    try:
        registry = fanout.load_registry(args.registry or fanout.DEFAULT_REGISTRY)
    except fanout.FanoutError as exc:
        raise SteerError(str(exc)) from exc
    tools_set = set(fanout.tool_registry.tools_by_name(registry))
    breaker: dict[str, Any] | None
    if args.command == "from-stack":
        plan, breaker = plan_from_stack(repo, args.stack, args.now, args.registry)
        alternatives = None
    else:
        plan = _read_json(args.plan)
        breaker = _read_json(args.breaker) if args.breaker else None
        alternatives = make_alternatives(repo, registry)
    result = steer(
        plan,
        results,
        scope=args.scope,
        breaker=breaker,
        overrides=overrides,
        policy=policy,
        registry_tools=tools_set,
        alternatives_for=alternatives,
    )
    if args.record:
        result = dict(result, recorded=record(repo, args.scope, result))
    return result, EXIT[result["session"]["verdict"]]


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.command is None:
        parser.print_usage(sys.stderr)
        return 2
    try:
        payload, code = _run(args, Path(args.repo).resolve())
    except (OSError, ValueError, SteerError, fabric.FabricError) as exc:
        _error(str(exc))
        return 2
    print(json.dumps(payload, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
