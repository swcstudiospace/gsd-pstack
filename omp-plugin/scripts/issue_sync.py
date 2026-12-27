#!/usr/bin/env python3
"""Idempotent Linear -> Notion phase-issue sync engine (stdlib only).

Purpose: project a milestone as a Linear parent issue and each phase as a
Linear sub-issue, then mirror the managed fields to Notion with a stable
correlation token. Linear is the source of truth; Notion divergence is
logged and overwritten with Linear values.

Rules:
- Clients are injected (``linear_client`` and ``notion_client``), each
  exposing ``lookup(key) -> str | None``, ``create(key, payload) -> str``,
  ``update(remote_id, payload) -> None`` and ``read(remote_id) -> dict``.
  No transport module or network call exists in this script.
- Managed-field allowlists are deny-by-default: a payload key outside
  ``LINEAR_MANAGED_FIELDS`` / ``NOTION_MANAGED_FIELDS`` raises ``SyncError``
  before any client call. Human-authored fields are never sent or stored.
- Adopt-before-create: an existing state id is reused; otherwise the
  correlation token (Linear: ``gsd-poteto:<milestone>[:<phase>]``, Notion:
  the Linear identifier) is looked up before any create, so an interrupted
  run never duplicates a remote item.
- Retryable client failures (``RateLimited`` / ``Unavailable``) retry with
  bounded exponential backoff through an injected ``sleep``; exhausted
  failures append a pending record (degraded, exit 3) and processing
  continues with the remaining entities.
- State is written atomically (temp file in the state directory then
  ``os.replace``).

Storage: ``<root>/.gsd/_issuesync/state.json`` (schema_version 1), holding
the milestone and per-phase remote ids, correlation tokens, status,
blocked_reason, pr_ref, synced_at, pending records and divergences.

Exit codes:
    0 EXIT_OK        sync/status clean (no pending work)
    1 EXIT_FINDINGS  items invalid (findings listed; nothing written/called)
    2 EXIT_USAGE     bad arguments, unreadable input/state or client file
    3 EXIT_DEGRADED  pending records remain after processing

CLI:
    issue_sync.py sync   --items FILE --root R [--client FILE.py]
                         [--dry-run] [--now TS]
    issue_sync.py status --root R
    issue_sync.py --self-test

Examples:
    issue_sync.py sync --items items.json --root . --dry-run
    issue_sync.py sync --items items.json --root . --client clients.py
    issue_sync.py status --root .
    python3 omp-plugin/scripts/issue_sync.py --self-test
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
import tempfile
import time
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol, TypeVar, cast

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

SCHEMA_VERSION = 1
STATE_DIR = (".gsd", "_issuesync")
STATE_FILE = "state.json"
SYNC_STATUSES = ("not-started", "in-progress", "blocked", "verification-failed", "complete")
PHASE_STATUS_MAP = {
    "not_started": "not-started",
    "not-started": "not-started",
    "in_progress": "in-progress",
    "in-progress": "in-progress",
    "verifying": "in-progress",
    "blocked_hitl": "blocked",
    "verification_failed": "verification-failed",
    "complete": "complete",
    "done": "complete",
}
LINEAR_MANAGED_FIELDS = frozenset(
    {
        "title",
        "description",
        "state",
        "blocked_reason",
        "correlation_token",
        "phase_key",
        "pr_ref",
    }
)
NOTION_MANAGED_FIELDS = frozenset(
    {
        "Name",
        "Status",
        "Linear ID",
        "Blocked Reason",
        "Correlation Token",
        "PR URL",
    }
)
KEY_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,60}$")
PR_REF_RE = re.compile(r"^#\d+$")
MAX_TRIES = 3
MAX_TRIES_CAP = 10
MAX_TITLE_CHARS = 300
BACKOFF_BASE = 0.5
BACKOFF_CAP = 8.0
EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_DEGRADED = 3


class SyncError(Exception):
    """Invalid input/state, unknown managed field or client/protocol error."""


class RateLimited(Exception):
    """Retryable client failure: transient rate limit."""


class Unavailable(Exception):
    """Retryable client failure: remote service unavailable."""


class IssueClient(Protocol):
    """The injected Linear / Notion client surface."""

    def lookup(self, key: str) -> str | None: ...

    def create(self, key: str, payload: dict[str, Any]) -> str: ...

    def update(self, remote_id: str, payload: dict[str, Any]) -> None: ...

    def read(self, remote_id: str) -> object: ...


_T = TypeVar("_T")


# ---------------------------------------------------------------------------
# Constants helpers
# ---------------------------------------------------------------------------


def correlation_token(milestone_key: str, phase_key: str | None = None) -> str:
    """Stable correlation token identifying a milestone or phase entity."""
    if phase_key is None:
        return f"gsd-poteto:{milestone_key}"
    return f"gsd-poteto:{milestone_key}:{phase_key}"


def sync_status(phase_status: object) -> str:
    """Map an item phase status to a canonical sync status."""
    if not isinstance(phase_status, str) or phase_status not in PHASE_STATUS_MAP:
        raise SyncError(f"unknown phase status: {phase_status!r}")
    return PHASE_STATUS_MAP[phase_status]


def validate_managed(payload: object, allowlist: Iterable[str], *, entity: str = "") -> None:
    """Reject any payload key outside the managed-field allowlist."""
    if not isinstance(payload, dict):
        raise SyncError(f"{entity or 'payload'}: payload must be an object")
    unknown = sorted(set(payload.keys()) - set(allowlist))
    if unknown:
        label = f"{entity}: " if entity else ""
        raise SyncError(f"{label}unknown managed field(s): {', '.join(unknown)}")


# ---------------------------------------------------------------------------
# Item validation
# ---------------------------------------------------------------------------


def _title_finding(label: str, title: object) -> str | None:
    if not isinstance(title, str) or not title.strip():
        return f"{label}: title must be a non-empty string"
    if len(title) > MAX_TITLE_CHARS:
        return f"{label}: title exceeds {MAX_TITLE_CHARS} characters"
    return None


def _status_finding(label: str, raw_status: object, reason: object) -> list[str]:
    findings: list[str] = []
    try:
        desired = sync_status(raw_status)
    except SyncError:
        findings.append(f"{label}: unknown status {raw_status!r}")
        return findings
    if reason is not None and not isinstance(reason, str):
        findings.append(f"{label}: blocked_reason must be a string")
        return findings
    if desired in ("blocked", "verification-failed"):
        if not isinstance(reason, str) or not reason.strip():
            findings.append(f"{label}: status {desired!r} requires a non-empty blocked_reason")
    elif isinstance(reason, str) and reason.strip():
        findings.append(f"{label}: status {desired!r} must not carry a blocked_reason")
    return findings


def validate_items(items: object) -> list[str]:
    """Return findings for invalid items input (empty list when valid)."""
    findings: list[str] = []
    if not isinstance(items, dict):
        return ["items: must be a JSON object"]
    milestone = items.get("milestone")
    if not isinstance(milestone, dict):
        findings.append("milestone: missing or not an object")
    else:
        key = milestone.get("key")
        label = f"milestone {key!r}" if key is not None else "milestone"
        if not isinstance(key, str) or not KEY_RE.fullmatch(key):
            findings.append(f"{label}: invalid key {key!r}")
        title = _title_finding(label, milestone.get("title"))
        if title:
            findings.append(title)
        raw_status = milestone.get("status")
        if raw_status is not None:
            findings.extend(_status_finding(label, raw_status, milestone.get("blocked_reason")))
    phases = items.get("phases")
    if not isinstance(phases, list):
        findings.append("phases: missing or not a list")
        return findings
    seen: set[str] = set()
    for index, phase in enumerate(phases):
        if not isinstance(phase, dict):
            findings.append(f"phases[{index}]: must be an object")
            continue
        key = phase.get("key")
        label = f"phase {key!r}" if key is not None else f"phases[{index}]"
        if not isinstance(key, str) or not KEY_RE.fullmatch(key):
            findings.append(f"{label}: invalid key {key!r}")
        elif key in seen:
            findings.append(f"{label}: duplicate phase key {key!r}")
        else:
            seen.add(key)
        title = _title_finding(label, phase.get("title"))
        if title:
            findings.append(title)
        findings.extend(_status_finding(label, phase.get("status"), phase.get("blocked_reason")))
        pr_ref = phase.get("pr_ref")
        if pr_ref is not None:
            if not isinstance(pr_ref, str) or not PR_REF_RE.fullmatch(pr_ref):
                findings.append(f"{label}: invalid pr_ref {pr_ref!r}")
    return findings


# ---------------------------------------------------------------------------
# State storage
# ---------------------------------------------------------------------------


def _new_record(linear_field: str) -> dict[str, Any]:
    return {
        linear_field: None,
        "notion_page": None,
        "correlation_token": None,
        "status": None,
        "blocked_reason": None,
        "pr_ref": None,
        "synced_at": None,
    }


def blank_state() -> dict[str, Any]:
    """Return an empty schema-versioned state object."""
    return {
        "schema_version": SCHEMA_VERSION,
        "milestone": _new_record("linear_id"),
        "phases": {},
        "pending": [],
        "divergences": [],
        "updated_at": None,
    }


def _state_path(root: str | Path) -> Path:
    return Path(root).joinpath(*STATE_DIR, STATE_FILE)


def _normalize_record(raw: object, linear_field: str, label: str) -> dict[str, Any]:
    base = _new_record(linear_field)
    if raw is None:
        return base
    if not isinstance(raw, dict):
        raise SyncError(f"state: {label} must be an object")
    for field in base:
        if field in raw and raw[field] is not None:
            value = raw[field]
            if field in (linear_field, "notion_page", "synced_at") and not isinstance(value, str):
                raise SyncError(f"state: {label}.{field} must be a string")
            base[field] = value
    return base


def _normalize_state(data: dict[str, Any]) -> dict[str, Any]:
    state = blank_state()
    state["milestone"] = _normalize_record(data.get("milestone"), "linear_id", "milestone")
    phases_raw = data.get("phases")
    if phases_raw is None:
        phases_raw = {}
    if not isinstance(phases_raw, dict):
        raise SyncError("state: phases must be an object")
    for key, value in phases_raw.items():
        if not isinstance(key, str) or not KEY_RE.fullmatch(key):
            raise SyncError(f"state: invalid phase key {key!r}")
        state["phases"][key] = _normalize_record(value, "linear_issue", f"phases[{key!r}]")
    for field in ("pending", "divergences"):
        raw_list = data.get(field)
        if raw_list is None:
            raw_list = []
        if not isinstance(raw_list, list):
            raise SyncError(f"state: {field} must be a list")
        state[field] = list(raw_list)
    if data.get("updated_at") is not None:
        state["updated_at"] = data["updated_at"]
    return state


def load_state(root: str | Path) -> dict[str, Any]:
    """Load state from ``<root>/.gsd/_issuesync/state.json`` (blank if absent)."""
    path = _state_path(root)
    if not path.exists():
        return blank_state()
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except OSError as exc:
        raise SyncError(f"cannot read state file: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SyncError(f"invalid state JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise SyncError("state: file must contain a JSON object")
    version = data.get("schema_version")
    if version != SCHEMA_VERSION:
        raise SyncError(f"state: unsupported schema_version {version!r}")
    return _normalize_state(data)


def save_state(root: str | Path, state: dict[str, Any]) -> None:
    """Atomically write state (temp file in state dir then ``os.replace``)."""
    try:
        fsio.atomic_write_json(_state_path(root), state, mode=0o600)
    except OSError as exc:
        raise SyncError(f"cannot write state file: {exc}") from exc


# ---------------------------------------------------------------------------
# Payload construction
# ---------------------------------------------------------------------------


def _build_linear_payload(
    entity: str,
    title: str,
    description: str,
    desired: str,
    blocked_reason: str | None,
    token: str,
    phase_key: str | None,
    pr_ref: str | None,
) -> dict[str, Any]:
    payload = {
        "title": title,
        "description": description,
        "state": desired,
        "blocked_reason": blocked_reason,
        "correlation_token": token,
    }
    if phase_key is not None:
        payload["phase_key"] = phase_key
    if pr_ref is not None:
        payload["pr_ref"] = pr_ref
    validate_managed(payload, LINEAR_MANAGED_FIELDS, entity=entity)
    return payload


def _build_notion_payload(
    entity: str, title: str, desired: str, linear_id: str, blocked_reason: str | None, token: str, pr_ref: str | None
) -> dict[str, Any]:
    payload = {
        "Name": title,
        "Status": desired,
        "Linear ID": linear_id,
        "Blocked Reason": blocked_reason or "",
        "Correlation Token": token,
        "PR URL": pr_ref or "",
    }
    validate_managed(payload, NOTION_MANAGED_FIELDS, entity=entity)
    return payload


# ---------------------------------------------------------------------------
# Retry / entity processing helpers
# ---------------------------------------------------------------------------


def _retry(fn: Callable[..., _T], args: tuple[object, ...], sleep: Callable[[float], object], max_tries: int) -> _T:
    """Call ``fn(*args)`` retrying RateLimited/Unavailable with backoff."""
    for attempt in range(max_tries):
        try:
            return fn(*args)
        except (RateLimited, Unavailable):
            if attempt == max_tries - 1:
                raise
            sleep(min(BACKOFF_BASE * (2**attempt), BACKOFF_CAP))
    raise SyncError("retry loop exited without a result")


def _failure_reason(exc: Exception) -> str:
    return "rate_limited" if isinstance(exc, RateLimited) else "unavailable"


def _add_pending(state: dict[str, Any], record: dict[str, Any]) -> None:
    target, entity = record["target"], record["entity"]
    state["pending"] = [
        entry for entry in state["pending"] if not (entry.get("target") == target and entry.get("entity") == entity)
    ]
    state["pending"].append(record)


def _clear_pending(state: dict[str, Any], target: str, entity: str) -> None:
    state["pending"] = [
        entry for entry in state["pending"] if not (entry.get("target") == target and entry.get("entity") == entity)
    ]


def _milestone_desired(milestone: dict[str, Any]) -> str:
    raw = milestone.get("status")
    if raw is None:
        return "in-progress"
    return sync_status(raw)


def _entity_specs(items: dict[str, Any]) -> list[dict[str, Any]]:
    """Return milestone then phases (sorted by key) as processing specs."""
    milestone = items["milestone"]
    mkey = milestone["key"]
    specs: list[dict[str, Any]] = [
        {
            "kind": "milestone",
            "entity": "milestone",
            "key": mkey,
            "title": milestone["title"],
            "description": milestone["title"],
            "desired": _milestone_desired(milestone),
            "blocked_reason": milestone.get("blocked_reason"),
            "pr_ref": None,
            "token": correlation_token(mkey),
            "phase_key": None,
        }
    ]
    phases = sorted(items.get("phases") or [], key=lambda p: p["key"])
    for phase in phases:
        key = phase["key"]
        specs.append(
            {
                "kind": "phase",
                "entity": key,
                "key": key,
                "title": phase["title"],
                "description": phase["title"],
                "desired": sync_status(phase["status"]),
                "blocked_reason": phase.get("blocked_reason"),
                "pr_ref": phase.get("pr_ref"),
                "token": correlation_token(mkey, key),
                "phase_key": key,
            }
        )
    return specs


def _entity_record(state: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    if spec["kind"] == "milestone":
        return cast("dict[str, Any]", state["milestone"])
    key = spec["key"]
    if key not in state["phases"]:
        state["phases"][key] = _new_record("linear_issue")
    return cast("dict[str, Any]", state["phases"][key])


def _record_progress(record: dict[str, Any], spec: dict[str, Any], now: str) -> None:
    record["correlation_token"] = spec["token"]
    record["status"] = spec["desired"]
    record["blocked_reason"] = spec["blocked_reason"]
    record["pr_ref"] = spec["pr_ref"]
    record["synced_at"] = now


# ---------------------------------------------------------------------------
# Sync
# ---------------------------------------------------------------------------


def sync(
    root: str | Path,
    items: dict[str, Any],
    linear_client: IssueClient,
    notion_client: IssueClient,
    *,
    now: str | None = None,
    sleep: Callable[[float], object] | None = None,
    max_tries: int = MAX_TRIES,
) -> tuple[int, dict[str, Any]]:
    """Synchronise items to Linear then mirror managed fields to Notion.

    Returns ``(exit_code, result)``.  Exit 3 when pending records remain,
    0 when clean; validation failures return 1 and write nothing.
    """
    findings = validate_items(items)
    if findings:
        return EXIT_FINDINGS, {"status": "findings", "findings": findings}
    if now is None:
        now = datetime.now(timezone.utc).isoformat()
    if sleep is None:
        sleep = time.sleep
    tries = max(1, min(int(max_tries), MAX_TRIES_CAP))
    state = load_state(root)
    specs = _entity_specs(items)
    creates = {"linear": 0, "notion": 0}
    updates = {"linear": 0, "notion": 0}
    entities: list[dict[str, Any]] = []

    for spec in specs:
        entity = spec["entity"]
        record = _entity_record(state, spec)
        linear_field = "linear_id" if spec["kind"] == "milestone" else "linear_issue"
        linear_payload = _build_linear_payload(
            entity,
            spec["title"],
            spec["description"],
            spec["desired"],
            spec["blocked_reason"],
            spec["token"],
            spec["phase_key"],
            spec["pr_ref"],
        )
        known_lid = record.get(linear_field)
        # Validate the Notion payload keys before any client call.
        _build_notion_payload(
            entity,
            spec["title"],
            spec["desired"],
            known_lid or "",
            spec["blocked_reason"],
            spec["token"],
            spec["pr_ref"],
        )

        lid = known_lid
        linear_ok = False
        notion_ok = False
        try:
            if not lid:
                found = _retry(linear_client.lookup, (spec["token"],), sleep, tries)
                if found:
                    lid = found
                    _retry(linear_client.update, (lid, linear_payload), sleep, tries)
                    updates["linear"] += 1
                else:
                    lid = _retry(linear_client.create, (spec["token"], linear_payload), sleep, tries)
                    creates["linear"] += 1
            else:
                _retry(linear_client.update, (lid, linear_payload), sleep, tries)
                updates["linear"] += 1
        except (RateLimited, Unavailable) as exc:
            pending_op = "update" if lid else "create"
            pending_key = lid if pending_op == "update" else spec["token"]
            _add_pending(
                state,
                {
                    "target": "linear",
                    "entity": entity,
                    "op": pending_op,
                    "key": pending_key,
                    "payload": linear_payload,
                    "reason": _failure_reason(exc),
                    "recorded_at": now,
                },
            )
        else:
            linear_ok = True
            record[linear_field] = lid
            _record_progress(record, spec, now)
            _clear_pending(state, "linear", entity)

        if lid and linear_ok:
            notion_payload = _build_notion_payload(
                entity, spec["title"], spec["desired"], lid, spec["blocked_reason"], spec["token"], spec["pr_ref"]
            )
            page_id = record.get("notion_page")
            try:
                if not page_id:
                    page_id = _retry(notion_client.lookup, (lid,), sleep, tries)
                if page_id:
                    current = _retry(notion_client.read, (page_id,), sleep, tries)
                    if not isinstance(current, dict):
                        current = {}
                    current_status = current.get("Status")
                    if current_status not in (None, "", spec["desired"]):
                        state["divergences"].append(
                            {
                                "entity": entity,
                                "field": "Status",
                                "notion": current_status,
                                "linear": spec["desired"],
                                "resolved_at": now,
                            }
                        )
                    _retry(notion_client.update, (page_id, notion_payload), sleep, tries)
                    updates["notion"] += 1
                else:
                    page_id = _retry(notion_client.create, (lid, notion_payload), sleep, tries)
                    creates["notion"] += 1
            except (RateLimited, Unavailable) as exc:
                pending_op = "update" if page_id else "create"
                pending_key = page_id if page_id else lid
                _add_pending(
                    state,
                    {
                        "target": "notion",
                        "entity": entity,
                        "op": pending_op,
                        "key": pending_key,
                        "payload": notion_payload,
                        "reason": _failure_reason(exc),
                        "recorded_at": now,
                    },
                )
                state["divergences"].append(
                    {
                        "entity": entity,
                        "field": "mirror",
                        "notion": "unavailable",
                        "linear": spec["desired"],
                        "resolved_at": now,
                    }
                )
            else:
                notion_ok = True
                record["notion_page"] = page_id
                _clear_pending(state, "notion", entity)

        entities.append(
            {
                "entity": entity,
                "correlation_token": spec["token"],
                "linear_id": record.get(linear_field),
                "notion_page": record.get("notion_page"),
                "status": spec["desired"],
                "linear_synced": linear_ok,
                "notion_synced": notion_ok,
            }
        )
        save_state(root, state)

    state["updated_at"] = now
    save_state(root, state)
    degraded = bool(state["pending"])
    result = {
        "status": "degraded" if degraded else "ok",
        "creates": creates,
        "updates": updates,
        "phases": len(items.get("phases") or []),
        "pending": list(state["pending"]),
        "divergences": list(state["divergences"]),
        "entities": entities,
    }
    return (EXIT_DEGRADED if degraded else EXIT_OK), result


# ---------------------------------------------------------------------------
# Status and dry run
# ---------------------------------------------------------------------------


def status(root: str | Path) -> tuple[int, dict[str, Any]]:
    """Summarise sync state; returns ``(exit_code, payload)``."""
    state = load_state(root)
    milestone = state["milestone"]
    phases = {}
    for key in sorted(state["phases"]):
        record = state["phases"][key]
        phases[key] = {
            "linear_issue": record.get("linear_issue"),
            "notion_page": record.get("notion_page"),
            "correlation_token": record.get("correlation_token"),
            "status": record.get("status"),
        }
    pending = len(state["pending"])
    payload = {
        "status": "degraded" if pending else "ok",
        "milestone": {
            "linear_id": milestone.get("linear_id"),
            "notion_page": milestone.get("notion_page"),
            "correlation_token": milestone.get("correlation_token"),
            "status": milestone.get("status"),
        },
        "phases": phases,
        "pending": pending,
        "pending_count": pending,
        "divergences": len(state["divergences"]),
        "divergences_count": len(state["divergences"]),
    }
    return (EXIT_DEGRADED if pending else EXIT_OK), payload


def dry_run(root: str | Path, items: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Validate and describe planned entities without client calls or writes."""
    findings = validate_items(items)
    if findings:
        return EXIT_FINDINGS, {"status": "findings", "findings": findings}
    state = load_state(root)
    entries: list[dict[str, Any]] = []
    for spec in _entity_specs(items):
        if spec["kind"] == "milestone":
            record = state["milestone"]
            lid = record.get("linear_id")
        else:
            record = state["phases"].get(spec["key"]) or {}
            lid = record.get("linear_issue")
        payload_linear = _build_linear_payload(
            spec["entity"],
            spec["title"],
            spec["description"],
            spec["desired"],
            spec["blocked_reason"],
            spec["token"],
            spec["phase_key"],
            spec["pr_ref"],
        )
        payload_notion = _build_notion_payload(
            spec["entity"],
            spec["title"],
            spec["desired"],
            lid or "",
            spec["blocked_reason"],
            spec["token"],
            spec["pr_ref"],
        )
        entries.append(
            {
                "entity": spec["entity"],
                "correlation_token": spec["token"],
                "linear_key": lid or spec["token"],
                "notion_key": lid,
                "status": spec["desired"],
                "payload_linear": payload_linear,
                "payload_notion": payload_notion,
            }
        )
    return EXIT_OK, {"status": "ok", "entities": entries}


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------


