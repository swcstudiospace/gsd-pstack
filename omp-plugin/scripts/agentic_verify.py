#!/usr/bin/env python3
"""Agentic Verification gate state machine for gsd-poteto phases (v18, stdlib only).

A phase reaches status ``complete`` only when every fatal claim has a passing
evidence record whose ``phase_digest`` equals the current phase digest. The
executing worker's self-assertion is never accepted as evidence: a verifier
identity equal to the phase's ``executor_identity`` is refused.

Rules:
- Claims are declared per phase: claim_id, kind, statement, verifier_ref,
  verifier_kind, fatal, expected, optional depends_on, timeout_seconds,
  independent. Unknown keys are rejected.
- Evidence is append-only. ``evidence_id = VE-<phase>-<claim>-a<attempt>``;
  each record carries the phase_digest at verification time so evidence from a
  previous plan/context revision cannot satisfy a later gate.
- ``phase_digest`` is sha256 over: schema tag, phase_key, CONTEXT.md digest
  (or "missing"), sorted PLAN* file digests, and the sorted claimed changed-file
  digests (or "missing").
- State machine: not_started -> in_progress -> verifying -> complete, with side
  states blocked_hitl and verification_failed. resume() moves a side state back
  to verifying and clears the pending HITL question.
- Transient failures (fail_transient) retry while attempt < budget (default 3).
  fail_deterministic, unverifiable, blocked_on_human and budget exhaustion set
  status blocked_hitl and record ONE batched HITL question for the phase
  carrying the failing evidence ids and logical refs.
- Non-fatal claims without a passing record mark the gate result ``partial``;
  they do not block ``complete``.

Storage: ``<repo>/.gsd/_verify/<phase_key>.json`` (Core-owned, atomic write via
same-directory temp file + os.replace). Every read-modify-write holds an
exclusive flock on ``<phase_key>.lock`` beside it.

Exit codes::

    0 EXIT_OK            ok / eligible / complete
    1 EXIT_FINDINGS      refused: invalid claims/state or self-asserted evidence
    2 EXIT_USAGE         bad arguments or unreadable state
    3 EXIT_BLOCKED       gate blocked: a human decision is pending (blocked_hitl)
    5 EXIT_VERIFICATION  gate refused: fatal claims lack passing evidence

CLI::

    agentic_verify.py init --phase K --milestone M --executor-id ID --claims FILE
                           [--changed-file P ...] [--budget N] [--repo R]
    agentic_verify.py begin --phase K [--repo R]
    agentic_verify.py verify --phase K [--repo R]
    agentic_verify.py record --phase K --claim ID --classification C
                           --verifier-id ID --verifier-kind K
                           [--verifier-ref R] [--output-digest HEX]
                           [--artifact PATH:HEX ...] [--logical-ref TEXT]
                           [--executed-at ISO] [--repo R]
    agentic_verify.py gate --phase K [--repo R]
    agentic_verify.py resume --phase K [--note TEXT] [--extra-attempts N] [--repo R]
    agentic_verify.py state --phase K [--repo R]
    agentic_verify.py digest --phase K --changed-file P [...] [--repo R]
    agentic_verify.py --self-test
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import re
import sys
import tempfile
from collections.abc import Callable, Collection, Iterable
from contextlib import AbstractContextManager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Concatenate, ParamSpec, TypeVar, cast

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

_P = ParamSpec("_P")
_R = TypeVar("_R")
_Result = tuple[int, dict[str, Any]]

SCHEMA_VERSION = 1
STATE_DIR = (".gsd", "_verify")
CLAIM_KINDS = ("checks_pass", "artifacts_exist_and_match", "acceptance_criteria_hold")
VERIFIER_KINDS = ("command", "artifact_inspection", "skill", "workbook", "human")
CLASSIFICATIONS = ("pass", "fail_transient", "fail_deterministic", "unverifiable",
                   "blocked_on_human")
STATUSES = ("not_started", "in_progress", "verifying", "complete", "blocked_hitl",
            "verification_failed")
EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_BLOCKED = 3
EXIT_VERIFICATION = 5
DEFAULT_BUDGET = 3
MAX_BUDGET = 10
CLAIM_KEYS = frozenset({
    "claim_id", "kind", "statement", "verifier_ref", "verifier_kind", "fatal",
    "expected", "depends_on", "timeout_seconds", "independent",
})
PHASE_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,60}$")
MILESTONE_KEY_RE = PHASE_KEY_RE
CLAIM_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


class VerifyError(Exception):
    """Malformed or unreadable verification state."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_rel(rel: object) -> bool:
    if not isinstance(rel, str) or not rel or "\x00" in rel:
        return False
    if Path(rel).is_absolute():
        return False
    return ".." not in Path(rel).parts


