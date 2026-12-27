#!/usr/bin/env python3
"""Single-entrypoint /gsd-poteto phase run (v20, stdlib only).

One call drives the outstanding phases of ROADMAP.md through the Core steps
in order, with no manual step between them::

    preflight -> per phase:
        pre-discuss attachments
        -> worker step (the phase's discuss/plan/execute/audit work)
        -> post-plan attachments -> post-execute attachments
        -> phase-audit attachments
        -> verification gate (agentic_verify)
        -> issue sync (Linear issue + Notion mirror)
        -> PR ensure + merge (pr_merge)
        -> complete

Phase lifecycle is the persisted phase graph (``phase_graph``,
``.gsd/_graph/flow.jsonl``): node ``phase/<key>`` carries the phase, node
``worker/<key>`` its worker attempts, and a phase status is derived from its
node. Blocked phases are gated, failed or waiting ones held, and a phase
lands only on evidence. Step records live in ``.gsd/_flow/run.json`` (atomic
write); re-running adopts the existing PR / issues / Notion pages (the v18
modules key on stable identity) and never duplicates a PR or an evidence id.
One run at a time holds ``.gsd/_flow/run.lock``.

Rules:
- Preflight runs first and is read-only; any failure stops the run before a
  mutation (exit 1).
- A milestone with no outstanding phase is a clean no-op (exit 0, no state
  written).
- A phase completes only with a passing verification gate for the current
  phase digest. No agentic_verify state for a phase is an unverified phase
  (exit 5), never a silent complete.
- A verification block the human answers ``accept`` lands the phase as
  ``partial`` with the answer as evidence; ``retry`` grants one more attempt.
- A blocked (HITL) phase pauses the run (exit 3) at the recorded point; the
  next run resumes from that point once the human answered (hitl_queue).
- Linear/Notion outage is degraded: the pending sync is recorded and the
  phase work continues.
- A worker step failure is classified by phase_loop: transient retries are
  bounded, deterministic escalates with the evidence, blocked_on_human
  routes to HITL, config stops the run.
- The worker step is supplied by the caller (a ``work`` callable receiving
  the phase dict and returning ``(exit_code, payload)``) so the orchestrator
  and tests can inject it. Without a callable (the CLI) the phase is held
  ``awaiting_worker`` with a work order (exit 3) until ``report`` records the
  work as done, which needs recorded verification evidence.

Exit codes (core_contract module "poteto_flow"): 0 ok, 1 findings, 2 usage,
3 blocked, 5 verification_failed.
CLI::

    python3 poteto_flow.py status [--root PATH]
    python3 poteto_flow.py run [--root PATH] [--goal TEXT] [--milestone KEY]
                              [--from N] [--to N] [--skip-gh]
                              [--require-env NAME ...]
    python3 poteto_flow.py report --phase KEY [--root PATH]
    python3 poteto_flow.py --self-test
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, TypeVar, cast

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

if TYPE_CHECKING:
    # Annotation-only names: `from __future__ import annotations` above keeps
    # them unevaluated; at runtime the module is loaded by path.
    from phase_graph import Node, PhaseGraph

_T = TypeVar("_T")

SCHEMA_VERSION = 1
FLOW_DIR = (".gsd", "_flow")
FLOW_FILE = "run.json"
EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_BLOCKED = 3
EXIT_VERIFICATION = 5
MAX_TITLE_CHARS = 140
CANARY_ENV = "GSD_CANARY"
OUTSTANDING_RE = re.compile(r"^\s*-\s*\[\s\]\s*Phase\s+(\d+)\b\s*[:\-–—]?\s*(.*)$")
SLUG_RE = re.compile(r"[^a-z0-9]+")
PHASE_STATUSES = (
    "not_started",
    "in_progress",
    "awaiting_worker",
    "blocked_hitl",
    "verification_failed",
    "worker_failed",
    "complete",
    "partial",
)
LANDED_STATUSES = ("complete", "partial")
HOLD_STATUSES = ("awaiting_worker", "verification_failed", "worker_failed")
GRAPH_NAME = "flow"
GATE_POINT = "verification gate"
SYNC_STATUS = {
    "not_started": "not_started",
    "in_progress": "in_progress",
    "blocked_hitl": "blocked_hitl",
    "verification_failed": "verification_failed",
    "worker_failed": "verification_failed",
    "awaiting_worker": "in_progress",
    "complete": "complete",
    "partial": "complete",
}
POINT_ORDER = ("pre-discuss", "post-plan", "post-execute", "phase-audit")

_MODULES: dict[str, ModuleType] = {}


class FlowError(ValueError):
    """Invalid input or unreadable state."""


def _module(tag: str, filename: str) -> ModuleType:
    if tag in _MODULES:
        return _MODULES[tag]
    path = Path(__file__).resolve().parent / filename
    spec = importlib.util.spec_from_file_location(tag, path)
    if spec is None or spec.loader is None:
        raise FlowError(f"cannot load {filename} at {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    _MODULES[tag] = module
    return module


def _contract() -> ModuleType:
    return _module("flow_core_contract", "core_contract.py")


def _preflight() -> ModuleType:
    return _module("flow_preflight", "preflight.py")


def _phase_loop() -> ModuleType:
    return _module("flow_phase_loop", "phase_loop.py")


def _agentic_verify() -> ModuleType:
    return _module("flow_agentic_verify", "agentic_verify.py")


def _hitl_queue() -> ModuleType:
    return _module("flow_hitl_queue", "hitl_queue.py")


def _phase_graph() -> ModuleType:
    return _module("flow_phase_graph", "phase_graph.py")


def _graph(root: str | Path) -> PhaseGraph:
    graph: PhaseGraph = _phase_graph().PhaseGraph(root, GRAPH_NAME)
    return graph


def _lock(root: str | Path) -> AbstractContextManager[None]:
    return fsio.locked(Path(root).joinpath(*FLOW_DIR) / "run.lock", blocking=False)


def _substrate_health() -> ModuleType:
    return _module("substrate_health", "substrate_health.py")


def _substrate_phase_entry() -> ModuleType:
    return _module("substrate_phase_entry", "substrate_phase_entry.py")


def _substrate_failures() -> ModuleType:
    return _module("substrate_failures", "substrate_failures.py")


def _substrate_diff_risk() -> ModuleType:
    return _module("substrate_diff_risk", "substrate_diff_risk.py")


def _substrate_replay() -> ModuleType:
    return _module("substrate_replay", "substrate_replay.py")


def _substrate_dependencies() -> ModuleType:
    return _module("substrate_dependencies", "substrate_dependencies.py")


def _substrate_programme() -> ModuleType:
    return _module("substrate_programme", "substrate_programme.py")


def _substrate_subgraph() -> ModuleType:
    return _module("substrate_subgraph", "substrate_subgraph.py")


def _issue_sync() -> ModuleType:
    return _module("flow_issue_sync", "issue_sync.py")


def _pr_merge() -> ModuleType:
    return _module("flow_pr_merge", "pr_merge.py")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _scrub(text: _T, canary: str | None) -> _T:
    """Mask secret-shaped values and the env canary before persisting."""
    if not isinstance(text, str):
        return text
    redacted: _T = _contract().redact(text, canary=canary)
    return redacted


def _state_path(root: str | Path) -> Path:
    return Path(root).joinpath(*FLOW_DIR) / FLOW_FILE


def load_state(root: str | Path) -> dict[str, Any]:
    path = _state_path(root)
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "phases": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise FlowError(f"flow state unreadable: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise FlowError("flow state has unknown schema_version")
    if not isinstance(data.get("phases"), dict):
        raise FlowError("flow state field 'phases' must be an object")
    return _overlay(root, data)


def _node_status(node: Node) -> str | None:
    """The phase status a graph node stands for (None: nothing recorded)."""
    if not node.history:
        return None
    if node.state == "landed":
        return "partial" if cast(str, node.evidence_ref).startswith("hitl:") else "complete"
    if node.state == "gated":
        return "blocked_hitl"
    if node.state == "held" and node.hold_kind in HOLD_STATUSES:
        return node.hold_kind
    return "not_started" if node.state == "proposed" else "in_progress"


def _overlay(root: str | Path, data: dict[str, Any]) -> dict[str, Any]:
    """Derive every recorded phase status from the graph, its authority."""
    try:
        nodes = _graph(root).fold()
    except _phase_graph().GraphError as exc:
        raise FlowError(str(exc)) from exc
    for key, record in data["phases"].items():
        node = nodes.get(f"phase/{key}")
        status_ = _node_status(node) if node else None
        if status_ and isinstance(record, dict):
            record["status"] = status_
    return data


def save_state(root: str | Path, state: dict[str, Any]) -> None:
    fsio.atomic_write(_state_path(root), json.dumps(state, sort_keys=True, indent=2) + "\n", fsync_dir=True)


def phase_key(number: int, title: str) -> str:
    slug = SLUG_RE.sub("-", str(title).lower()).strip("-")[:44].strip("-")
    return f"{number}-{slug}" if slug else str(number)


def discover_phases(root: str | Path) -> list[dict[str, Any]]:
    """Outstanding (unchecked) phases from ROADMAP.md in roadmap order."""
    path = Path(root).joinpath(".planning", "ROADMAP.md")
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise FlowError(f"ROADMAP.md unreadable: {exc}") from exc
    phases: list[dict[str, Any]] = []
    seen: set[int] = set()
    for line in text.splitlines():
        match = OUTSTANDING_RE.match(line)
        if not match:
            continue
        number = int(match.group(1))
        if number in seen:
            continue
        seen.add(number)
        title = match.group(2).strip().strip("-–— ").strip()
        if not title:
            title = f"Phase {number}"
        phases.append({"number": number, "title": title[:MAX_TITLE_CHARS], "phase_key": phase_key(number, title)})
    return phases


def _phase_record(state: dict[str, Any], phase: dict[str, Any]) -> dict[str, Any]:
    key = phase["phase_key"]
    record = state["phases"].get(key)
    if not isinstance(record, dict):
        record = {"phase_key": key, "status": "not_started", "points": {}}
        state["phases"][key] = record
    record.setdefault("points", {})
    record["number"] = phase["number"]
    record["title"] = phase["title"]
    if record.get("status") not in PHASE_STATUSES:
        record["status"] = "not_started"
    return record


def _phase_view(state: dict[str, Any], phase: dict[str, Any]) -> dict[str, Any]:
    key = phase["phase_key"]
    record = state["phases"].get(key) or {}
    return {
        "phase_key": key,
        "number": phase["number"],
        "title": phase["title"],
        "status": record.get("status", "not_started"),
        "blocked_reason": record.get("blocked_reason"),
    }


def sync_items(
    milestone_key: str,
    phase: dict[str, Any],
    record: dict[str, Any],
    *,
    milestone_title: str = "gsd-pstack",
    pr_ref: str | None = None,
) -> dict[str, Any]:
    """The issue_sync items payload for one phase and its milestone."""
    status = SYNC_STATUS.get(record.get("status", "not_started"), "not_started")
    item = {"key": phase["phase_key"], "title": phase["title"], "status": status}
    if status in ("blocked_hitl", "verification_failed"):
        item["blocked_reason"] = record.get("blocked_reason") or "phase is blocked"
    if pr_ref:
        item["pr_ref"] = pr_ref
    return {"milestone": {"key": milestone_key, "title": milestone_title, "status": "in_progress"}, "phases": [item]}


def _pr_question(phase_key_: str, pending: dict[str, Any] | None, reason: str, canary: str | None) -> dict[str, Any]:
    statement = "Phase %s verification is blocked" % phase_key_
    context = reason or "verification needs a human decision"
    if isinstance(pending, dict):
        if isinstance(pending.get("statement"), str) and pending["statement"].strip():
            statement = pending["statement"]
        ids = pending.get("evidence_ids")
        if isinstance(ids, list) and ids:
            context = "evidence: " + ", ".join(str(i) for i in ids)
    # Scrubbed before truncating: a cut secret no longer matches its pattern.
    return {
        "scope": f"phase:{phase_key_}",
        "statement": _scrub(statement, canary)[:500],
        "context": _scrub(context, canary)[:2000],
        "recommended": "retry",
        "options": [
            {"key": "retry", "label": "Retry the claim once more", "consequence": "the worker records new evidence"},
            {"key": "accept", "label": "Accept the risk", "consequence": "the phase is recorded partial"},
        ],
    }


def _retry_question(phase_key_: str, reason: str, canary: str | None) -> dict[str, Any]:
    """Fallback for a block outside the verification gate (no risk to accept)."""
    return {
        "scope": f"phase:{phase_key_}",
        "statement": "Phase %s is blocked" % phase_key_,
        "context": _scrub(reason or "the phase needs a human decision", canary)[:2000],
        "recommended": "retry",
        "options": [
            {"key": "retry", "label": "Retry", "consequence": "the blocked step runs again"},
            {"key": "retry_fixed", "label": "Retry, cause fixed by hand", "consequence": "the blocked step runs again"},
        ],
    }


def _phase_digest(root: str | Path, key: str) -> tuple[str | None, str]:
    """(current content digest, "") or (None, why it cannot be computed)."""
    av = _agentic_verify()
    try:
        vstate = av.load_state(root, key) or {}
        digest: str = av.compute_digest(root, key, vstate.get("changed_files") or ())
    except (av.VerifyError, OSError) as exc:
        return None, str(exc)
    return digest, ""


def _block_phase(
    root: str | Path,
    contract: ModuleType,
    key: str,
    record: dict[str, Any],
    *,
    reason: str,
    question: dict[str, Any] | None = None,
    point: str = GATE_POINT,
    now: str | None = None,
    canary: str | None = None,
    save: Callable[[], None],
) -> None:
    """Gate the phase node on a fresh HITL question and pause the queue."""
    hq = _hitl_queue()
    scope = f"phase:{key}"
    candidate: dict[str, Any] | None = None
    if isinstance(question, dict):
        candidate = dict(question)
        candidate["scope"] = scope
    if candidate is None or hq.validate_question(candidate):
        candidate = _retry_question(key, reason, canary)
    base_statement = str(candidate.get("statement") or "Phase blocked")
    if isinstance(candidate.get("context"), str):
        candidate["context"] = _scrub(candidate["context"], canary)[:2000]
    options = candidate.get("options")
    if isinstance(options, list):
        cleaned = []
        for item in options:
            if isinstance(item, dict):
                row = dict(item)
                for field in ("label", "consequence"):
                    if isinstance(row.get(field), str):
                        row[field] = _scrub(row[field], canary)
                cleaned.append(row)
            else:
                cleaned.append(item)
        candidate["options"] = cleaned
    # The first block number whose question nobody has answered: an answer is
    # never reused (even by a lost record), and a question left open by a run
    # that died before saving is asked again rather than orphaned.
    # A corrupt queue raises HitlError out of the run, before the graph moves.
    answered = hq.queue_state(root)["answers"]
    blocks = max(int(record.get("blocks") or 0), 1)
    while True:
        candidate["statement"] = _scrub(f"[block {blocks}] {base_statement}", canary)[:500]
        if hq.question_key(scope, candidate["statement"], candidate["options"]) not in answered:
            break
        blocks += 1
    record["blocks"] = blocks
    record["blocked_reason"] = candidate["statement"]
    record["hitl_scope"] = scope
    record["hitl_point"] = point
    # Nothing answered about an earlier block carries over to this one.
    record.pop("blocked_digest", None)
    record.pop("hitl_answers", None)
    record.pop("hitl_key", None)
    record.pop("hitl_error", None)
    graph = _graph(root)
    code, enq = hq.enqueue(root, candidate, now=now)
    if code != hq.EXIT_OK:
        # No question to answer: hold, so the next run retries and asks again.
        record["status"] = "verification_failed"
        record["hitl_error"] = "enqueue failed: " + "; ".join(enq.get("findings") or [])
        graph.hold(f"phase/{key}", record["hitl_error"], kind=record["status"])
        return
    record["hitl_key"] = enq.get("key")
    if point == GATE_POINT:  # bound only to a question that was really asked
        record["blocked_digest"] = _phase_digest(root, key)[0]
    code, payload = hq.pause(root, scope, point, now=now)
    if code != hq.EXIT_OK:
        record["hitl_error"] = payload.get("error") or payload.get("status")
    # Saved before the gate, so a gated node never points at an older question.
    save()
    node = graph.node(f"phase/{key}")
    if node.hold_origin == "gated":
        # Held because an earlier question could not be queued: the gate
        # reopens only now that there is one.
        graph.send(f"phase/{key}", "RESUME", note=candidate["statement"])
    elif node.state != "gated":  # an open gate stays open
        graph.activate(f"phase/{key}")
        graph.send(f"phase/{key}", "GATE", note=candidate["statement"])
    record["status"] = "blocked_hitl"


def _recover_block(root: str | Path, key: str, record: dict[str, Any]) -> None:
    """Point a gated phase whose record was lost back at its queued question."""
    queue = _hitl_queue().queue_state(root)
    scope = f"phase:{key}"
    pauses = [item for item in queue["pauses"] if item.get("scope") == scope]
    if not pauses:
        return
    pending = set(pauses[-1].get("pending_keys") or ())
    # Only the newest pause's questions, the last asked winning. The record has
    # no blocked_digest, so an "accept" on a recovered block asks again.
    for question_key, question in queue["questions"].items():  # in ask order
        if question_key in pending:
            record.update(
                {
                    "hitl_key": question_key,
                    "hitl_scope": scope,
                    "hitl_point": pauses[-1].get("point"),
                    "blocked_reason": question.get("statement"),
                }
            )


def _resume_blocked(root: str | Path, key: str, record: dict[str, Any]) -> dict[str, Any] | None:
    """The human's decision on this block (and verify resumed), else None."""
    hq = _hitl_queue()
    av = _agentic_verify()
    scope = record.get("hitl_scope") or f"phase:{key}"
    question_key = record.get("hitl_key")
    queue = hq.queue_state(root)
    answer = queue["answers"].get(question_key) if question_key else None
    if answer is None or hq.open_questions(queue, scope=scope):
        return None
    option = answer.get("option")
    point = record.get("hitl_point")
    if point is None and (record.get("verification") or {}).get("exit_code") == EXIT_BLOCKED:
        point = GATE_POINT  # blocked before the point was recorded
    at_gate = point == GATE_POINT
    answers = [{"key": question_key, "option": option}]
    note = f"human: {question_key}->{option}"
    # Only a person can accept unverified work; a precedent answer retries.
    if at_gate and option == "accept" and answer.get("source") == "human":
        return {"answers": answers, "note": note, "accepted": question_key, "redo_worker": False}
    # A block at an attachment seam came after the worker: its work stands.
    redo_worker = point in (None, "worker", GATE_POINT)
    if redo_worker:
        try:
            vstate = av.load_state(root, key)
        except av.VerifyError:
            return None
        if vstate is not None and vstate.get("status") in ("blocked_hitl", "verification_failed"):
            code, _payload = av.resume(
                root, key, note=note, extra_attempts=1 if at_gate and option in ("retry", "accept") else 0
            )
            if code != av.EXIT_OK:
                return None
    return {"answers": answers, "note": note, "accepted": None, "redo_worker": redo_worker}


