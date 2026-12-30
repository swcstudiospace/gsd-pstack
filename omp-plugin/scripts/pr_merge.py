#!/usr/bin/env python3
"""PR lifecycle and merge policy module for gsd-poteto (v18, stdlib only).

Pure merge evaluation bound to the exact head SHA, deterministic branch names,
idempotent find-or-create PR, deterministic PR body rendering, recorded Muse
Code Review bypass (required-check exclusion), state sidecar and audit trail.
Clients and the branch-protection guard are injected; this script never talks
to the network and never pushes directly to Main.

Rules:
- ``branch_name(milestone, phase)`` -> ``feat/<milestone>-<phase>`` (validated
  keys, <= 100 chars).
- ``evaluate`` blocks merge on: merge_conflict (unmergeable or CONFLICTING /
  DIRTY), hitl_open (any open question key), required_checks_missing (not a
  non-empty list of context names), bypass_invalid (a bypass that is
  malformed or not scoped to exactly ``branch:<head_ref>``), required checks
  not green on the exact head SHA (``required_check_missing:<ctx>`` or
  ``required_check_red:<ctx>:<state>``) and Muse (``muse_unverified``,
  ``muse_stale_head``, ``muse_below_5``, ``muse_open_comments``,
  ``muse_not_armed``).
- Bypass: ``{"type": "required-check-exclusion", "check": "Ultrathink Muse
  Review", "scope": "branch:<head_ref>", "authorised_by": ...,
  "recorded_at": ..., "reason": ...}``. Only the Muse required check may be
  excluded; a bypass never weakens the required checks and never applies to
  another branch.
- ``ensure_pr`` adopts an existing PR for the head branch before creating one;
  the branch is deterministic so a re-run never duplicates a PR.
- ``merge_pr`` passes the evaluated head SHA to client.merge. When a bypass
  applies, the injected guard relaxes the check only for the merge window and
  restores it in ``finally``; ``restore_ok`` records whether the guard snapshot
  is identical afterwards.
- Before relaxing, the guard snapshot is persisted as an intent in
  ``<root>/.gsd/_pr/relax/<phase_key>.json`` (so ``snapshot()`` must be
  JSON-serialisable and ``restore()`` must accept it back) and removed only
  once protection is verified restored. An intent left by a killed process is
  restored by ``recover_protection`` (run at the start of ``merge_pr``); while
  one stays open, ``merge_pr`` refuses with ``protection_unrestored``.
- ``render_pr_body`` renders a deterministic body with Summary, Linked issues
  (``Fixes <Linear>``), Verification evidence ids, HITL answers, Review (Muse
  5/5 record or the recorded bypass) and Known gaps; token-like strings are
  redacted.
- State: ``<root>/.gsd/_pr/<phase_key>.json`` (atomic write). Audit:
  ``<root>/.gsd/_pr/audit.jsonl`` (``merge_refused``, ``merge_failed``,
  ``merged``, ``protection_recovery`` and ``protection_restored_by_human``
  records).

Exit codes: 0 ok/eligible, 1 refused/findings, 2 usage/IO (including
``required_checks``, ``check_runs`` or ``hitl_open`` that is not a list).
CLI::

    pr_merge.py branch --milestone M --phase P
    pr_merge.py evaluate --input FILE
    pr_merge.py body --input FILE
    pr_merge.py --self-test
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections.abc import Collection, Sequence
from contextlib import AbstractContextManager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol, cast

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import core_contract  # noqa: E402
import fsio  # noqa: E402

SCHEMA_VERSION = 1
STATE_DIR = (".gsd", "_pr")
AUDIT_FILE = "audit.jsonl"
MUSE_CHECK = "Ultrathink Muse Review"
BYPASS_TYPE = "required-check-exclusion"
BYPASS_KEYS = frozenset({"type", "check", "scope", "authorised_by", "recorded_at", "reason"})
DEFAULT_MERGE_METHOD = "squash"
EXIT_OK = 0
EXIT_REFUSED = 1
EXIT_USAGE = 2
KEY_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,60}$")
HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
# Beyond core_contract.SECRET_PATTERNS: shorter token fragments, which have no
# place in a PR body or audit record, and sk-/xox tokens right after a hyphen
# (a removed diff line).
EXTRA_SECRET_RES = (
    re.compile(r"(?<=-)(?:sk-[A-Za-z0-9_-]{8,}|xox[a-z]-[A-Za-z0-9-]{10,})"),
    re.compile(r"gh[oprus]_[A-Za-z0-9_]{8,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{8,}"),
    re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{8,}"),
)


class PRMergeError(Exception):
    """Invalid input, state or malformed merge snapshot."""


class PRClient(Protocol):
    """The injected forge client."""

    def find_pr(self, head_ref: str) -> dict[str, Any] | None: ...
    def create_pr(self, head_ref: str, base: str, title: str, body: str) -> dict[str, Any]: ...
    def pr_state(self, number: int, /) -> dict[str, Any]: ...
    def check_runs(self, number: int, /) -> Sequence[object]: ...
    def muse_review(self, number: int, /) -> object: ...
    def open_hitl(self) -> Collection[object]: ...
    def merge(self, number: int, /, head_sha: str, method: str) -> dict[str, Any]: ...


class ProtectionGuard(Protocol):
    """The injected branch-protection guard."""

    def snapshot(self) -> object: ...
    def relax(self, check: str, scope: str, /) -> object: ...
    def restore(self, saved: Any, /) -> None: ...


def branch_name(milestone_key: str, phase_key: str) -> str:
    """Deterministic feature branch name derived from milestone and phase keys."""
    for label, value in (("milestone_key", milestone_key), ("phase_key", phase_key)):
        if not isinstance(value, str) or KEY_RE.fullmatch(value) is None:
            raise PRMergeError(f"{label} {value!r} must match {KEY_RE.pattern}")
    name = f"feat/{milestone_key}-{phase_key}"
    if len(name) > 100:
        raise PRMergeError(f"branch name is too long ({len(name)} > 100)")
    return name


def redact(text: object) -> str:
    """Replace token-looking strings with [REDACTED]."""
    out = core_contract.scrub(str(text), "[REDACTED]")
    for pattern in EXTRA_SECRET_RES:
        out = pattern.sub("[REDACTED]", out)
    return out


def validate_bypass(bypass: object, *, head_ref: object, required_checks: Collection[str] | None) -> list[str]:
    """Return findings for a malformed or out-of-scope Muse bypass record."""
    if not isinstance(bypass, dict):
        return ["bypass must be an object"]
    findings = []
    for key in sorted(set(bypass) - BYPASS_KEYS):
        findings.append(f"bypass: unknown key {key!r}")
    if bypass.get("type") != BYPASS_TYPE:
        findings.append(f"bypass type {bypass.get('type')!r} must be {BYPASS_TYPE!r}")
    check = bypass.get("check")
    if check != MUSE_CHECK:
        findings.append(f"bypass check {check!r} must be {MUSE_CHECK!r} (only the Muse required check may be excluded)")
    elif check not in (required_checks or ()):
        findings.append(f"bypass check {check!r} is not a required check")
    if not isinstance(head_ref, str) or not head_ref:
        findings.append("bypass head_ref must be a non-empty string")
    else:
        expected_scope = f"branch:{head_ref}"
        if bypass.get("scope") != expected_scope:
            findings.append(f"bypass scope {bypass.get('scope')!r} must equal {expected_scope!r}")
    for field in ("authorised_by", "recorded_at", "reason"):
        value = bypass.get(field)
        if not isinstance(value, str) or not value.strip():
            findings.append(f"bypass {field} must be a non-empty string")
    return findings


def bypass_applies(bypass: object, pr: dict[str, Any] | None, required_checks: Collection[str] | None) -> bool:
    if bypass is None:
        return False
    return not validate_bypass(bypass, head_ref=(pr or {}).get("head_ref"), required_checks=required_checks)


def _wrong_state(states: list[str]) -> str:
    for bad in ("failure", "cancelled", "pending", "skipped", "neutral"):
        if bad in states:
            return bad
    return next((s for s in states if s != "success"), "unknown")


def evaluate(
    pr: object,
    required_checks: Collection[str] | None,
    check_runs: Sequence[object] | None,
    muse: object,
    bypass: dict[str, Any] | None,
    hitl_open: Collection[object] | None,
) -> dict[str, Any]:
    """Evaluate the merge decision; every violated rule becomes a named blocker."""
    pr = pr if isinstance(pr, dict) else {}
    head_sha = pr.get("head_sha")
    head_ref = pr.get("head_ref")
    head_sha_valid = isinstance(head_sha, str) and HEX40_RE.fullmatch(head_sha) is not None
    blockers: list[dict[str, str]] = []
    warnings: list[str] = []
    if not head_sha_valid:
        blockers.append({"code": "pr_head_sha_invalid", "detail": f"head_sha {head_sha!r} is not a 40-hex SHA"})
    if pr.get("mergeable") is not True or pr.get("merge_state_status") in ("CONFLICTING", "DIRTY"):
        blockers.append(
            {
                "code": "merge_conflict",
                "detail": f"mergeable={pr.get('mergeable')!r} merge_state_status={pr.get('merge_state_status')!r}",
            }
        )
    if hitl_open:
        blockers.append(
            {"code": "hitl_open", "detail": "open HITL questions: " + ", ".join(sorted(str(k) for k in hitl_open))}
        )
    if not (
        isinstance(required_checks, (list, tuple))
        and required_checks
        and all(isinstance(c, str) and c for c in required_checks)
    ):
        blockers.append(
            {
                "code": "required_checks_missing",
                "detail": "required_checks must be a non-empty list of check context names",
            }
        )
        required_checks = ()
    bypass_applied = False
    if bypass is not None:
        findings = validate_bypass(bypass, head_ref=head_ref, required_checks=required_checks)
        for finding in findings:
            blockers.append({"code": "bypass_invalid", "detail": finding})
        if not findings:
            bypass_applied = True
    for context in sorted(required_checks):
        if bypass_applied and context == (bypass or {}).get("check"):
            continue
        on_head = [
            r
            for r in (check_runs or [])
            if isinstance(r, dict) and r.get("context") == context and head_sha_valid and r.get("head_sha") == head_sha
        ]
        if not on_head:
            other = sorted(
                {
                    str(r.get("head_sha", ""))
                    for r in (check_runs or [])
                    if isinstance(r, dict) and r.get("context") == context
                }
            )
            detail = f"{context}: no check run on head_sha {head_sha!r}"
            if other:
                detail += f" (found on {', '.join(h[:12] for h in other)})"
            blockers.append({"code": f"required_check_missing:{context}", "detail": detail})
            continue
        states = [str(r.get("state", "")) for r in on_head]
        if all(s == "success" for s in states):
            continue
        bad = _wrong_state(states)
        blockers.append(
            {
                "code": f"required_check_red:{context}:{bad}",
                "detail": f"{context} state {bad!r} on head_sha {head_sha!r}",
            }
        )
    if not bypass_applied:
        if not isinstance(muse, dict):
            blockers.append({"code": "muse_unverified", "detail": "no Muse 5/5 record on the PR head"})
        else:
            if muse.get("head_sha") != head_sha:
                blockers.append(
                    {
                        "code": "muse_stale_head",
                        "detail": f"Muse record head_sha {muse.get('head_sha')!r} != {head_sha!r}",
                    }
                )
            if muse.get("score") != 5:
                blockers.append({"code": "muse_below_5", "detail": f"Muse score {muse.get('score')!r} is not 5"})
            comments = muse.get("comments_open")
            if isinstance(comments, bool) or not isinstance(comments, int):
                blockers.append({"code": "muse_invalid", "detail": "Muse record comments_open must be an integer"})
            elif comments > 0:
                blockers.append({"code": "muse_open_comments", "detail": f"{comments} open Muse comments"})
            if muse.get("armed") is not True:
                blockers.append({"code": "muse_not_armed", "detail": "Muse record is not armed"})
    return {
        "eligible": not blockers,
        "head_sha": head_sha,
        "blockers": blockers,
        "bypass_applied": bypass_applied,
        "warnings": warnings,
    }


def render_pr_body(spec: object) -> str:
    """Deterministic PR body with linked issues, evidence, HITL and review record."""
    spec = spec if isinstance(spec, dict) else {}
    lines = ["## Summary", "", redact(spec.get("title") or "")]
    summary = redact(spec.get("summary") or "")
    if summary:
        lines += ["", summary]
    lines += ["", "## Linked issues", ""]
    linear = redact(spec.get("linear_issue") or "")
    lines.append(f"Fixes {linear}" if linear else "- none")
    for sub in spec.get("linear_sub_issues") or []:
        lines.append(f"- {redact(sub)}")
    lines += ["", "## Verification", ""]
    verification = spec.get("verification") or []
    if verification:
        for item in verification:
            if not isinstance(item, dict):
                continue
            lines.append(
                f"- {redact(item.get('claim_id', ''))}: "
                f"{redact(item.get('verdict', ''))} "
                f"({redact(item.get('evidence_id', ''))})"
            )
    else:
        lines.append("- none")
    lines += ["", "## HITL answers", ""]
    answers = spec.get("hitl_answers") or []
    if answers:
        for item in answers:
            if not isinstance(item, dict):
                continue
            lines.append(
                f"- {redact(item.get('key', ''))}: "
                f"{redact(item.get('statement', ''))} -> "
                f"{redact(item.get('option', ''))}"
            )
    else:
        lines.append("- none")
    lines += ["", "## Review", ""]
    bypass = spec.get("bypass")
    muse = spec.get("muse")
    if bypass:
        lines.append(
            f"- Muse Code Review bypassed: required check **{MUSE_CHECK}** "
            f"excluded for this PR only; scope `{redact(str(bypass.get('scope', '')))}`, "
            f"authorised by {redact(str(bypass.get('authorised_by', '')))} "
            f"at {redact(str(bypass.get('recorded_at', '')))}; "
            f"reason: {redact(str(bypass.get('reason', '')))}"
        )
    elif isinstance(muse, dict):
        lines.append(f"- Muse {redact(str(muse.get('score', '')))}/5 on `{redact(str(muse.get('head_sha', '')))}`")
    else:
        lines.append("- Muse Code Review not yet recorded")
    lines += ["", "## Known gaps", ""]
    gaps = spec.get("known_gaps")
    lines.append(redact(gaps) if gaps else "- none")
    return "\n".join(lines) + "\n"


def _state_path(root: Path | str, phase_key: str) -> Path:
    return Path(root).joinpath(*STATE_DIR) / f"{phase_key}.json"


def blank_state(phase_key: str) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "phase_key": phase_key,
        "milestone_key": None,
        "branch": None,
        "pr_number": None,
        "pr_url": None,
        "head_sha": None,
        "merged": False,
        "merge_commit": None,
    }


def load_state(root: Path | str, phase_key: str) -> dict[str, Any]:
    path = _state_path(root, phase_key)
    if not path.is_file():
        return blank_state(phase_key)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PRMergeError(f"state unreadable: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise PRMergeError("state has unknown schema_version")
    return data


def save_state(root: Path | str, phase_key: str, state: dict[str, Any]) -> None:
    fsio.atomic_write_json(_state_path(root, phase_key), state, mode=0o600)


def append_audit(root: Path | str, record: dict[str, Any]) -> None:
    path = Path(root).joinpath(*STATE_DIR) / AUDIT_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")
        handle.flush()


def _protection_lock(root: Path | str) -> AbstractContextManager[None]:
    return fsio.locked(Path(root).joinpath(*STATE_DIR) / "protection.lock")


def _intent_path(root: Path | str, phase_key: str) -> Path:
    return Path(root).joinpath(*STATE_DIR) / "relax" / f"{phase_key}.json"


def _write_intent(root: Path | str, intent: dict[str, Any]) -> None:
    fsio.atomic_write_json(_intent_path(root, intent["phase_key"]), intent)


def _same_protection(left: object, right: object) -> bool:
    normalised: object = json.loads(json.dumps(left))
    other: object = json.loads(json.dumps(right))
    return normalised == other


def open_intents(root: Path | str) -> list[dict[str, Any]]:
    """Protection relaxations not yet verified as restored."""
    directory = Path(root).joinpath(*STATE_DIR) / "relax"
    intents = []
    for path in sorted(directory.glob("*.json")) if directory.is_dir() else []:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        intent = data if isinstance(data, dict) else {}
        intents.append({**intent, "phase_key": path.stem})
    return intents


def _recover_locked(root: Path | str, guard: ProtectionGuard) -> list[str]:
    unrestored: list[str] = []
    for intent in open_intents(root):
        error: str | None = None
        restored = False
        if "protection" in intent:
            try:
                guard.restore(intent["protection"])
                restored = _same_protection(guard.snapshot(), intent["protection"])
            except Exception as exc:  # any guard failure keeps the intent open
                error = redact(f"{type(exc).__name__}: {exc}")
        append_audit(
            root,
            {"kind": "protection_recovery", "phase_key": intent["phase_key"], "restored": restored, "error": error},
        )
        if restored:
            _intent_path(root, intent["phase_key"]).unlink()
        else:
            unrestored.append(intent["phase_key"])
    return unrestored


def recover_protection(root: Path | str, guard: ProtectionGuard) -> list[str]:
    """Restore every open intent; returns the phase keys still unrestored."""
    with _protection_lock(root):
        return _recover_locked(root, guard)


def clear_intent(root: Path | str, phase_key: str, *, authorised_by: str) -> None:
    """Close an intent after a human restored protection by hand."""
    with _protection_lock(root):
        append_audit(
            root,
            {"kind": "protection_restored_by_human", "phase_key": phase_key, "authorised_by": redact(authorised_by)},
        )
        _intent_path(root, phase_key).unlink(missing_ok=True)


def ensure_pr(
    root: Path | str,
    phase_key: str,
    state: dict[str, Any],
    client: PRClient,
    *,
    milestone_key: str,
    title: str,
    body: str,
    base: str = "main",
) -> tuple[int, dict[str, Any]]:
    """Adopt the existing PR for the deterministic head branch or create it."""
    branch = state.get("branch") or branch_name(milestone_key, phase_key)
    existing = client.find_pr(head_ref=branch)
    created = False
    if existing:
        pr = existing
    else:
        pr = client.create_pr(head_ref=branch, base=base, title=title, body=body)
        created = True
    state = dict(state)
    state.update(
        {
            "milestone_key": milestone_key,
            "branch": branch,
            "pr_number": pr.get("number"),
            "pr_url": pr.get("url"),
            "head_sha": pr.get("head_sha"),
        }
    )
    save_state(root, phase_key, state)
    return EXIT_OK, {"created": created, "pr": pr, "branch": branch, "phase_key": phase_key, "state": state}


def merge_pr(
    root: Path | str,
    phase_key: str,
    state: dict[str, Any],
    client: PRClient,
    guard: ProtectionGuard,
    *,
    required_checks: Collection[str] | None,
    bypass: dict[str, Any] | None = None,
    merge_method: str = DEFAULT_MERGE_METHOD,
) -> tuple[int, dict[str, Any]]:
    """Evaluate the merge decision and merge only on an eligible exact head SHA."""
    with _protection_lock(root):
        unrestored = _recover_locked(root, guard) if open_intents(root) else []
        if unrestored:
            decision = {
                "eligible": False,
                "head_sha": state.get("head_sha"),
                "blockers": [
                    {
                        "code": "protection_unrestored",
                        "detail": "branch protection is still relaxed for: " + ", ".join(unrestored),
                    }
                ],
                "bypass_applied": False,
                "warnings": [],
            }
            append_audit(
                root,
                {
                    "kind": "merge_refused",
                    "phase_key": phase_key,
                    "pr_number": state.get("pr_number"),
                    "head_sha": state.get("head_sha"),
                    "blockers": decision["blockers"],
                },
            )
            return EXIT_REFUSED, decision
        return _merge_locked(
            root,
            phase_key,
            state,
            client,
            guard,
            required_checks=required_checks,
            bypass=bypass,
            merge_method=merge_method,
        )


def _merge_locked(
    root: Path | str,
    phase_key: str,
    state: dict[str, Any],
    client: PRClient,
    guard: ProtectionGuard,
    *,
    required_checks: Collection[str] | None,
    bypass: dict[str, Any] | None,
    merge_method: str,
) -> tuple[int, dict[str, Any]]:
    if state.get("merged"):
        decision = {
            "eligible": False,
            "head_sha": state.get("head_sha"),
            "blockers": [{"code": "already_merged", "detail": "state records a merged PR"}],
            "bypass_applied": False,
            "warnings": [],
        }
        append_audit(
            root,
            {
                "kind": "merge_refused",
                "phase_key": phase_key,
                "pr_number": state.get("pr_number"),
                "head_sha": state.get("head_sha"),
                "blockers": decision["blockers"],
            },
        )
        return EXIT_REFUSED, decision
    pr_number = cast(int, state.get("pr_number"))
    snapshot = client.pr_state(pr_number)
    decision = evaluate(
        snapshot,
        required_checks,
        client.check_runs(pr_number),
        client.muse_review(pr_number),
        bypass,
        client.open_hitl(),
    )
    head_sha = cast(str, snapshot.get("head_sha"))
    if not decision["eligible"]:
        append_audit(
            root,
            {
                "kind": "merge_refused",
                "phase_key": phase_key,
                "pr_number": pr_number,
                "head_sha": head_sha,
                "blockers": decision["blockers"],
            },
        )
        return EXIT_REFUSED, decision
    restore_ok: bool | None = None
    try:
        if decision["bypass_applied"]:
            before = guard.snapshot()
            record = cast(dict[str, Any], bypass)  # bypass_applied implies a record
            _write_intent(
                root,
                {
                    "schema_version": SCHEMA_VERSION,
                    "phase_key": phase_key,
                    "pr_number": pr_number,
                    "check": record["check"],
                    "scope": record["scope"],
                    "recorded_at": datetime.now(timezone.utc).isoformat(),
                    "protection": before,
                },
            )
            saved: object = None
            try:
                saved = guard.relax(record["check"], record["scope"])
                merged = client.merge(pr_number, head_sha=head_sha, method=merge_method)
            finally:
                guard.restore(saved if saved is not None else before)
                restore_ok = _same_protection(guard.snapshot(), before)
                if restore_ok:
                    _intent_path(root, phase_key).unlink()
        else:
            merged = client.merge(pr_number, head_sha=head_sha, method=merge_method)
    except BaseException as exc:
        append_audit(
            root,
            {
                "kind": "merge_failed",
                "phase_key": phase_key,
                "pr_number": pr_number,
                "head_sha": head_sha,
                "bypass_applied": decision["bypass_applied"],
                "restore_ok": restore_ok,
                "error": redact(f"{type(exc).__name__}: {exc}"),
            },
        )
        raise
    append_audit(
        root,
        {
            "kind": "merged",
            "phase_key": phase_key,
            "pr_number": pr_number,
            "head_sha": head_sha,
            "merge_commit": merged.get("merge_commit"),
            "bypass": bypass if decision["bypass_applied"] else None,
            "bypass_applied": decision["bypass_applied"],
            "restore_ok": restore_ok,
        },
    )
    state = dict(state)
    state.update({"head_sha": head_sha, "merged": True, "merge_commit": merged.get("merge_commit")})
    save_state(root, phase_key, state)
    result: dict[str, Any] = {
        "eligible": True,
        "merged": merged,
        "head_sha": head_sha,
        "bypass_applied": decision["bypass_applied"],
        "restore_ok": restore_ok,
        "blockers": [],
    }
    if restore_ok is False:
        result["blockers"] = [
            {"code": "restore_failed", "detail": "branch protection was not restored to its prior snapshot"}
        ]
        return EXIT_REFUSED, result
    return EXIT_OK, result


def _bypass(head_ref: str, **over: object) -> dict[str, Any]:
    base: dict[str, Any] = {
        "type": BYPASS_TYPE,
        "check": MUSE_CHECK,
        "scope": f"branch:{head_ref}",
        "authorised_by": "owner",
        "recorded_at": "2026-12-19T00:00:00+00:00",
        "reason": "Muse quota exhausted; owner authorised one merge",
    }
    base.update(over)
    return base


def _print(payload: object) -> None:
    print(json.dumps(payload, sort_keys=True, indent=2))


def _self_test() -> int:
    head = "a" * 40
    pr: dict[str, Any] = {
        "number": 7,
        "head_ref": "feat/v18-74-demo",
        "head_sha": head,
        "mergeable": True,
        "merge_state_status": "CLEAN",
    }
    checks: list[dict[str, Any]] = [
        {"context": "foundation", "state": "success", "head_sha": head},
        {"context": MUSE_CHECK, "state": "success", "head_sha": head},
    ]
    muse: dict[str, Any] = {"score": 5, "head_sha": head, "comments_open": 0, "armed": True}
    required = ["foundation", MUSE_CHECK]
    decision = evaluate(pr, required, checks, muse, None, [])
    if not decision["eligible"]:
        return 1
    decision = evaluate(pr, required, checks, muse, None, ["q1"])
    if decision["eligible"]:
        return 1
    if branch_name("v18", "74-demo") != "feat/v18-74-demo":
        return 1
    body = render_pr_body(
        {
            "title": "t",
            "linear_issue": "SPE-1",
            "bypass": _bypass(pr["head_ref"]),
            "muse": muse,
            "verification": [{"claim_id": "V-01", "verdict": "pass", "evidence_id": "VE-74-demo-V-01-a1"}],
            "hitl_answers": [],
        }
    )
    if "Muse Code Review bypassed" not in body or "Fixes SPE-1" not in body:
        return 1

    class FakeClient:
        def __init__(self) -> None:
            self.merged_with: tuple[int, str, str] | None = None
            self.created = 0

        def find_pr(self, head_ref: str) -> None:
            return None

        def create_pr(self, head_ref: str, base: str, title: str, body: str) -> dict[str, Any]:
            self.created += 1
            return {"number": 7, "head_ref": head_ref, "head_sha": head, "url": "https://example.invalid/pr/7"}

        def pr_state(self, number: int) -> dict[str, Any]:
            return pr

        def check_runs(self, number: int) -> list[dict[str, Any]]:
            return checks

        def muse_review(self, number: int) -> dict[str, Any]:
            return muse

        def open_hitl(self) -> list[str]:
            return []

        def merge(self, number: int, head_sha: str, method: str) -> dict[str, Any]:
            self.merged_with = (number, head_sha, method)
            return {"merge_commit": "b" * 40}

    class FakeGuard:
        def __init__(self) -> None:
            self.required = list(required)
            self.snapshots = 0

        def snapshot(self) -> tuple[str, ...]:
            self.snapshots += 1
            return tuple(self.required)

        def relax(self, check: str, scope: str) -> tuple[str, ...]:
            saved = tuple(self.required)
            self.required = [c for c in self.required if c != check]
            return saved

        def restore(self, saved: tuple[str, ...]) -> None:
            self.required = list(saved)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        client = FakeClient()
        guard = FakeGuard()
        state = load_state(root, "74-demo")
        code, out = ensure_pr(root, "74-demo", state, client, milestone_key="v18", title="t", body="b")
        if code != EXIT_OK or out["created"] is not True or client.created != 1:
            return 1
        state = load_state(root, "74-demo")
        code, out = merge_pr(
            root, "74-demo", state, client, guard, required_checks=required, bypass=_bypass(pr["head_ref"])
        )
        if code != EXIT_OK or out["restore_ok"] is not True:
            return 1
        if guard.required != required or client.merged_with != (7, head, "squash"):
            return 1
        print("ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PR lifecycle and merge policy module")
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")

    p_branch = sub.add_parser("branch")
    p_branch.add_argument("--milestone", required=True)
    p_branch.add_argument("--phase", required=True)

    p_eval = sub.add_parser("evaluate")
    p_eval.add_argument("--input", required=True)

    p_body = sub.add_parser("body")
    p_body.add_argument("--input", required=True)

    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.command:
        parser.print_help()
        return EXIT_USAGE
    if args.command == "branch":
        try:
            print(branch_name(args.milestone, args.phase))
        except PRMergeError as exc:
            _print({"status": "usage_error", "error": str(exc)})
            return EXIT_USAGE
        return EXIT_OK
    try:
        data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _print({"status": "usage_error", "error": str(exc)})
        return EXIT_USAGE
    if args.command == "evaluate":
        if not isinstance(data, dict):
            _print({"status": "usage_error", "error": "input must be a JSON object"})
            return EXIT_USAGE
        lists: dict[str, list[Any]] = {}
        for key in ("required_checks", "check_runs", "hitl_open"):
            value = data.get(key)
            if value is not None and not isinstance(value, list):
                _print({"status": "usage_error", "error": f"{key} must be a list"})
                return EXIT_USAGE
            lists[key] = value or []
        decision = evaluate(
            data.get("pr"),
            lists["required_checks"],
            lists["check_runs"],
            data.get("muse"),
            data.get("bypass"),
            lists["hitl_open"],
        )
        _print(decision)
        return EXIT_OK if decision["eligible"] else EXIT_REFUSED
    _print({"status": "ok", "body": render_pr_body(data)})
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