def _file_digest(path: Path) -> str | None:
    if path.is_file():
        return _sha256(path.read_bytes())
    return None


def compute_digest(repo: str | Path, phase_key: str,
                   changed_files: Iterable[str] | None) -> str:
    """Deterministic digest over the phase context, plans and changed files."""
    repo = Path(repo)
    phase_dir = repo / ".planning" / "phases" / phase_key
    context = phase_dir / "CONTEXT.md"
    ctx = "present:" + cast(str, _file_digest(context)) if context.is_file() else "missing"
    plans = []
    if phase_dir.is_dir():
        for entry in sorted(phase_dir.iterdir(), key=lambda p: p.name):
            if entry.is_file() and entry.name.startswith("PLAN"):
                plans.append(f"{entry.name}:{_file_digest(entry)}")
    plans_text = ";".join(plans) if plans else "none"
    changed = []
    for rel in sorted(set(changed_files or ())):
        if not _safe_rel(rel):
            raise VerifyError(f"changed file path escapes or is absolute: {rel!r}")
        digest = _file_digest(repo / rel)
        changed.append(f"{rel}:{digest if digest else 'missing'}")
    changed_text = ";".join(changed) if changed else "none"
    body = (f"schema=1\nphase_key={phase_key}\ncontext={ctx}\nplans={plans_text}\n"
            f"changed={changed_text}\n")
    return _sha256(body.encode("utf-8"))


def validate_claims(claims: object) -> list[str]:
    """Return findings naming the offending claim id for every violated rule."""
    findings = []
    if not isinstance(claims, list) or not claims:
        return ["claims must be a non-empty list"]
    seen: dict[str, int] = {}
    for index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            findings.append(f"claim #{index}: must be a JSON object")
            continue
        raw_id = claim.get("claim_id")
        label = raw_id if isinstance(raw_id, str) and raw_id else f"#{index}"
        unknown = sorted(set(claim) - CLAIM_KEYS)
        for key in unknown:
            findings.append(f"claim {label}: unknown key {key!r}")
        for required in ("claim_id", "kind", "statement", "verifier_ref",
                         "verifier_kind", "fatal", "expected"):
            if required not in claim:
                findings.append(f"claim {label}: missing required field {required!r}")
        cid = claim.get("claim_id")
        if not isinstance(cid, str) or CLAIM_ID_RE.fullmatch(cid) is None:
            findings.append(f"claim {label}: claim_id must match {CLAIM_ID_RE.pattern}")
        elif cid in seen:
            findings.append(f"claim {cid}: duplicate claim_id (first at #{seen[cid]})")
        else:
            seen[cid] = index
        if "kind" in claim and claim.get("kind") not in CLAIM_KINDS:
            findings.append(f"claim {label}: kind {claim.get('kind')!r} must be one of "
                            f"{', '.join(CLAIM_KINDS)}")
        statement = claim.get("statement")
        if "statement" in claim and (not isinstance(statement, str)
                                     or not statement.strip() or len(statement) > 500):
            findings.append(f"claim {label}: statement must be a non-empty string <= 500 chars")
        vref = claim.get("verifier_ref")
        if "verifier_ref" in claim and (not isinstance(vref, str) or not vref.strip()):
            findings.append(f"claim {label}: verifier_ref must be a non-empty string")
        vkind = claim.get("verifier_kind")
        if "verifier_kind" in claim and vkind not in VERIFIER_KINDS:
            findings.append(f"claim {label}: verifier_kind {vkind!r} must be one of "
                            f"{', '.join(VERIFIER_KINDS)}")
        if "fatal" in claim and not isinstance(claim.get("fatal"), bool):
            findings.append(f"claim {label}: fatal must be a boolean")
        if "expected" in claim and not isinstance(claim.get("expected"), dict):
            findings.append(f"claim {label}: expected must be an object")
        if "independent" in claim and claim.get("independent") is not True:
            findings.append(f"claim {label}: independent must be true "
                            "(a claim is never verified by its executor)")
        if "timeout_seconds" in claim:
            timeout = claim.get("timeout_seconds")
            if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
                findings.append(f"claim {label}: timeout_seconds must be a positive integer")
        if "depends_on" in claim:
            deps = claim.get("depends_on")
            if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
                findings.append(f"claim {label}: depends_on must be a list of claim ids")
    ids = set(seen)
    for index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            continue
        label = (cast(str, claim.get("claim_id")) if isinstance(claim.get("claim_id"), str)
                 else f"#{index}")
        deps = claim.get("depends_on")
        if not isinstance(deps, list):
            continue
        for dep in deps:
            if not isinstance(dep, str):
                continue
            if dep == claim.get("claim_id"):
                findings.append(f"claim {label}: depends_on names itself")
            elif dep not in ids:
                findings.append(f"claim {label}: depends_on unknown claim {dep!r}")
    return findings