def _merge_pending(record: dict[str, Any]) -> bool:
    if record.get("status") not in LANDED_STATUSES:
        return False
    if record.get("merge_ok") or record.get("merge_restore_failed"):
        return False
    if record.get("pr_configured"):
        return True
    merge = record.get("merge")
    return isinstance(merge, dict) and merge.get("exit_code") not in (0, None)


def _sync_pending(record: dict[str, Any]) -> bool:
    if record.get("status") not in LANDED_STATUSES:
        return False
    sync = record.get("sync")
    if not isinstance(sync, dict):
        return bool(record.get("sync_required"))  # died before syncing
    return int(sync.get("pending") or 0) > 0 or sync.get("exit_code") not in (0, 3, None)


def _run_phase(
    root: str | Path, phase: dict[str, Any], state: dict[str, Any], *, context: dict[str, Any], now: str | None = None
) -> tuple[int, dict[str, Any]]:
    """Drive one phase through attachments -> worker -> gate -> sync -> PR."""
    contract = _contract()
    pl = _phase_loop()
    av = _agentic_verify()
    key = phase["phase_key"]
    number = phase["number"]
    record = _phase_record(state, phase)
    if context.get("pr_client") is not None:
        record["pr_configured"] = True
    if context.get("linear") is not None and context.get("notion") is not None:
        record["sync_required"] = True
    result: dict[str, Any] = {
        "phase_key": key,
        "number": number,
        "title": phase["title"],
        "status": record["status"],
        "steps": [],
    }
    previous = record["status"]
    landed = previous in LANDED_STATUSES
    if landed and not _merge_pending(record) and not _sync_pending(record):
        result["steps"].append({"step": "resume", "status": "already_complete"})
        return EXIT_OK, result
    canary = context.get("canary")
    graph = _graph(root)
    node_id = f"phase/{key}"
    worker_id = f"worker/{key}"

    def persist() -> None:
        record["updated_at"] = now or _now()
        save_state(root, state)

    def land_accepted(hitl_key: str) -> None:
        nonlocal landed
        evidence = "hitl:%s" % hitl_key
        graph.land(node_id, evidence)
        if graph.node(worker_id).history:
            graph.land(worker_id, evidence)
        record["status"] = "partial"
        landed = True

    def hold(kind: str, reason: str) -> None:
        """Hold the phase node; a landed phase keeps its status."""
        record["blocked_reason"] = reason
        result.update({"status": kind, "blocked_reason": reason})
        if not landed:
            graph.hold(node_id, reason, kind=kind)
            record["status"] = kind
        persist()

    node = graph.node(node_id)
    if node.state == "gated":
        # A gate is pending even when run.json no longer records it.
        if not record.get("hitl_key"):
            _recover_block(root, key, record)
        previous = record["status"] = "blocked_hitl"
    if node.hold_origin == "gated" or (
        node.state == "gated" and record.get("hitl_key") not in _hitl_queue().queue_state(root)["questions"]
    ):
        # A gate with no queued question (the ask failed, or the queue was
        # lost). Nothing runs, and the gate stays shut, until one is queued.
        # With the record lost the point is unknown, so it offers a retry only.
        point = record.get("hitl_point") or "worker"
        reason = record.get("blocked_reason") or "the question about this block could not be queued"
        question = _pr_question(key, None, reason, canary) if point == GATE_POINT else None
        _block_phase(
            root,
            contract,
            key,
            record,
            reason=reason,
            question=question,
            point=point,
            now=now,
            canary=canary,
            save=persist,
        )
        persist()
        result.update({"status": record["status"], "blocked_reason": record["blocked_reason"]})
        result["steps"].append({"step": "resume", "status": "asked_again"})
        return EXIT_BLOCKED, result
    accepted_risk = record.get("accepted_risk") or {}
    if previous == "blocked_hitl":
        resumed = _resume_blocked(root, key, record)
        if resumed is None:
            result["status"] = "blocked_hitl"
            result["blocked_reason"] = record.get("blocked_reason")
            result["steps"].append({"step": "resume", "status": "still_blocked"})
            return EXIT_BLOCKED, result
        digest = None
        if resumed["accepted"]:
            digest, problem = _phase_digest(root, key)
            if digest is None:
                # Not a content change: the record and the answer are kept, and
                # the answer is judged once the content can be read.
                result.update(
                    {
                        "status": "blocked_hitl",
                        "blocked_reason": _scrub(f"the accepted risk cannot be checked: {problem}", canary),
                    }
                )
                result["steps"].append({"step": "resume", "status": "digest_unavailable"})
                return EXIT_BLOCKED, result
        reason = record.pop("blocked_reason", None) or "blocked"
        record["hitl_answers"] = resumed["answers"]
        result["steps"].append({"step": "resume", "status": "answered"})
        if resumed["accepted"]:
            if digest != record.get("blocked_digest"):
                reason = (
                    "phase content changed after the risk question was asked"
                    if record.get("blocked_digest")
                    else "no content digest was recorded with the risk question"
                )
                _block_phase(
                    root,
                    contract,
                    key,
                    record,
                    reason=reason,
                    question=_pr_question(key, None, reason, canary),
                    point=GATE_POINT,
                    now=now,
                    canary=canary,
                    save=persist,
                )
                persist()
                result.update({"status": "blocked_hitl", "blocked_reason": record["blocked_reason"]})
                return EXIT_BLOCKED, result
            record["accepted_risk"] = {"key": resumed["accepted"], "phase_digest": digest}
        elif resumed["redo_worker"]:
            record.pop("worker", None)
        # Saved before the graph moves: the record stays blocked, so a crash
        # replays this answer; the accepted-risk branch below finishes a landing.
        persist()
        node_state = graph.node(node_id).state
        # "landed": an accepted risk whose run died before saving the record.
        if node_state not in ("gated", "landed"):
            # A block recorded before this graph existed, or a replay.
            graph.activate(node_id)
            graph.send(node_id, "GATE", note=reason)
        if resumed["accepted"]:
            land_accepted(resumed["accepted"])
        else:
            # Before the approval, so no crash leaves a worker that reads as done.
            if resumed["redo_worker"]:
                graph.repropose(worker_id, note=resumed["note"])
            graph.send(node_id, "GATE_APPROVE", note=resumed["note"])
    # A crash inside land_accepted arrives here, not above: _overlay derives
    # ``previous`` from the graph, which has left "gated" once GATE_APPROVE is
    # written.
    elif (
        not landed
        and record.get("hitl_key")
        and accepted_risk.get("key") == record["hitl_key"]
        and accepted_risk.get("phase_digest")
        # An uncomputable digest is held below, not treated as changed content.
        and (replay := _phase_digest(root, key))[0] in (None, accepted_risk["phase_digest"])
    ):
        # Died between approval and landing.
        digest, problem = replay
        if digest is None:
            # Going on would ask again and drop the answer.
            hold("verification_failed", _scrub(f"the accepted risk cannot be checked: {problem}", canary))
            result["steps"].append({"step": "resume", "status": "digest_unavailable"})
            return EXIT_VERIFICATION, result
        land_accepted(record["hitl_key"])
    elif previous == "worker_failed" and graph.node(worker_id).state not in ("gated", "landed"):
        graph.repropose(worker_id, note="operator re-run")

    if not landed:
        graph.activate(node_id)
        record["status"] = "in_progress"
        record.pop("blocked_reason", None)
    record["updated_at"] = now or _now()

    def dispatch_point_once(point: str) -> int:
        done = record["points"].get(point, {}).get("done")
        if done is True:
            result["steps"].append({"step": point, "status": "already_recorded"})
            return EXIT_OK
        code: int
        code, payload = pl.dispatch_point(root, point, goal=context.get("goal") or phase["title"], phase=number)
        record["points"][point] = {
            "status": payload.get("status"),
            "exit_code": code,
            "attachments": [
                {
                    "subcommand": item.get("subcommand"),
                    "status": item.get("status"),
                    "skills": item.get("skills") or [],
                    "workbooks": item.get("workbooks") or [],
                }
                for item in payload.get("attachments") or []
            ],
            "skipped": payload.get("skipped") or [],
            "done": code == EXIT_OK,
        }
        result["steps"].append({"step": point, "status": payload.get("status"), "exit_code": code})
        persist()
        return code

    def substrate_seam(point: str) -> bool:
        """C1b: True when Substrate advises halting this loop at this seam; the phase is then blocked through HITL. A seam the human answered passes once."""
        if record["points"].get(point, {}).get("done") is True:
            return False
        if record.get("substrate_halt") == point:
            record.pop("substrate_halt", None)
            if any(isinstance(a, dict) and a.get("option") == "continue" for a in record.get("hitl_answers") or []):
                record.setdefault("substrate_health", []).append(
                    {"point": point, "status": "continued", "reasons": [], "checked": []}
                )
                persist()
                return False
        sh = _substrate_health()
        verdict = sh.check_seam(point)
        if verdict is None:
            return False
        if verdict["status"] == "unbound":
            if not any(row.get("status") == "unbound" for row in record.get("substrate_health", [])):
                record.setdefault("substrate_health", []).append(verdict)
                persist()
            return False
        record.setdefault("substrate_health", []).append(verdict)
        if verdict["status"] != "halt":
            persist()
            return False
        record["substrate_halt"] = point
        _block_phase(
            root,
            contract,
            key,
            record,
            reason="; ".join(verdict["reasons"]) or "loop health advises a halt",
            question=sh.halt_question(key, verdict),
            point=point,
            now=now,
            canary=canary,
            save=persist,
        )
        persist()
        _substrate_failures().record_failure("; ".join(verdict["reasons"]) or "loop health advises a halt", phase=point)
        return True

    def phase_entry_seam(point: str) -> None:
        """C2b: record the memory-conditioned brief for this phase node. Advisory only: never blocks."""
        if record["points"].get(point, {}).get("done") is True:
            return
        brief = _substrate_phase_entry().check_seam(point)
        if brief is None:
            return
        record.setdefault("phase_entries", []).append(brief)

    def failure_preflight_seam(point: str) -> None:
        """C2e: record which known failure patterns look like this seam's work. Advisory only: never blocks."""
        if record["points"].get(point, {}).get("done") is True:
            return
        verdict = _substrate_failures().check_seam(point)
        if verdict is None:
            return
        record.setdefault("failure_preflights", []).append(verdict)
        persist()

    def diff_risk_advice_seam(point: str) -> None:
        """C2d: what changes of this shape have drawn at the audit gate, before dispatch. Advisory only."""
        if record["points"].get(point, {}).get("done") is True:
            return
        verdict = _substrate_diff_risk().advice_seam(point, root, f"core-phase-{key}")
        if verdict is None:
            return
        record.setdefault("diff_risk", []).append(verdict)
        persist()

    def diff_risk_record_seam(point: str, outcome: str) -> None:
        """C2d: record this phase's audit outcome against its change shape. Advisory only."""
        verdict = _substrate_diff_risk().record_seam(point, outcome, root, f"core-phase-{key}")
        if verdict is None:
            return
        record.setdefault("diff_risk_records", []).append(verdict)

    def replay_seam(point: str) -> None:
        """C2c: compare the replay digest with the stored baseline before the audit dispatches. Advisory only."""
        verdict = _substrate_replay().audit_seam(point, root)
        if verdict is None:
            return
        record.setdefault("replay_audits", []).append(verdict)
        persist()

    def dependency_declare_seam() -> None:
        """C3: declare this run's cross-loop dependencies once. Advisory: a failed declaration never blocks."""
        if record.get("loop_dependencies_declared") is not None:
            return
        results = _substrate_dependencies().declare_seam()
        if results is None:
            return
        record["loop_dependencies_declared"] = results
        persist()

    def dependency_hold_seam(point: str) -> bool:
        """C3: True when a cross-loop dependency holds this node; the phase is then blocked through HITL. A seam answered with continue passes once."""
        if record["points"].get(point, {}).get("done") is True:
            return False
        if record.get("substrate_dep_hold") == point:
            record.pop("substrate_dep_hold", None)
            if any(isinstance(a, dict) and a.get("option") == "continue" for a in record.get("hitl_answers") or []):
                record.setdefault("loop_dependency_holds", []).append({"point": point, "status": "continued"})
                persist()
                return False
        deps = _substrate_dependencies()
        verdict = deps.check_seam(point)
        if verdict is None:
            return False
        record.setdefault("loop_dependency_holds", []).append(verdict)
        if verdict["status"] != "held":
            persist()
            return False
        record["substrate_dep_hold"] = point
        _block_phase(
            root,
            contract,
            key,
            record,
            reason="; ".join(deps.hold_reasons(verdict)) or "held by a cross-loop dependency",
            question=deps.dep_question(key, verdict),
            point=point,
            now=now,
            canary=canary,
            save=persist,
        )
        persist()
        return True

    def programme_seam(point: str) -> None:
        """C3: record the estate frontier summary. Advisory only."""
        if record["points"].get(point, {}).get("done") is True:
            return
        verdict = _substrate_programme().check_seam(point)
        if verdict is None:
            return
        record.setdefault("programme_frontiers", []).append(verdict)
        persist()

    def subgraph_seam(point: str) -> None:
        """C3: compose this run's loop from its named subgraph template, once. Advisory only."""
        if record.get("subgraph_composed") is not None:
            return
        verdict = _substrate_subgraph().check_seam(point)
        if verdict is None:
            return
        record["subgraph_composed"] = verdict
        persist()

    if substrate_seam("pre-discuss"):
        result.update({"status": "blocked_hitl", "blocked_reason": record["blocked_reason"]})
        return EXIT_BLOCKED, result
    phase_entry_seam("pre-discuss")
    failure_preflight_seam("pre-discuss")
    dependency_declare_seam()
    programme_seam("pre-discuss")
    subgraph_seam("pre-discuss")
    code = dispatch_point_once("pre-discuss")
    if code != EXIT_OK:
        _substrate_failures().record_failure("pre-discuss attachment failed", phase="pre-discuss")
        hold("verification_failed" if code == EXIT_VERIFICATION else "worker_failed", "pre-discuss attachment failed")
        return _flow_exit(code), result

    work = context.get("work")
    if record.get("worker", {}).get("done") or graph.node(worker_id).state in ("gated", "landed"):
        result["steps"].append({"step": "worker", "status": "already_recorded"})
    elif landed:
        pass
    elif work is None:
        hold("awaiting_worker", "no worker report recorded for the phase")
        result["work_order"] = {
            "phase_key": key,
            "number": number,
            "title": phase["title"],
            "report": "python3 omp-plugin/scripts/poteto_flow.py report --phase " + key,
        }
        result["steps"].append({"step": "worker", "status": "awaiting_report"})
        return EXIT_BLOCKED, result
    else:

        def attempt(_call: int) -> Any:
            return work(phase)

        code, payload, attempts = pl.run_with_retry(
            attempt, sleep=context.get("sleep", time.sleep), graph=graph, node=worker_id
        )
        record["worker"] = {"done": code == 0, "exit_code": code, "attempts": attempts}
        if code == EXIT_OK:
            graph.send(worker_id, "GATE", note="awaiting the phase verification gate")
        persist()
        result["steps"].append({"step": "worker", "exit_code": code, "attempts": attempts})
        if code != EXIT_OK:
            failure_class = pl.classify_worker_failure(code, payload)
            reason = ""
            if isinstance(payload, dict):
                reason = str(payload.get("error") or payload.get("detail") or "")
            if not reason:
                reason = "worker failed with exit code %d" % code
            if failure_class == "blocked_on_human":
                question = payload.get("question") if isinstance(payload, dict) else None
                _block_phase(
                    root,
                    contract,
                    key,
                    record,
                    reason=reason,
                    question=question,
                    point="worker",
                    now=now,
                    canary=canary,
                    save=persist,
                )
                result.update({"status": "blocked_hitl", "blocked_reason": record["blocked_reason"]})
                return EXIT_BLOCKED, result
            hold("worker_failed", _scrub(reason, canary))
            return _flow_exit(code), result

    for point in ("post-plan", "post-execute", "phase-audit"):
        if substrate_seam(point):
            result.update({"status": "blocked_hitl", "blocked_reason": record["blocked_reason"]})
            return EXIT_BLOCKED, result
        if point == "post-plan":
            phase_entry_seam(point)
        if point == "post-execute":
            diff_risk_advice_seam(point)
        if point == "phase-audit":
            replay_seam(point)
        if point in ("post-plan", "post-execute") and dependency_hold_seam(point):
            result.update({"status": "blocked_hitl", "blocked_reason": record["blocked_reason"]})
            return EXIT_BLOCKED, result
        code = dispatch_point_once(point)
        if code != EXIT_OK:
            _substrate_failures().record_failure(f"{point} attachment failed", phase=point)
            if point == "phase-audit":
                diff_risk_record_seam(point, "fail")
            hold("verification_failed" if code == EXIT_VERIFICATION else "worker_failed", f"{point} attachment failed")
            return _flow_exit(code), result
        if point == "phase-audit":
            diff_risk_record_seam(point, "pass")

    # Verification gate: a phase completes only on a passing gate.
    try:
        vstate = av.load_state(root, key)
    except av.VerifyError as exc:
        hold("verification_failed", _scrub(f"verification state unreadable: {exc}", canary))
        return EXIT_FINDINGS, result
    if vstate is None:
        hold("verification_failed", "no verification claims recorded for the phase")
        result["steps"].append({"step": "verify", "status": "unverified"})
        return EXIT_VERIFICATION, result
    if landed and record.get("status") == "partial":
        # The accepted risk covers the content it was accepted for, no other.
        digest, problem = _phase_digest(root, key)
        if digest is None:
            hold("verification_failed", _scrub(f"the accepted risk cannot be checked: {problem}", canary))
            return EXIT_VERIFICATION, result
        if digest != (record.get("accepted_risk") or {}).get("phase_digest"):
            hold("verification_failed", "phase content changed after the risk was accepted")
            return EXIT_VERIFICATION, result
        gate_payload: dict[str, Any]
        code, gate_payload = av.EXIT_OK, {"status": "accepted_risk"}
    else:
        code, gate_payload = av.gate(root, key)
    record["verification"] = {
        "exit_code": code,
        "status": gate_payload.get("phase_status") or gate_payload.get("status"),
    }
    result["steps"].append(
        {"step": "verify", "exit_code": code, "status": gate_payload.get("phase_status") or gate_payload.get("status")}
    )
    if code == av.EXIT_BLOCKED and not landed:
        pending = None
        hitl = gate_payload.get("hitl") or vstate.get("hitl") or []
        if isinstance(hitl, list) and hitl and isinstance(hitl[0], dict):
            pending = hitl[0]
        reason = (pending or {}).get("statement") or "verification blocked"
        _block_phase(
            root,
            contract,
            key,
            record,
            reason=reason,
            question=_pr_question(key, pending, reason, canary),
            point=GATE_POINT,
            now=now,
            canary=canary,
            save=persist,
        )
        result.update({"status": "blocked_hitl", "blocked_reason": record["blocked_reason"]})
        return EXIT_BLOCKED, result
    if code != av.EXIT_OK:
        findings: list[Any] = gate_payload.get("findings") or []
        blockers: list[Any] = gate_payload.get("blockers") or []
        detail = "; ".join(
            str(item.get("detail", item)) if isinstance(item, dict) else str(item) for item in (findings or blockers)
        )
        hold("verification_failed", _scrub(detail or "verification failed", canary))
        return _flow_exit(code), result

    if not landed:
        evidence = "verify:.gsd/_verify/%s.json#%s" % (key, gate_payload.get("phase_digest"))
        graph.land(node_id, evidence)
        if graph.node(worker_id).history:
            graph.land(worker_id, evidence)
        record["status"] = "complete"
        landed = True
    record.pop("blocked_reason", None)
    result["status"] = record["status"]
    persist()

    # Issue sync (Linear issue + Notion mirror); an outage is degraded.
    linear = context.get("linear")
    notion = context.get("notion")
    if linear is not None and notion is not None:
        isync = _issue_sync()
        pr_ref = None
        if record.get("pr", {}).get("number") is not None:
            pr_ref = "#%d" % record["pr"]["number"]
        items = sync_items(context.get("milestone_key", "run"), phase, record, pr_ref=pr_ref)
        code, payload = isync.sync(root, items, linear, notion, now=now, sleep=context.get("sync_sleep"))
        record["sync"] = {
            "exit_code": code,
            "status": payload.get("status"),
            "pending": len(payload.get("pending") or []),
        }
        persist()
        result["steps"].append({"step": "sync", "exit_code": code, "status": payload.get("status")})
        if code not in (isync.EXIT_OK, isync.EXIT_DEGRADED):
            hold("verification_failed" if code == isync.EXIT_FINDINGS else "worker_failed", "issue sync failed")
            return EXIT_FINDINGS, result
        if code == isync.EXIT_DEGRADED:
            result["degraded"] = True

    # PR ensure + merge (idempotent; deterministic branch per phase).
    pr_client = context.get("pr_client")
    if pr_client is not None:
        pm = _pr_merge()
        record["pr_configured"] = True
        pr_state = pm.load_state(root, key)
        body = pm.render_pr_body(
            {
                "title": "Phase %d: %s" % (number, phase["title"]),
                "linear_issue": (record.get("sync") or {}).get("linear_issue")
                or (record.get("pr") or {}).get("linear_issue"),
                "verification": _verification_lines(vstate, gate_payload),
                "hitl_answers": record.get("hitl_answers") or [],
                "muse": None,
                "bypass": context.get("bypass"),
                "known_gaps": (
                    "phase recorded partial: verification risk accepted "
                    "(hitl %s)" % (record.get("accepted_risk") or {}).get("key")
                )
                if record["status"] == "partial"
                else "none",
            }
        )
        body = _scrub(body, canary)
        code, opened = pm.ensure_pr(
            root,
            key,
            pr_state,
            pr_client,
            milestone_key=context.get("milestone_key", "run"),
            title="Phase %d: %s" % (number, phase["title"]),
            body=body,
        )
        if code != pm.EXIT_OK:
            record["pr"] = {
                "exit_code": code,
                "error": _scrub(opened.get("error") or opened.get("status") or "", canary),
            }
            result["steps"].append({"step": "pr", "exit_code": code})
            return EXIT_FINDINGS, result
        pr_info = opened.get("pr") or {}
        record["pr"] = {
            "number": pr_info.get("number"),
            "url": pr_info.get("url"),
            "branch": opened.get("branch"),
            "head_sha": pr_info.get("head_sha"),
        }
        persist()
        result["steps"].append({"step": "pr", "status": "opened" if opened.get("created") else "adopted"})
        guard = context.get("guard")
        required_checks = context.get("required_checks")
        if guard is None or required_checks is None:
            record["merge_ok"] = True
        elif (opened.get("state") or {}).get("merged") is True:
            record["merge"] = {"exit_code": 0, "status": "already_merged", "merged": True}
            record["merge_ok"] = True
            result["steps"].append({"step": "merge", "status": "already_merged"})
        else:
            code, decision = pm.merge_pr(
                root,
                key,
                opened["state"],
                pr_client,
                guard,
                required_checks=required_checks,
                bypass=context.get("bypass"),
                merge_method=context.get("merge_method", pm.DEFAULT_MERGE_METHOD),
            )
            blockers = decision.get("blockers") or []
            codes = {str(item.get("code")) for item in blockers if isinstance(item, dict)}
            already = "already_merged" in codes
            record["merge"] = {
                "exit_code": 0 if already else code,
                "blockers": blockers,
                "bypass_applied": decision.get("bypass_applied"),
                "restore_ok": decision.get("restore_ok"),
            }
            result["steps"].append({"step": "merge", "exit_code": 0 if already else code})
            if already:
                record["merge_ok"] = True
                result["steps"][-1]["status"] = "already_merged"
            elif "restore_failed" in codes:
                record["merge_restore_failed"] = True
                result["merge_blockers"] = blockers
                return EXIT_FINDINGS, result
            elif code != pm.EXIT_OK:
                result["merge_blockers"] = blockers
                return EXIT_FINDINGS, result
            else:
                record["merge_ok"] = True
    return EXIT_OK, result


