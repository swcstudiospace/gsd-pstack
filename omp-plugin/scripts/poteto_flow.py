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

State lives in ``.gsd/_flow/run.json`` (atomic write). Each phase records
the step it reached before the next one starts, so a crash resumes from the
recorded point; re-running adopts the existing PR / issues / Notion pages
(the v18 modules key on stable identity) and never duplicates a PR or an
evidence id.

Rules:
- Preflight runs first and is read-only; any failure stops the run before a
  mutation (exit 1).
- A milestone with no outstanding phase is a clean no-op (exit 0, no state
  written).
- A phase completes only with a passing verification gate for the current
  phase digest. No agentic_verify state for a phase is an unverified phase
  (exit 5), never a silent complete.
- A blocked (HITL) phase pauses the run (exit 3) at the recorded point; the
  next run resumes from that point once the human answered (hitl_queue).
- Linear/Notion outage is degraded: the pending sync is recorded and the
  phase work continues.
- A worker step failure is classified by phase_loop: transient retries are
  bounded, deterministic escalates with the evidence, blocked_on_human
  routes to HITL, config stops the run.
- The worker step is supplied by the caller (a ``work`` callable receiving
  the phase dict and returning ``(exit_code, payload)``) so the orchestrator
  and tests can inject it.

Exit codes (core_contract module "poteto_flow"): 0 ok, 1 findings, 2 usage,
3 blocked, 5 verification_failed.
CLI::

    python3 poteto_flow.py status [--root PATH]
    python3 poteto_flow.py run [--root PATH] [--goal TEXT] [--milestone KEY]
                              [--from N] [--to N] [--skip-gh]
                              [--require-env NAME ...]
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
from datetime import datetime, timezone
from pathlib import Path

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
OUTSTANDING_RE = re.compile(
    r"^\s*-\s*\[\s\]\s*Phase\s+(\d+)\b\s*[:\-–—]?\s*(.*)$")
SLUG_RE = re.compile(r"[^a-z0-9]+")
PHASE_STATUSES = ("not_started", "in_progress", "blocked_hitl",
                  "verification_failed", "worker_failed", "complete")
SYNC_STATUS = {"not_started": "not_started", "in_progress": "in_progress",
               "blocked_hitl": "blocked_hitl",
               "verification_failed": "verification_failed",
               "worker_failed": "verification_failed",
               "complete": "complete"}
POINT_ORDER = ("pre-discuss", "post-plan", "post-execute", "phase-audit")

_MODULES: dict = {}


class FlowError(ValueError):
    """Invalid input or unreadable state."""


def _module(tag: str, filename: str):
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


def _contract():
    return _module("flow_core_contract", "core_contract.py")


def _preflight():
    return _module("flow_preflight", "preflight.py")


def _phase_loop():
    return _module("flow_phase_loop", "phase_loop.py")


def _agentic_verify():
    return _module("flow_agentic_verify", "agentic_verify.py")


def _hitl_queue():
    return _module("flow_hitl_queue", "hitl_queue.py")


def _substrate_health():
    return _module("substrate_health", "substrate_health.py")


def _substrate_phase_entry():
    return _module("substrate_phase_entry", "substrate_phase_entry.py")
def _substrate_failures():
    return _module("substrate_failures", "substrate_failures.py")


def _substrate_diff_risk():
    return _module("substrate_diff_risk", "substrate_diff_risk.py")
def _substrate_replay():
    return _module("substrate_replay", "substrate_replay.py")


def _substrate_dependencies():
    return _module("substrate_dependencies", "substrate_dependencies.py")


def _substrate_programme():
    return _module("substrate_programme", "substrate_programme.py")


def _substrate_subgraph():
    return _module("substrate_subgraph", "substrate_subgraph.py")


def _issue_sync():
    return _module("flow_issue_sync", "issue_sync.py")