def _state_path(repo: str | Path, phase_key: str) -> Path:
    if not isinstance(phase_key, str) or PHASE_KEY_RE.fullmatch(phase_key) is None:
        raise VerifyError(f"invalid phase_key {phase_key!r}")
    return Path(repo).joinpath(*STATE_DIR) / f"{phase_key}.json"


def _locked(repo: str | Path, phase_key: str) -> AbstractContextManager[None]:
    """Exclusive lock for one read-modify-write of a phase's state."""
    return fsio.locked(_state_path(repo, phase_key).with_name(f"{phase_key}.lock"))


def _serialized(
    step: Callable[Concatenate[str | Path, str, _P], _R],
) -> Callable[Concatenate[str | Path, str, _P], _R]:
    """Run a ``(repo, phase_key, ...)`` state transition under the phase lock.

    The flock is not reentrant: a wrapped step must not call another wrapped
    step or ``init_phase``. ``load_state``/``save_state`` take no lock.
    """
    @functools.wraps(step)
    def wrapper(repo: str | Path, phase_key: str,
                *args: _P.args, **kwargs: _P.kwargs) -> _R:
        with _locked(repo, phase_key):
            return step(repo, phase_key, *args, **kwargs)
    return cast("Callable[Concatenate[str | Path, str, _P], _R]", wrapper)