def _verification_lines(vstate: dict[str, Any], gate_payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Evidence lines for the PR body (claim, verdict, evidence id)."""
    evidence = vstate.get("evidence") or []
    latest: dict[str, Any] = {}
    for item in evidence:
        if isinstance(item, dict) and isinstance(item.get("claim_id"), str):
            latest[item["claim_id"]] = item
    lines = []
    for claim_id in sorted(latest):
        rec = latest[claim_id]
        lines.append(
            {"claim_id": claim_id, "verdict": rec.get("classification", ""), "evidence_id": rec.get("evidence_id", "")}
        )
    if not lines:
        lines.append({"claim_id": "gate", "verdict": gate_payload.get("status", ""), "evidence_id": ""})
    return lines


def _flow_exit(code: int) -> int:
    """Map a step exit code into the poteto_flow table."""
    if code == EXIT_OK:
        return EXIT_OK
    if code == EXIT_VERIFICATION:
        return EXIT_VERIFICATION
    if code == EXIT_USAGE:
        return EXIT_USAGE
    return EXIT_FINDINGS


def run(
    root: str | Path,
    *,
    goal: str | None = None,
    milestone_key: str = "run",
    from_phase: int | None = None,
    to_phase: int | None = None,
    work: Callable[[dict[str, Any]], tuple[int, Any]] | None = None,
    linear: object = None,
    notion: object = None,
    pr_client: object = None,
    guard: object = None,
    required_checks: Sequence[str] | None = None,
    bypass: object = None,
    merge_method: str = "squash",
    skip_gh: bool = False,
    require_env: Iterable[str] = (),
    require_clean: bool = False,
    env: Mapping[str, str] | None = None,
    git_runner: Callable[[Path], tuple[str | None, str | None]] | None = None,
    now: str | None = None,
    sleep: Callable[[float], object] = time.sleep,
) -> tuple[int, dict[str, Any]]:
    """Run the outstanding ROADMAP phases end to end; returns (exit, report)."""
    root = Path(root)
    contract = _contract()
    if from_phase is not None and to_phase is not None and from_phase > to_phase:
        raise FlowError("from_phase must be <= to_phase")
    canary = os.environ.get(CANARY_ENV) or None
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "command": "poteto_flow.run",
        "milestone": milestone_key,
        "goal": _scrub(goal, canary),
        "status": "ok",
        "exit_code": EXIT_OK,
        "phases": [],
    }
    pf = _preflight()
    code, pre = pf.check_root(
        root, require_env=require_env, require_clean=require_clean, env=env, skip_gh=skip_gh, git_runner=git_runner
    )
    report["preflight"] = {
        "ok": bool(pre.get("ok")),
        "findings": [_scrub(item, canary) for item in (pre.get("findings") or [])],
    }
    if code != pf.EXIT_OK:
        report["status"] = contract.module_outcome("poteto_flow", EXIT_FINDINGS)
        report["exit_code"] = EXIT_FINDINGS
        return EXIT_FINDINGS, report
    phases = discover_phases(root)
    if from_phase is not None:
        phases = [p for p in phases if p["number"] >= from_phase]
    if to_phase is not None:
        phases = [p for p in phases if p["number"] <= to_phase]
    if not phases and not _pr_merge().open_intents(root):
        report["status"] = "noop"
        return EXIT_OK, report

    context = {
        "goal": goal,
        "milestone_key": milestone_key,
        "work": work,
        "linear": linear,
        "notion": notion,
        "pr_client": pr_client,
        "guard": guard,
        "required_checks": required_checks,
        "bypass": bypass,
        "merge_method": merge_method,
        "sleep": sleep,
        "sync_sleep": sleep,
        "canary": canary,
    }
    try:
        with _lock(root):
            held = _hold_unrestored(root, guard, now=now)
            if held:
                report["status"] = contract.module_outcome("poteto_flow", EXIT_BLOCKED)
                report["exit_code"] = EXIT_BLOCKED
                report["protection_unrestored"] = held
                return EXIT_BLOCKED, report
            if not phases:
                report["status"] = "noop"
                return EXIT_OK, report
            return _drive(root, phases, report, context=context, now=now)
    except fsio.LockBusy:
        report["status"] = contract.module_outcome("poteto_flow", EXIT_BLOCKED)
        report["exit_code"] = EXIT_BLOCKED
        report["reason"] = "another flow run holds .gsd/_flow/run.lock"
        return EXIT_BLOCKED, report


def _hold_unrestored(root: str | Path, guard: object, *, now: str | None = None) -> list[str]:
    """Restore protection left relaxed by a dead run, or ask a human to."""
    pm = _pr_merge()
    if not pm.open_intents(root):
        return []
    if guard is not None:
        pm.recover_protection(root, guard)
    hq = _hitl_queue()
    held: list[str] = []
    for intent in pm.open_intents(root):
        key = intent["phase_key"]
        scope = f"protection:{key}"
        queue = hq.queue_state(root)
        asked = sorted(
            (q for q in queue["questions"].values() if q.get("scope") == scope), key=lambda q: q.get("created_at", "")
        )
        answered = queue["answers"].get(asked[-1]["key"]) if asked else None
        since = str(intent.get("recorded_at"))
        if (
            answered
            and answered.get("option") == "restored"
            and answered.get("source") == "human"
            and since in asked[-1].get("context", "")
        ):
            pm.clear_intent(root, key, authorised_by="hitl:%s" % asked[-1]["key"])
            continue
        if not asked or answered:
            hq.enqueue(
                root,
                {
                    "scope": scope,
                    "statement": "Branch protection may still be relaxed for phase %s (ask %d)" % (key, len(asked) + 1),
                    "context": "relaxed at %s; check %s, scope %s" % (since, intent.get("check"), intent.get("scope")),
                    "recommended": "restored",
                    "options": [
                        {
                            "key": "restored",
                            "label": "I restored it by hand",
                            "consequence": "the intent is closed and the run continues",
                        },
                        {"key": "hold", "label": "Not yet", "consequence": "the run stays blocked"},
                    ],
                },
                now=now,
            )
        held.append(key)
    return held


def _drive(
    root: str | Path,
    phases: list[dict[str, Any]],
    report: dict[str, Any],
    *,
    context: dict[str, Any],
    now: str | None = None,
) -> tuple[int, dict[str, Any]]:
    contract = _contract()
    state = load_state(root)
    worst = EXIT_OK
    for phase in phases:
        code, phase_result = _run_phase(root, phase, state, context=context, now=now)
        record = state["phases"].get(phase["phase_key"]) or {}
        phase_result["record"] = _phase_view(state, phase)
        if record.get("sync"):
            phase_result["sync"] = record["sync"]
        report["phases"].append(phase_result)
        save_state(root, state)
        worst = _worse_exit(worst, code)
        if code != EXIT_OK:
            break
    report["exit_code"] = worst
    report["status"] = contract.module_outcome("poteto_flow", worst)
    report["state_path"] = ".gsd/_flow/run.json"
    if any(item.get("degraded") for item in report["phases"]):
        report["degraded"] = True
        if worst == EXIT_OK:
            report["status"] = "degraded"
    return worst, report


def report_worker(root: str | Path, phase_key_: str, *, now: str | None = None) -> tuple[int, dict[str, Any]]:
    """Record that the work order of a phase was carried out, on evidence."""
    av = _agentic_verify()
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "command": "poteto_flow.report",
        "phase_key": phase_key_,
    }

    def refuse(code: int, reason: str) -> tuple[int, dict[str, Any]]:
        payload.update({"status": _contract().module_outcome("poteto_flow", code), "findings": [reason]})
        return code, payload

    try:
        with _lock(root):
            state = load_state(root)
            record = state["phases"].get(phase_key_)
            if not isinstance(record, dict) or record.get("status") not in ("in_progress",) + HOLD_STATUSES:
                return refuse(EXIT_FINDINGS, "no open work order for this phase")
            try:
                vstate = av.load_state(root, phase_key_)
            except av.VerifyError as exc:
                return refuse(EXIT_FINDINGS, f"verification state unreadable: {exc}")
            if vstate is None or not vstate.get("evidence"):
                return refuse(EXIT_FINDINGS, "no verification evidence recorded (agentic_verify)")
            graph = _graph(root)
            worker_id = f"worker/{phase_key_}"
            if graph.node(worker_id).state not in ("gated", "landed"):
                graph.begin_attempt(worker_id)
                graph.send(worker_id, "GATE", note="awaiting the phase verification gate")
            record["worker"] = {"done": True, "exit_code": 0, "reported": True}
            record["updated_at"] = now or _now()
            save_state(root, state)
    except fsio.LockBusy:
        return refuse(EXIT_BLOCKED, "another flow run holds .gsd/_flow/run.lock")
    payload["status"] = "ok"
    return EXIT_OK, payload


def _worse_exit(current: int, candidate: int) -> int:
    return candidate if candidate > current else current


def status(root: str | Path) -> tuple[int, dict[str, Any]]:
    state = load_state(root)
    phases = []
    for key in sorted(state.get("phases") or {}):
        record = state["phases"][key]
        if not isinstance(record, dict):
            continue
        phases.append(
            {
                "phase_key": key,
                "number": record.get("number"),
                "title": record.get("title"),
                "status": record.get("status"),
                "blocked_reason": record.get("blocked_reason"),
                "merge": record.get("merge"),
            }
        )
    return EXIT_OK, {"schema_version": SCHEMA_VERSION, "command": "poteto_flow.status", "phases": phases}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _print(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, sort_keys=True, indent=2))


def _self_test() -> int:
    failures: list[str] = []

    def expect(label: str, ok: bool) -> None:
        print(("PASS " if ok else "FAIL ") + label)
        if not ok:
            failures.append(label)

    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        (root / ".planning").mkdir(parents=True)
        (root / "omp-plugin" / "registry").mkdir(parents=True)
        (root / "omp-plugin" / "registry" / "tools.json").write_text(
            json.dumps({"tools": [{"name": "alpha"}]}), encoding="utf-8"
        )
        (root / "omp-plugin" / "registry" / "skill-chains.json").write_text(
            json.dumps({"schema_version": 1, "max_depth": 2, "entries": []}), encoding="utf-8"
        )
        (root / ".planning" / "ROADMAP.md").write_text(
            "# Roadmap\n\n- [ ] Phase 83: contract spine\n- [x] Phase 82: done\n", encoding="utf-8"
        )
        (root / ".planning" / "STATE.md").write_text("# STATE\n", encoding="utf-8")
        phases = discover_phases(root)
        expect(
            "discover returns only unchecked phases",
            [p["number"] for p in phases] == [83] and phases[0]["phase_key"] == "83-contract-spine",
        )
        (root / ".planning" / "ROADMAP.md").write_text("# Roadmap\n\n- [x] Phase 82: done\n", encoding="utf-8")
        code, report = run(root, skip_gh=True)
        expect(
            "no outstanding phase is a clean no-op",
            code == EXIT_OK and report["status"] == "noop" and not _state_path(root).exists(),
        )
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="poteto_flow.py", description="/gsd-poteto single-entrypoint phase flow")
    parser.add_argument("--self-test", action="store_true")
    default_root = str(Path(__file__).resolve().parents[2])
    sub = parser.add_subparsers(dest="action")

    p_status = sub.add_parser("status")
    p_status.add_argument("--root", default=default_root)

    p_run = sub.add_parser("run")
    p_run.add_argument("--root", default=default_root)
    p_run.add_argument("--goal", default=None)
    p_run.add_argument("--milestone", default="run")
    p_run.add_argument("--from", dest="from_phase", type=int, default=None)
    p_run.add_argument("--to", dest="to_phase", type=int, default=None)
    p_run.add_argument("--skip-gh", action="store_true")
    p_run.add_argument("--require-env", action="append", default=[])

    p_report = sub.add_parser("report")
    p_report.add_argument("--root", default=default_root)
    p_report.add_argument("--phase", required=True)

    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.action:
        parser.print_help()
        return EXIT_USAGE
    try:
        if args.action == "status":
            code, payload = status(args.root)
        elif args.action == "report":
            code, payload = report_worker(args.root, args.phase)
        else:
            code, payload = run(
                args.root,
                goal=args.goal,
                milestone_key=args.milestone,
                from_phase=args.from_phase,
                to_phase=args.to_phase,
                skip_gh=args.skip_gh,
                require_env=args.require_env,
            )
    # LockBusy is not a GraphError; lock failures are still usage errors (exit 2).
    # No bare OSError: unreadable inputs are already wrapped in these types, so
    # one that reaches here is an operational failure and keeps its traceback.
    except (
        FlowError,
        fsio.LockBusy,
        _phase_graph().GraphError,
        _hitl_queue().HitlError,
        _preflight().PreflightError,
        _pr_merge().PRMergeError,
        _agentic_verify().VerifyError,
    ) as exc:
        _print({"schema_version": SCHEMA_VERSION, "command": args.action, "status": "usage_error", "error": str(exc)})
        return EXIT_USAGE
    _print(payload)
    return code


if __name__ == "__main__":
    sys.exit(main())