def _pr_merge():
    return _module("flow_pr_merge", "pr_merge.py")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _scrub(text, canary):
    """Mask secret-shaped values and the env canary before persisting."""
    if not isinstance(text, str):
        return text
    return _contract().redact(text, canary=canary)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        os.close(fd)
        Path(tmp).write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass
        raise


def _state_path(root) -> Path:
    return Path(root).joinpath(*FLOW_DIR) / FLOW_FILE


def load_state(root) -> dict:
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
    return data


def save_state(root, state: dict) -> None:
    _atomic_write(_state_path(root),
                  json.dumps(state, sort_keys=True, indent=2) + "\n")


def phase_key(number: int, title: str) -> str:
    slug = SLUG_RE.sub("-", str(title).lower()).strip("-")[:44].strip("-")
    return f"{number}-{slug}" if slug else str(number)


def discover_phases(root) -> list:
    """Outstanding (unchecked) phases from ROADMAP.md in roadmap order."""
    path = Path(root).joinpath(".planning", "ROADMAP.md")
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise FlowError(f"ROADMAP.md unreadable: {exc}") from exc
    phases: list = []
    seen: set = set()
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
        phases.append({"number": number, "title": title[:MAX_TITLE_CHARS],
                       "phase_key": phase_key(number, title)})
    return phases


def _phase_record(state: dict, phase: dict) -> dict:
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


def _phase_view(state: dict, phase: dict) -> dict:
    key = phase["phase_key"]
    record = state["phases"].get(key) or {}
    return {"phase_key": key, "number": phase["number"], "title": phase["title"],
            "status": record.get("status", "not_started"),
            "blocked_reason": record.get("blocked_reason")}


def sync_items(milestone_key: str, phase: dict, record: dict, *,
               milestone_title: str = "gsd-pstack",
               pr_ref: str | None = None) -> dict:
    """The issue_sync items payload for one phase and its milestone."""
    status = SYNC_STATUS.get(record.get("status", "not_started"), "not_started")
    item = {"key": phase["phase_key"], "title": phase["title"],
            "status": status}
    if status in ("blocked_hitl", "verification_failed"):
        item["blocked_reason"] = (record.get("blocked_reason")
                                  or "phase is blocked")
    if pr_ref:
        item["pr_ref"] = pr_ref
    return {"milestone": {"key": milestone_key, "title": milestone_title,
                          "status": "in_progress"},
            "phases": [item]}


def _pr_question(phase_key_: str, pending: dict | None,
                 reason: str) -> dict:
    statement = "Phase %s verification is blocked" % phase_key_
    context = reason[:2000] if reason else "verification needs a human decision"
    if isinstance(pending, dict):
        if isinstance(pending.get("statement"), str) and pending["statement"].strip():
            statement = pending["statement"]
        ids = pending.get("evidence_ids")
        if isinstance(ids, list) and ids:
            context = "evidence: " + ", ".join(str(i) for i in ids)
    return {"scope": f"phase:{phase_key_}",
            "statement": statement[:500],
            "context": context[:2000],
            "recommended": "retry",
            "options": [
                {"key": "retry", "label": "Retry the claim once more",
                 "consequence": "the worker records new evidence"},
                {"key": "accept", "label": "Accept the risk",
                 "consequence": "the phase is recorded partial"},
            ]}