def load_state(repo: str | Path, phase_key: str) -> dict[str, Any] | None:
    path = _state_path(repo, phase_key)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise VerifyError(f"state unreadable: {exc}") from exc
    except ValueError as exc:
        raise VerifyError(f"state is not valid JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise VerifyError("state has unknown schema_version")
    required = ("schema_version", "phase_key", "milestone_key", "executor_identity",
                "status", "budget", "changed_files", "claims", "evidence",
                "hitl", "notes")
    for key in required:
        if key not in data:
            raise VerifyError(f"state missing key {key!r}")
    if data.get("status") not in STATUSES:
        raise VerifyError(f"state has invalid status {data.get('status')!r}")
    for key in ("claims", "evidence", "hitl", "notes", "changed_files"):
        if not isinstance(data.get(key), list):
            raise VerifyError(f"state field {key!r} must be a list")
    budget = data.get("budget")
    if isinstance(budget, bool) or not isinstance(budget, int) or budget < 1:
        raise VerifyError("state field 'budget' must be a positive integer")
    return data


def save_state(repo: str | Path, phase_key: str, state: dict[str, Any]) -> None:
    fsio.atomic_write(_state_path(repo, phase_key),
                      json.dumps(state, sort_keys=True, indent=2) + "\n",
                      fsync_dir=True)


def _require_state(repo: str | Path, phase_key: str) -> tuple[dict[str, Any], _Result | None]:
    """(state, None), or (None, refusal): callers return the refusal before using state."""
    state = load_state(repo, phase_key)
    if state is None:
        return cast("dict[str, Any]", None), (
            EXIT_FINDINGS, {"status": "findings",
                            "findings": [f"state for phase {phase_key!r} not found"]})
    return state, None


def init_phase(repo: str | Path, phase_key: str, milestone_key: str, executor_identity: str,
               claims: Collection[Any], changed_files: Iterable[str] | None = (),
               budget: int = DEFAULT_BUDGET) -> _Result:
    """Validate and store a phase's claims with status not_started."""
    findings = []
    if not isinstance(phase_key, str) or PHASE_KEY_RE.fullmatch(phase_key) is None:
        findings.append(f"phase_key {phase_key!r} must match {PHASE_KEY_RE.pattern}")
    if not isinstance(milestone_key, str) or MILESTONE_KEY_RE.fullmatch(milestone_key) is None:
        findings.append(f"milestone_key {milestone_key!r} must match {MILESTONE_KEY_RE.pattern}")
    if not isinstance(executor_identity, str) or not executor_identity.strip():
        findings.append("executor_identity must be a non-empty string")
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= MAX_BUDGET:
        findings.append(f"budget must be an integer between 1 and {MAX_BUDGET}")
    findings += validate_claims(claims)
    changed = sorted(set(changed_files or ()))
    for rel in changed:
        if not _safe_rel(rel):
            findings.append(f"changed file path escapes or is absolute: {rel!r}")
    if findings:
        return EXIT_FINDINGS, {"status": "findings", "findings": findings}
    state = {
        "schema_version": SCHEMA_VERSION,
        "phase_key": phase_key,
        "milestone_key": milestone_key,
        "executor_identity": executor_identity,
        "status": "not_started",
        "budget": budget,
        "changed_files": changed,
        "claims": list(claims),
        "evidence": [],
        "hitl": [],
        "notes": [],
    }
    with _locked(repo, phase_key):
        try:
            if load_state(repo, phase_key) is not None:
                return EXIT_FINDINGS, {"status": "findings",
                                       "findings": [f"state exists for phase {phase_key!r}"]}
        except VerifyError as exc:
            return EXIT_USAGE, {"status": "usage_error", "error": str(exc)}
        save_state(repo, phase_key, state)
    return EXIT_OK, {"status": "ok", "phase_key": phase_key,
                     "phase_status": "not_started", "claims": len(claims), "budget": budget}


@_serialized
def begin(repo: str | Path, phase_key: str) -> _Result:
    state, err = _require_state(repo, phase_key)
    if err:
        return err
    if state["status"] != "not_started":
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": [f"cannot begin from status {state['status']!r}"]}
    state["status"] = "in_progress"
    save_state(repo, phase_key, state)
    return EXIT_OK, {"status": "in_progress", "phase_key": phase_key,
                     "phase_status": "in_progress"}


@_serialized
def enter_verification(repo: str | Path, phase_key: str) -> _Result:
    state, err = _require_state(repo, phase_key)
    if err:
        return err
    if state["status"] != "in_progress":
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": [f"cannot enter verification from status "
                                            f"{state['status']!r}"]}
    state["status"] = "verifying"
    save_state(repo, phase_key, state)
    return EXIT_OK, {"status": "verifying", "phase_key": phase_key,
                     "phase_status": "verifying"}


def _add_hitl_question(state: dict[str, Any], phase_key: str) -> None:
    """Record ONE batched HITL question for the phase carrying failing evidence."""
    failed = [e for e in state["evidence"] if e.get("classification") != "pass"]
    evidence_ids = sorted({e["evidence_id"] for e in failed
                           if isinstance(e.get("evidence_id"), str)})
    logical_refs = sorted({e["logical_ref"] for e in failed
                           if isinstance(e.get("logical_ref"), str)
                           and e.get("logical_ref")})
    failed_claims = sorted({e.get("claim_id") for e in failed
                            if isinstance(e.get("claim_id"), str)})
    key = _sha256(f"phase:{phase_key}".encode("utf-8"))[:16]
    question = {
        "key": key,
        "scope": f"phase:{phase_key}",
        "statement": (f"Phase {phase_key} verification is blocked: "
                      f"{len(failed_claims)} claim(s) need a human decision"),
        "claims": failed_claims,
        "evidence_ids": evidence_ids,
        "logical_refs": logical_refs,
        "created_at": _now(),
    }
    state["hitl"] = [question]