class _SelfTestLinear:
    def __init__(self, always_rate_limited: bool = False) -> None:
        self.always_rate_limited = always_rate_limited
        self.ids: dict[str, str] = {}
        self.records: dict[str, dict[str, Any]] = {}
        self.next_id = 1
        self.create_calls = 0

    def _check(self) -> None:
        if self.always_rate_limited:
            raise RateLimited("scripted")

    def lookup(self, key: str) -> str | None:
        self._check()
        return self.ids.get(key)

    def create(self, key: str, payload: dict[str, Any]) -> str:
        self._check()
        self.create_calls += 1
        remote_id = f"LIN-{self.next_id}"
        self.next_id += 1
        self.ids[key] = remote_id
        self.records[remote_id] = dict(payload)
        return remote_id

    def update(self, remote_id: str, payload: dict[str, Any]) -> None:
        self._check()
        record = self.records.setdefault(remote_id, {})
        record.update(payload)

    def read(self, remote_id: str) -> dict[str, Any]:
        self._check()
        return dict(self.records.get(remote_id, {}))


class _SelfTestNotion:
    def __init__(self) -> None:
        self.ids: dict[str, str] = {}
        self.records: dict[str, dict[str, Any]] = {}
        self.next_id = 1
        self.create_calls = 0

    def lookup(self, key: str) -> str | None:
        return self.ids.get(key)

    def create(self, key: str, payload: dict[str, Any]) -> str:
        self.create_calls += 1
        remote_id = f"NOT-{self.next_id}"
        self.next_id += 1
        self.ids[key] = remote_id
        self.records[remote_id] = dict(payload)
        return remote_id

    def update(self, remote_id: str, payload: dict[str, Any]) -> None:
        record = self.records.setdefault(remote_id, {})
        record.update(payload)

    def read(self, remote_id: str) -> dict[str, Any]:
        return dict(self.records.get(remote_id, {}))