def _block_phase(root, contract, key: str, record: dict, *,
                 reason: str, question: dict | None = None,
                 point: str = "verification gate", now=None,
                 canary=None) -> None:
    """Pause the phase through the HITL queue with a fresh question per block."""
    hq = _hitl_queue()
    scope = f"phase:{key}"
    candidate = None
    if isinstance(question, dict):
        candidate = dict(question)
        candidate["scope"] = scope
    if candidate is None or hq.validate_question(candidate):
        candidate = _pr_question(key, None, reason)
        candidate["scope"] = scope
    blocks = int(record.get("blocks") or 0) + 1
    record["blocks"] = blocks
    base_statement = str(candidate.get("statement") or "Phase blocked")
    candidate["statement"] = (f"[block {blocks}] {base_statement}")[:500]
    for field in ("statement", "context"):
        if isinstance(candidate.get(field), str):
            candidate[field] = _scrub(candidate[field], canary)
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
    code, enq = hq.enqueue(root, candidate, now=now)
    if code != hq.EXIT_OK:
        record["status"] = "blocked_hitl"
        record["blocked_reason"] = candidate["statement"]
        record["hitl_scope"] = scope
        record["hitl_error"] = "enqueue failed: " + "; ".join(enq.get("findings") or [])
        return
    record["hitl_key"] = enq.get("key")
    code, payload = hq.pause(root, scope, point, now=now)
    record["status"] = "blocked_hitl"
    record["blocked_reason"] = candidate["statement"]
    record["hitl_scope"] = scope
    if code != hq.EXIT_OK:
        record["hitl_error"] = payload.get("error") or payload.get("status")


def _resume_blocked(root, key: str, scope: str | None = None):
    """Answers when the human answered the pause (and verify resumed), else None."""
    hq = _hitl_queue()
    av = _agentic_verify()
    scope = scope or f"phase:{key}"
    code, res = hq.resume(root, scope)
    if code != hq.EXIT_OK:
        return None
    answers = res.get("answers") or []
    note = "human: " + ", ".join(
        f"{a.get('key')}->{a.get('option')}" for a in answers
        if isinstance(a, dict)) if answers else "human: resume"
    try:
        vstate = av.load_state(root, key)
    except av.VerifyError:
        return None
    if vstate is not None and vstate.get("status") in ("blocked_hitl",
                                                       "verification_failed"):
        code, _payload = av.resume(root, key, note=note)
        if code != av.EXIT_OK:
            return None
    return {"answers": answers, "note": note}


def _merge_pending(record: dict) -> bool:
    if record.get("status") != "complete":
        return False
    if record.get("merge_ok") or record.get("merge_restore_failed"):
        return False
    if record.get("pr_configured"):
        return True
    merge = record.get("merge")
    return isinstance(merge, dict) and merge.get("exit_code") not in (0, None)


def _sync_pending(record: dict) -> bool:
    sync = record.get("sync")
    return (record.get("status") == "complete" and isinstance(sync, dict)
            and int(sync.get("pending") or 0) > 0)