@_serialized
def record_evidence(repo: str | Path, phase_key: str, claim_id: str, classification: str,
                    verifier_identity: str, verifier_kind: str, *,
                    verifier_ref: str | None = None, output_digest: str | None = None,
                    artifact_refs: Iterable[Any] | None = (),
                    logical_ref: str | None = None, executed_at: str | None = None,
                    supersedes: str | None = None) -> _Result:
    """Append one evidence record and apply the retry/escalation status rules."""
    state, err = _require_state(repo, phase_key)
    if err:
        return err
    if classification not in CLASSIFICATIONS:
        message = (f"classification {classification!r} must be one of "
                   f"{', '.join(CLASSIFICATIONS)}")
        return EXIT_USAGE, {"status": "usage_error", "error": message,
                            "findings": [message]}
    findings = []
    if state["status"] != "verifying":
        findings.append(f"phase is not verifying (status {state['status']!r})")
    claim: dict[str, Any] | None = None
    for item in state["claims"]:
        if item.get("claim_id") == claim_id:
            claim = item
            break
    if claim is None:
        findings.append(f"unknown claim {claim_id!r}")
    if not isinstance(verifier_identity, str) or not verifier_identity.strip():
        findings.append("verifier_identity must be a non-empty string")
    elif verifier_identity.strip() == str(state.get("executor_identity") or "").strip():
        findings.append("self_asserted: verifier_identity must differ from executor_identity")
    if verifier_kind not in VERIFIER_KINDS:
        findings.append(f"verifier_kind {verifier_kind!r} must be one of "
                        f"{', '.join(VERIFIER_KINDS)}")
    elif claim is not None and verifier_kind != claim.get("verifier_kind"):
        findings.append(f"verifier_kind {verifier_kind!r} does not match claim kind "
                        f"{claim.get('verifier_kind')!r}")
    if output_digest is not None and (not isinstance(output_digest, str)
                                      or not HEX64_RE.match(output_digest)):
        findings.append("output_digest must be 64 lowercase hex characters or None")
    refs = []
    for index, ref in enumerate(artifact_refs or ()):
        if not isinstance(ref, dict) or set(ref) != {"path", "digest"}:
            findings.append(f"artifact_refs[{index}] must have exactly path and digest")
            continue
        if not _safe_rel(ref.get("path")):
            findings.append(f"artifact_refs[{index}].path escapes or is absolute: "
                            f"{ref.get('path')!r}")
        if not isinstance(ref.get("digest"), str) or not HEX64_RE.match(ref.get("digest", "")):
            findings.append(f"artifact_refs[{index}].digest must be 64 lowercase hex characters")
        refs.append({"path": ref.get("path"), "digest": ref.get("digest")})
    if logical_ref is not None and (not isinstance(logical_ref, str) or not logical_ref.strip()):
        findings.append("logical_ref must be a non-empty string or None")
    known_evidence_ids = {e.get("evidence_id") for e in state["evidence"]
                          if isinstance(e, dict)}
    if supersedes is not None:
        if not isinstance(supersedes, str) or not supersedes.strip():
            findings.append("supersedes must be an evidence id or None")
        elif supersedes not in known_evidence_ids:
            findings.append(f"supersedes references unknown evidence id {supersedes!r}")
    if executed_at is None:
        executed_value = _now()
    elif not isinstance(executed_at, str) or not executed_at.strip():
        findings.append("executed_at must be an ISO-8601 string")
        executed_value = ""
    else:
        try:
            datetime.fromisoformat(executed_at.replace("Z", "+00:00"))
        except ValueError:
            findings.append(f"executed_at is not ISO-8601: {executed_at!r}")
        executed_value = executed_at
    if findings:
        return EXIT_FINDINGS, {"status": "findings", "findings": findings}
    try:
        digest = compute_digest(repo, phase_key, state.get("changed_files") or ())
    except VerifyError as exc:
        return EXIT_FINDINGS, {"status": "findings", "findings": [str(exc)]}
    prior = [e for e in state["evidence"] if e.get("claim_id") == claim_id]
    if prior and classification == "pass":
        last = prior[-1]
        if (last.get("phase_digest") == digest
                and last.get("classification") == "pass"
                and last.get("verifier_identity") == verifier_identity
                and last.get("verifier_kind") == verifier_kind
                and last.get("output_digest") == output_digest):
            return EXIT_OK, {"status": state["status"], "idempotent": True,
                             "evidence": last,
                             "phase_status": state["status"], "retry": False,
                             "escalated": False}
    attempt = len(prior) + 1
    record = {
        "evidence_id": f"VE-{phase_key}-{claim_id}-a{attempt}",
        "phase_key": phase_key,
        "claim_id": claim_id,
        "phase_digest": digest,
        "attempt": attempt,
        "verifier_ref": (verifier_ref if verifier_ref is not None
                         else cast("dict[str, Any]", claim).get("verifier_ref")),
        "verifier_identity": verifier_identity,
        "verifier_kind": verifier_kind,
        "classification": classification,
        "output_digest": output_digest,
        "artifact_refs": refs,
        "logical_ref": logical_ref,
        "executed_at": executed_value,
        "supersedes": supersedes,
    }
    state["evidence"].append(record)
    retry = False
    escalated = False
    if classification == "pass":
        pass
    elif classification == "fail_transient":
        if attempt < int(state["budget"]):
            retry = True
        else:
            escalated = True
    else:
        escalated = True
    if escalated:
        state["status"] = "blocked_hitl"
        _add_hitl_question(state, phase_key)
    save_state(repo, phase_key, state)
    return EXIT_OK, {"status": state["status"], "idempotent": False,
                     "evidence": record, "phase_status": state["status"],
                     "retry": retry, "escalated": escalated}