def _self_test() -> int:
    failures: list[str] = []

    def expect(label: str, ok: bool) -> None:
        if not ok:
            print("FAIL " + label)
            failures.append(label)

    items = {
        "milestone": {"key": "v18", "title": "Issue sync engine"},
        "phases": [
            {
                "key": "01-create",
                "title": "Create flow",
                "status": "in_progress",
                "blocked_reason": None,
                "pr_ref": "#111",
                "linear_issue": None,
            },
            {
                "key": "02-blocked",
                "title": "Blocked flow",
                "status": "blocked_hitl",
                "blocked_reason": "needs HITL",
                "pr_ref": None,
                "linear_issue": None,
            },
        ],
    }
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        linear = _SelfTestLinear()
        notion = _SelfTestNotion()
        code, res = sync(root, items, linear, notion, sleep=lambda _s: None)
        expect(
            "first sync creates entities",
            code == EXIT_OK and res["status"] == "ok" and res["creates"] == {"linear": 3, "notion": 3},
        )
        expect("state persisted", (root / ".gsd" / "_issuesync" / "state.json").is_file())
        code, res = sync(root, items, linear, notion, sleep=lambda _s: None)
        expect("rerun performs zero creates", code == EXIT_OK and res["creates"] == {"linear": 0, "notion": 0})

        adopt_root = root / "adopt"
        code, res = sync(adopt_root, items, linear, notion, sleep=lambda _s: None)
        state = load_state(adopt_root)
        expect(
            "adopt-before-create records existing ids",
            code == EXIT_OK
            and res["creates"] == {"linear": 0, "notion": 0}
            and state["milestone"]["linear_id"] is not None
            and state["phases"]["01-create"]["notion_page"] is not None,
        )

        degrade_root = root / "degrade"
        bad_linear = _SelfTestLinear(always_rate_limited=True)
        sleeps: list[float] = []
        code, res = sync(degrade_root, items, bad_linear, _SelfTestNotion(), sleep=sleeps.append, max_tries=3)
        expect(
            "rate-limited linear degrades with pending entries",
            code == EXIT_DEGRADED
            and res["status"] == "degraded"
            and len(res["pending"]) == 3
            and res["creates"] == {"linear": 0, "notion": 0}
            and sleeps == [0.5, 1.0] * 3,
        )
    if failures:
        print(f"self-test failed: {len(failures)} failure(s)")
        return 1
    print("ok")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _emit(obj: object) -> None:
    print(json.dumps(obj, sort_keys=True, indent=2))