def _run_phase(root, phase: dict, state: dict, *, context: dict,
               now=None) -> tuple[int, dict]:
    """Drive one phase through attachments -> worker -> gate -> sync -> PR."""
    contract = _contract()
    pl = _phase_loop()
    av = _agentic_verify()
    key = phase["phase_key"]
    number = phase["number"]
    record = _phase_record(state, phase)
    if context.get("pr_client") is not None:
        record["pr_configured"] = True
    result = {"phase_key": key, "number": number, "title": phase["title"],
              "status": record["status"], "steps": []}
    if (record["status"] == "complete" and not _merge_pending(record)
            and not _sync_pending(record)):
        result["steps"].append({"step": "resume", "status": "already_complete"})
        return EXIT_OK, result
    canary = context.get("canary")
    if record["status"] == "blocked_hitl":
        resumed = _resume_blocked(root, key, record.get("hitl_scope"))
        if resumed is None:
            result["status"] = "blocked_hitl"
            result["blocked_reason"] = record.get("blocked_reason")
            result["steps"].append({"step": "resume", "status": "still_blocked"})
            return EXIT_BLOCKED, result
        record["status"] = "in_progress"
        record.pop("blocked_reason", None)
        record["hitl_answers"] = resumed["answers"]
        record.pop("worker", None)
        result["steps"].append({"step": "resume", "status": "answered"})

    record["status"] = "in_progress"
    record["updated_at"] = now or _now()

    def persist() -> None:
        record["updated_at"] = now or _now()
        save_state(root, state)

    def dispatch_point_once(point: str) -> int:
        done = record["points"].get(point, {}).get("done")
        if done is True:
            result["steps"].append({"step": point, "status": "already_recorded"})
            return EXIT_OK
        code, payload = pl.dispatch_point(root, point,
                                          goal=context.get("goal"),
                                          phase=number)
        record["points"][point] = {
            "status": payload.get("status"), "exit_code": code,
            "attachments": [{"subcommand": item.get("subcommand"),
                             "status": item.get("status"),
                             "skills": item.get("skills") or [],
                             "workbooks": item.get("workbooks") or []}
                            for item in payload.get("attachments") or []],
            "skipped": payload.get("skipped") or [],
            "done": code == EXIT_OK,
        }
        result["steps"].append({"step": point, "status": payload.get("status"),
                                "exit_code": code})
        persist()
        return code

    def substrate_seam(point: str) -> bool:
        """C1b: True when Substrate advises halting this loop at this seam; the phase is then blocked through HITL. A seam the human answered passes once."""
        if record["points"].get(point, {}).get("done") is True:
            return False
        if record.get("substrate_halt") == point:
            record.pop("substrate_halt", None)
            if any(isinstance(a, dict) and a.get("option") == "continue" for a in record.get("hitl_answers") or []):
                record.setdefault("substrate_health", []).append({"point": point, "status": "continued", "reasons": [], "checked": []})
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
        _block_phase(root, contract, key, record,
                     reason="; ".join(verdict["reasons"]) or "loop health advises a halt",
                     question=sh.halt_question(key, verdict), point=point,
                     now=now, canary=canary)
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
        _block_phase(root, contract, key, record,
                     reason="; ".join(deps.hold_reasons(verdict)) or "held by a cross-loop dependency",
                     question=deps.dep_question(key, verdict), point=point,
                     now=now, canary=canary)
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
        record["blocked_reason"] = "pre-discuss attachment failed"
        record["status"] = "verification_failed" if code == EXIT_VERIFICATION else "worker_failed"
        result["status"] = record["status"]
        return _flow_exit(code), result

    work = context.get("work")
    if work is not None and not record.get("worker", {}).get("done"):
        def attempt(_call: int):
            return work(phase)

        code, payload, attempts = pl.run_with_retry(
            attempt, sleep=context.get("sleep", time.sleep))
        record["worker"] = {"done": code == 0, "exit_code": code,
                            "attempts": attempts}
        persist()
        result["steps"].append({"step": "worker", "exit_code": code,
                                "attempts": attempts})
        if code != EXIT_OK:
            failure_class = pl.classify_worker_failure(code, payload)
            reason = ""
            if isinstance(payload, dict):
                reason = str(payload.get("error") or payload.get("detail") or "")
            if not reason:
                reason = "worker failed with exit code %d" % code
            if failure_class == "blocked_on_human":
                question = payload.get("question") if isinstance(payload, dict) else None
                _block_phase(root, contract, key, record, reason=reason,
                             question=question, point="worker", now=now,
                             canary=canary)
                result.update({"status": "blocked_hitl",
                               "blocked_reason": record["blocked_reason"]})
                return EXIT_BLOCKED, result
            record["status"] = "worker_failed"
            record["blocked_reason"] = _scrub(reason, canary)
            result.update({"status": "worker_failed",
                           "blocked_reason": record["blocked_reason"]})
            return _flow_exit(code), result
    elif work is not None:
        result["steps"].append({"step": "worker", "status": "already_recorded"})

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
            record["blocked_reason"] = f"{point} attachment failed"
            record["status"] = ("verification_failed"
                                if code == EXIT_VERIFICATION else "worker_failed")
            result["status"] = record["status"]
            return _flow_exit(code), result
        if point == "phase-audit":
            diff_risk_record_seam(point, "pass")

    # Verification gate: a phase completes only on a passing gate.
    try:
        vstate = av.load_state(root, key)
    except av.VerifyError as exc:
        record["status"] = "verification_failed"
        record["blocked_reason"] = _scrub(
            f"verification state unreadable: {exc}", canary)
        result.update({"status": "verification_failed",
                       "blocked_reason": record["blocked_reason"]})
        return EXIT_FINDINGS, result
    if vstate is None:
        record["status"] = "verification_failed"
        record["blocked_reason"] = "no verification claims recorded for the phase"
        result.update({"status": "verification_failed",
                       "blocked_reason": record["blocked_reason"]})
        result["steps"].append({"step": "verify", "status": "unverified"})
        return EXIT_VERIFICATION, result
    code, gate_payload = av.gate(root, key)
    record["verification"] = {"exit_code": code,
                              "status": gate_payload.get("phase_status")
                              or gate_payload.get("status")}
    result["steps"].append({"step": "verify", "exit_code": code,
                            "status": gate_payload.get("phase_status")
                            or gate_payload.get("status")})
    if code == av.EXIT_BLOCKED:
        pending = None
        hitl = gate_payload.get("hitl") or vstate.get("hitl") or []
        if isinstance(hitl, list) and hitl and isinstance(hitl[0], dict):
            pending = hitl[0]
        reason = (pending or {}).get("statement") or "verification blocked"
        _block_phase(root, contract, key, record, reason=reason,
                     question=_pr_question(key, pending, reason),
                     point="verification gate", now=now, canary=canary)
        result.update({"status": "blocked_hitl",
                       "blocked_reason": record["blocked_reason"]})
        return EXIT_BLOCKED, result
    if code != av.EXIT_OK:
        findings = gate_payload.get("findings") or []
        blockers = gate_payload.get("blockers") or []
        detail = "; ".join(str(item.get("detail", item)) if isinstance(item, dict)
                           else str(item) for item in (findings or blockers))
        record["status"] = "verification_failed"
        record["blocked_reason"] = _scrub(detail or "verification failed", canary)
        result.update({"status": "verification_failed",
                       "blocked_reason": record["blocked_reason"]})
        return _flow_exit(code), result

    record["status"] = "complete"
    record.pop("blocked_reason", None)
    result["status"] = "complete"
    persist()

    # Issue sync (Linear issue + Notion mirror); an outage is degraded.
    linear = context.get("linear")
    notion = context.get("notion")
    if linear is not None and notion is not None:
        isync = _issue_sync()
        pr_ref = None
        if record.get("pr", {}).get("number") is not None:
            pr_ref = "#%d" % record["pr"]["number"]
        items = sync_items(context.get("milestone_key", "run"), phase, record,
                           pr_ref=pr_ref)
        code, payload = isync.sync(root, items, linear, notion,
                                   now=now, sleep=context.get("sync_sleep"))
        record["sync"] = {"exit_code": code,
                          "status": payload.get("status"),
                          "pending": len(payload.get("pending") or [])}
        persist()
        result["steps"].append({"step": "sync", "exit_code": code,
                                "status": payload.get("status")})
        if code not in (isync.EXIT_OK, isync.EXIT_DEGRADED):
            record["status"] = "verification_failed" if code == isync.EXIT_FINDINGS else "worker_failed"
            record["blocked_reason"] = "issue sync failed"
            result["status"] = record["status"]
            return EXIT_FINDINGS, result
        if code == isync.EXIT_DEGRADED:
            result["degraded"] = True

    # PR ensure + merge (idempotent; deterministic branch per phase).
    pr_client = context.get("pr_client")
    if pr_client is not None:
        pm = _pr_merge()
        record["pr_configured"] = True
        pr_state = pm.load_state(root, key)
        body = pm.render_pr_body({
            "title": "Phase %d: %s" % (number, phase["title"]),
            "linear_issue": (record.get("sync") or {}).get("linear_issue")
            or (record.get("pr") or {}).get("linear_issue"),
            "verification": _verification_lines(vstate, gate_payload),
            "hitl_answers": record.get("hitl_answers") or [],
            "muse": None, "bypass": context.get("bypass"),
            "known_gaps": "none"})
        body = _scrub(body, canary)
        code, opened = pm.ensure_pr(root, key, pr_state, pr_client,
                                    milestone_key=context.get("milestone_key", "run"),
                                    title="Phase %d: %s" % (number, phase["title"]),
                                    body=body)
        if code != pm.EXIT_OK:
            record["pr"] = {"exit_code": code,
                            "error": _scrub(opened.get("error")
                                            or opened.get("status") or "", canary)}
            result["steps"].append({"step": "pr", "exit_code": code})
            return EXIT_FINDINGS, result
        pr_info = opened.get("pr") or {}
        record["pr"] = {"number": pr_info.get("number"), "url": pr_info.get("url"),
                        "branch": opened.get("branch"), "head_sha": pr_info.get("head_sha")}
        persist()
        result["steps"].append({"step": "pr", "status": "opened" if opened.get("created")
                                else "adopted"})
        guard = context.get("guard")
        required_checks = context.get("required_checks")
        if guard is None or required_checks is None:
            record["merge_ok"] = True
        elif (opened.get("state") or {}).get("merged") is True:
            record["merge"] = {"exit_code": 0, "status": "already_merged",
                               "merged": True}
            record["merge_ok"] = True
            result["steps"].append({"step": "merge", "status": "already_merged"})
        else:
            code, decision = pm.merge_pr(
                root, key, opened["state"], pr_client, guard,
                required_checks=required_checks, bypass=context.get("bypass"),
                merge_method=context.get("merge_method", pm.DEFAULT_MERGE_METHOD))
            blockers = decision.get("blockers") or []
            codes = {str(item.get("code")) for item in blockers
                     if isinstance(item, dict)}
            already = "already_merged" in codes
            record["merge"] = {"exit_code": 0 if already else code,
                               "blockers": blockers,
                               "bypass_applied": decision.get("bypass_applied"),
                               "restore_ok": decision.get("restore_ok")}
            result["steps"].append({"step": "merge",
                                    "exit_code": 0 if already else code})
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