@_serialized
def resume(repo: str | Path, phase_key: str, note: str = "",
           extra_attempts: int = 0) -> _Result:
    state, err = _require_state(repo, phase_key)
    if err:
        return err
    if state["status"] not in ("blocked_hitl", "verification_failed"):
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": [f"cannot resume from status "
                                            f"{state['status']!r}"]}
    if isinstance(extra_attempts, bool) or not isinstance(extra_attempts, int) \
            or extra_attempts < 0:
        message = "extra_attempts must be a non-negative integer"
        return EXIT_USAGE, {"status": "usage_error", "error": message,
                            "findings": [message]}
    state["status"] = "verifying"
    state["hitl"] = []
    if extra_attempts:
        state["budget"] = int(state["budget"]) + extra_attempts
    if note:
        state["notes"] = list(state.get("notes") or []) + [str(note)]
    save_state(repo, phase_key, state)
    return EXIT_OK, {"status": "verifying", "phase_key": phase_key,
                     "phase_status": "verifying", "budget": state["budget"]}


@_serialized
def gate(repo: str | Path, phase_key: str) -> _Result:
    """Evaluate whether the phase may complete; save the resulting status."""
    state, err = _require_state(repo, phase_key)
    if err:
        return err
    status = state["status"]
    if status == "blocked_hitl":
        return EXIT_BLOCKED, {"status": "blocked_hitl", "phase_key": phase_key,
                              "phase_status": status,
                              "blockers": [{"code": "blocked_hitl",
                                            "detail": "a human decision is pending"}],
                              "hitl": list(state.get("hitl") or [])}
    if status in ("not_started", "in_progress"):
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": [f"phase is not verifying (status {status!r})"]}
    try:
        digest = compute_digest(repo, phase_key, state.get("changed_files") or ())
    except VerifyError as exc:
        return EXIT_FINDINGS, {"status": "findings", "findings": [str(exc)]}
    by_claim: dict[Any, list[dict[str, Any]]] = {}
    for record in state["evidence"]:
        if record.get("phase_digest") != digest:
            continue
        if record.get("verifier_identity") == state.get("executor_identity"):
            continue
        by_claim.setdefault(record.get("claim_id"), []).append(record)
    blockers = []
    partial = []
    for claim in sorted(state["claims"], key=lambda c: c.get("claim_id", "")):
        cid = claim.get("claim_id")
        records = by_claim.get(cid, [])
        if any(e.get("classification") == "pass" for e in records):
            continue
        detail = f"claim {cid}: no passing evidence on the current phase digest"
        last = records[-1] if records else None
        if last is None:
            prior_all = [r for r in state["evidence"]
                         if isinstance(r, dict) and r.get("claim_id") == cid]
            last = prior_all[-1] if prior_all else None
        if last is not None:
            detail += f" (latest {last.get('evidence_id')} classification " \
                      f"{last.get('classification')})"
        if claim.get("fatal", True):
            blockers.append({"code": "claim_unverified", "claim_id": cid, "detail": detail})
        else:
            partial.append(cid)
    if blockers:
        state["status"] = "verification_failed"
        save_state(repo, phase_key, state)
        return EXIT_VERIFICATION, {"status": "verification_failed", "phase_key": phase_key,
                                   "phase_digest": digest, "blockers": blockers,
                                   "partial": partial}
    state["status"] = "complete"
    save_state(repo, phase_key, state)
    return EXIT_OK, {"status": "complete", "phase_key": phase_key, "phase_digest": digest,
                     "blockers": [], "partial": partial}