def _usage_error(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return EXIT_USAGE


def _load_items_file(path_arg: str) -> Any:
    path = Path(path_arg)
    if not path.is_file():
        raise SyncError(f"items file not found: {path_arg}")
    try:
        raw = path.read_text(encoding="utf-8")
        return json.loads(raw)
    except OSError as exc:
        raise SyncError(f"cannot read items file: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SyncError(f"invalid items JSON: {exc}") from exc


def _load_clients(path_arg: str, root: Path) -> tuple[IssueClient, IssueClient]:
    path = Path(path_arg)
    if not path.is_file():
        raise SyncError(f"client file not found: {path_arg}")
    try:
        spec = importlib.util.spec_from_file_location("_issue_sync_client", path)
        if spec is None or spec.loader is None:
            raise SyncError(f"cannot load client file: {path_arg}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except (OSError, ImportError) as exc:
        raise SyncError(f"cannot load client file: {exc}") from exc
    factory = getattr(module, "make_clients", None)
    if not callable(factory):
        raise SyncError("client file must define make_clients(root)")
    try:
        made = factory(root)
    except (RateLimited, Unavailable) as exc:
        raise SyncError(f"make_clients failed: {exc}") from exc
    if not isinstance(made, (tuple, list)) or len(made) != 2:
        raise SyncError("make_clients(root) must return a (linear, notion) pair")
    linear_client, notion_client = made
    for name, client in (("linear", linear_client), ("notion", notion_client)):
        for method in ("lookup", "create", "update", "read"):
            if not callable(getattr(client, method, None)):
                raise SyncError(f"{name} client missing {method}()")
    return linear_client, notion_client


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="issue_sync.py",
        allow_abbrev=False,
        description="Idempotent Linear -> Notion issue sync engine (injected clients, no network code).",
        epilog="Exit codes: 0 ok, 1 findings, 2 usage/IO error, 3 degraded (pending records remain).",
    )
    parser.add_argument("--self-test", action="store_true", help="run built-in fixtures (exit 0 pass / 1 fail)")
    sub = parser.add_subparsers(dest="cmd")
    p_sync = sub.add_parser("sync", allow_abbrev=False)
    p_sync.add_argument("--items", required=True, help="items JSON file")
    p_sync.add_argument("--root", required=True, help="repo root")
    p_sync.add_argument("--client", help="FILE.py defining make_clients(root)")
    p_sync.add_argument("--dry-run", action="store_true", help="validate and print planned entities only")
    p_sync.add_argument("--now", help="ISO timestamp recorded in state")
    p_status = sub.add_parser("status", allow_abbrev=False)
    p_status.add_argument("--root", required=True, help="repo root")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return EXIT_USAGE if exc.code not in (0, None) else EXIT_OK
    if args.self_test:
        return _self_test()
    if not args.cmd:
        parser.print_usage(sys.stderr)
        return EXIT_USAGE
    try:
        root = Path(args.root).resolve()
        if args.cmd == "status":
            code, payload = status(root)
            _emit(payload)
            return code
        items = _load_items_file(args.items)
        if args.dry_run:
            code, payload = dry_run(root, items)
            _emit(payload)
            return code
        if not args.client:
            _emit({"status": "degraded", "reason": "client_unavailable"})
            return EXIT_DEGRADED
        linear_client, notion_client = _load_clients(args.client, root)
        code, payload = sync(root, items, linear_client, notion_client, now=args.now)
        _emit(payload)
        return code
    except SyncError as exc:
        return _usage_error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