def _verification_lines(vstate: dict, gate_payload: dict) -> list:
    """Evidence lines for the PR body (claim, verdict, evidence id)."""
    evidence = vstate.get("evidence") or []
    latest = {}
    for item in evidence:
        if isinstance(item, dict) and isinstance(item.get("claim_id"), str):
            latest[item["claim_id"]] = item
    lines = []
    for claim_id in sorted(latest):
        rec = latest[claim_id]
        lines.append({"claim_id": claim_id,
                      "verdict": rec.get("classification", ""),
                      "evidence_id": rec.get("evidence_id", "")})
    if not lines:
        lines.append({"claim_id": "gate", "verdict": gate_payload.get("status", ""),
                      "evidence_id": ""})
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


def run(root, *, goal: str | None = None, milestone_key: str = "run",
        from_phase: int | None = None, to_phase: int | None = None,
        work=None, linear=None, notion=None, pr_client=None, guard=None,
        required_checks=None, bypass=None, merge_method: str = "squash",
        skip_gh: bool = False, require_env=(), require_clean: bool = False,
        env=None, git_runner=None, now=None, sleep=time.sleep) -> tuple[int, dict]:
    """Run the outstanding ROADMAP phases end to end; returns (exit, report)."""
    root = Path(root)
    contract = _contract()
    if from_phase is not None and to_phase is not None and from_phase > to_phase:
        raise FlowError("from_phase must be <= to_phase")
    canary = os.environ.get(CANARY_ENV) or None
    report = {"schema_version": SCHEMA_VERSION, "command": "poteto_flow.run",
              "milestone": milestone_key, "goal": _scrub(goal, canary),
              "status": "ok", "exit_code": EXIT_OK, "phases": []}
    pf = _preflight()
    code, pre = pf.check_root(root, require_env=require_env,
                              require_clean=require_clean, env=env,
                              skip_gh=skip_gh, git_runner=git_runner)
    report["preflight"] = {"ok": bool(pre.get("ok")),
                           "findings": [_scrub(item, canary)
                                        for item in (pre.get("findings") or [])]}
    if code != pf.EXIT_OK:
        report["status"] = contract.module_outcome("poteto_flow", EXIT_FINDINGS)
        report["exit_code"] = EXIT_FINDINGS
        return EXIT_FINDINGS, report
    phases = discover_phases(root)
    if from_phase is not None:
        phases = [p for p in phases if p["number"] >= from_phase]
    if to_phase is not None:
        phases = [p for p in phases if p["number"] <= to_phase]
    if not phases:
        report["status"] = "noop"
        return EXIT_OK, report

    state = load_state(root)
    context = {"goal": goal, "milestone_key": milestone_key, "work": work,
               "linear": linear, "notion": notion, "pr_client": pr_client,
               "guard": guard, "required_checks": required_checks,
               "bypass": bypass, "merge_method": merge_method, "sleep": sleep,
               "sync_sleep": sleep, "canary": canary}
    worst = EXIT_OK
    for phase in phases:
        code, phase_result = _run_phase(root, phase, state, context=context,
                                        now=now)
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