def get_status(repo: str | Path, phase_key: str) -> _Result:
    state, err = _require_state(repo, phase_key)
    if err:
        return err
    try:
        digest = compute_digest(repo, phase_key, state.get("changed_files") or ())
    except VerifyError as exc:
        return EXIT_FINDINGS, {"status": "findings", "findings": [str(exc)]}
    passed = sorted({e.get("claim_id") for e in state["evidence"]
                     if e.get("classification") == "pass"
                     and e.get("phase_digest") == digest})
    claim_ids = {c.get("claim_id") for c in state["claims"] if isinstance(c, dict)}
    passed_count = len([cid for cid in passed if cid in claim_ids])
    fatal = [c for c in state["claims"] if c.get("fatal", True)]
    hitl_count = len(state.get("hitl") or [])
    return EXIT_OK, {"status": state["status"], "phase_key": phase_key,
                     "phase_status": state["status"], "digest": digest,
                     "phase_digest": digest, "claims": len(state["claims"]),
                     "claims_total": len(state["claims"]),
                     "claims_passed": passed_count,
                     "fatal_claims": len(fatal),
                     "passed_claims": passed, "budget": state["budget"],
                     "evidence": len(state["evidence"]),
                     "hitl": hitl_count, "hitl_count": hitl_count}


def _parse_artifacts(values: Iterable[str] | None) -> list[dict[str, str]]:
    refs = []
    for raw in values or ():
        if ":" not in raw:
            raise argparse.ArgumentTypeError(f"--artifact expects PATH:HEX, got {raw!r}")
        path, digest = raw.rsplit(":", 1)
        refs.append({"path": path, "digest": digest})
    return refs


def _load_claims_file(path: str) -> Any:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict) and isinstance(data.get("claims"), list):
        return data["claims"]
    return data


def _print(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, sort_keys=True, indent=2))