def _worse_exit(current: int, candidate: int) -> int:
    return candidate if candidate > current else current


def status(root) -> tuple[int, dict]:
    state = load_state(root)
    phases = []
    for key in sorted(state.get("phases") or {}):
        record = state["phases"][key]
        if not isinstance(record, dict):
            continue
        phases.append({"phase_key": key,
                       "number": record.get("number"),
                       "title": record.get("title"),
                       "status": record.get("status"),
                       "blocked_reason": record.get("blocked_reason"),
                       "merge": record.get("merge")})
    return EXIT_OK, {"schema_version": SCHEMA_VERSION, "command": "poteto_flow.status",
                     "phases": phases}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _print(payload) -> None:
    print(json.dumps(payload, sort_keys=True, indent=2))


def _self_test() -> int:
    failures: list = []

    def expect(label: str, ok: bool) -> None:
        print(("PASS " if ok else "FAIL ") + label)
        if not ok:
            failures.append(label)

    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        (root / ".planning").mkdir(parents=True)
        (root / "omp-plugin" / "registry").mkdir(parents=True)
        (root / "omp-plugin" / "registry" / "tools.json").write_text(
            json.dumps({"tools": [{"name": "alpha"}]}), encoding="utf-8")
        (root / "omp-plugin" / "registry" / "skill-chains.json").write_text(
            json.dumps({"schema_version": 1, "max_depth": 2, "entries": []}),
            encoding="utf-8")
        (root / ".planning" / "ROADMAP.md").write_text(
            "# Roadmap\n\n- [ ] Phase 83: contract spine\n- [x] Phase 82: done\n",
            encoding="utf-8")
        (root / ".planning" / "STATE.md").write_text("# STATE\n", encoding="utf-8")
        phases = discover_phases(root)
        expect("discover returns only unchecked phases",
               [p["number"] for p in phases] == [83]
               and phases[0]["phase_key"] == "83-contract-spine")
        (root / ".planning" / "ROADMAP.md").write_text(
            "# Roadmap\n\n- [x] Phase 82: done\n", encoding="utf-8")
        code, report = run(root, skip_gh=True)
        expect("no outstanding phase is a clean no-op",
               code == EXIT_OK and report["status"] == "noop"
               and not _state_path(root).exists())
    return 1 if failures else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="poteto_flow.py",
                                     description="/gsd-poteto single-entrypoint phase flow")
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

    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.action:
        parser.print_help()
        return EXIT_USAGE
    try:
        if args.action == "status":
            code, payload = status(args.root)
        else:
            code, payload = run(args.root, goal=args.goal,
                                milestone_key=args.milestone,
                                from_phase=args.from_phase,
                                to_phase=args.to_phase, skip_gh=args.skip_gh,
                                require_env=args.require_env)
    except FlowError as exc:
        _print({"schema_version": SCHEMA_VERSION, "command": args.action,
                "status": "usage_error", "error": str(exc)})
        return EXIT_USAGE
    _print(payload)
    return code


if __name__ == "__main__":
    sys.exit(main())