def _self_test() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        phase_dir = root / ".planning" / "phases" / "74-demo"
        phase_dir.mkdir(parents=True)
        (phase_dir / "CONTEXT.md").write_text("# ctx\n", encoding="utf-8")
        (phase_dir / "PLAN.md").write_text("# plan\n", encoding="utf-8")
        claims = [
            {"claim_id": "V-01", "kind": "checks_pass", "statement": "unit tests pass",
             "verifier_ref": "pytest", "verifier_kind": "command", "fatal": True,
             "expected": {"exit_code": 0}},
            {"claim_id": "V-02", "kind": "artifacts_exist_and_match",
             "statement": "SUMMARY exists", "verifier_ref": "inspect",
             "verifier_kind": "artifact_inspection", "fatal": False, "expected": {}},
        ]
        code, payload = init_phase(root, "74-demo", "v18", "worker-1", claims, ["CONTEXT.md"])
        if code != EXIT_OK:
            return 1
        if begin(root, "74-demo")[0] != EXIT_OK:
            return 1
        if enter_verification(root, "74-demo")[0] != EXIT_OK:
            return 1
        code, payload = record_evidence(root, "74-demo", "V-01", "pass", "worker-1",
                                        "command")
        if code != EXIT_FINDINGS:
            return 1
        if record_evidence(root, "74-demo", "V-01", "pass", "verifier-1", "command",
                           output_digest="0" * 64)[0] != EXIT_OK:
            return 1
        code, payload = gate(root, "74-demo")
        if code != EXIT_OK or payload.get("status") != "complete":
            return 1
        if payload.get("partial") != ["V-02"]:
            return 1
        print("ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Agentic Verification gate state machine")
    parser.add_argument("--self-test", action="store_true")
    default_repo = str(Path(__file__).resolve().parents[2])
    sub = parser.add_subparsers(dest="command")

    p_init = sub.add_parser("init")
    p_init.add_argument("--phase", required=True)
    p_init.add_argument("--milestone", required=True)
    p_init.add_argument("--executor-id", required=True)
    p_init.add_argument("--claims", required=True)
    p_init.add_argument("--changed-file", action="append")
    p_init.add_argument("--budget", type=int, default=DEFAULT_BUDGET)
    p_init.add_argument("--repo", default=default_repo)

    p_begin = sub.add_parser("begin")
    p_begin.add_argument("--phase", required=True)
    p_begin.add_argument("--repo", default=default_repo)

    p_verify = sub.add_parser("verify")
    p_verify.add_argument("--phase", required=True)
    p_verify.add_argument("--repo", default=default_repo)

    p_record = sub.add_parser("record")
    p_record.add_argument("--phase", required=True)
    p_record.add_argument("--claim", required=True)
    p_record.add_argument("--classification", required=True)
    p_record.add_argument("--verifier-id", required=True)
    p_record.add_argument("--verifier-kind", required=True)
    p_record.add_argument("--verifier-ref", default=None)
    p_record.add_argument("--output-digest", default=None)
    p_record.add_argument("--artifact", action="append")
    p_record.add_argument("--logical-ref", default=None)
    p_record.add_argument("--executed-at", default=None)
    p_record.add_argument("--repo", default=default_repo)

    p_gate = sub.add_parser("gate")
    p_gate.add_argument("--phase", required=True)
    p_gate.add_argument("--repo", default=default_repo)

    p_resume = sub.add_parser("resume")
    p_resume.add_argument("--phase", required=True)
    p_resume.add_argument("--note", default="")
    p_resume.add_argument("--extra-attempts", type=int, default=0)
    p_resume.add_argument("--repo", default=default_repo)

    p_state = sub.add_parser("state")
    p_state.add_argument("--phase", required=True)
    p_state.add_argument("--repo", default=default_repo)

    p_digest = sub.add_parser("digest")
    p_digest.add_argument("--phase", required=True)
    p_digest.add_argument("--changed-file", action="append")
    p_digest.add_argument("--repo", default=default_repo)

    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.command:
        parser.print_help()
        return EXIT_USAGE
    try:
        if args.command == "init":
            try:
                claims = _load_claims_file(args.claims)
            except (OSError, ValueError) as exc:
                _print({"status": "usage_error", "error": str(exc)})
                return EXIT_USAGE
            code, payload = init_phase(args.repo, args.phase, args.milestone,
                                       args.executor_id, claims, args.changed_file,
                                       args.budget)
        elif args.command == "begin":
            code, payload = begin(args.repo, args.phase)
        elif args.command == "verify":
            code, payload = enter_verification(args.repo, args.phase)
        elif args.command == "record":
            try:
                artifacts = _parse_artifacts(args.artifact)
            except argparse.ArgumentTypeError as exc:
                _print({"status": "usage_error", "error": str(exc)})
                return EXIT_USAGE
            code, payload = record_evidence(
                args.repo, args.phase, args.claim, args.classification,
                args.verifier_id, args.verifier_kind, verifier_ref=args.verifier_ref,
                output_digest=args.output_digest, artifact_refs=artifacts,
                logical_ref=args.logical_ref, executed_at=args.executed_at)
        elif args.command == "gate":
            code, payload = gate(args.repo, args.phase)
        elif args.command == "resume":
            code, payload = resume(args.repo, args.phase, note=args.note,
                                   extra_attempts=args.extra_attempts)
        elif args.command == "state":
            code, payload = get_status(args.repo, args.phase)
        else:
            try:
                digest = compute_digest(args.repo, args.phase, args.changed_file)
            except VerifyError as exc:
                _print({"status": "findings", "findings": [str(exc)]})
                return EXIT_FINDINGS
            code, payload = EXIT_OK, {"status": "ok", "phase_key": args.phase,
                                      "phase_digest": digest}
    except VerifyError as exc:
        _print({"status": "usage_error", "error": str(exc)})
        return EXIT_USAGE
    _print(payload)
    return code


if __name__ == "__main__":
    sys.exit(main())
