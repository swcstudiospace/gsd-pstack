#!/usr/bin/env python3
"""Sync projection, persisted HITL validation, and merge-gate evaluation.

Implements ``design-n6`` sections 2-4 (phase 29, P32 U3.C) as one pure,
stdlib-only helper.  No network code path exists at any flag value
(F-N6-1): this module imports no transport module, spawns nothing, and
writes nothing itself.  Callers (parent session) own every live read or
write and execute the payloads this helper computes.

Subcommands:

- ``project``       Pure ``.planning`` reader -> canonical payloads and
                    digests (projection mode only, section 2.9).  Secret
                    patterns are imported from the sibling
                    ``quality_gate.py`` pattern list, never copied; a hit
                    refuses the entity (no payload emitted, nothing
                    stripped or redacted into a usable payload).
- ``hitl-validate`` Validate a section 3.1 HITL record and, with
                    ``--answer``, one answer attempt (section 3.4):
                    option membership, evidence re-digest, answered
                    records immutable (same option = idempotent no-op,
                    different option = ``already_answered_conflict``),
                    stale evidence refused.
- ``merge-gate``    Pure SHA-bound evaluator (section 4): required
                    checks + Muse 5/5 armed record + P1-P5 rubric +
                    ``intent:"land"``, all bound to the exact head SHA.
                    Flake re-run counts are surfaced in input/output,
                    never executed here.  Refusal below 5/5 escalates via
                    blockers; there is no override path in this helper.

Exit codes: 0 ok/eligible, 1 findings/refused, 2 usage/IO/malformed
input or sync-map.  ``--self-test`` proves the transport-import ban and
exercises tempfile fixtures for all three subcommands.
"""

from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import importlib.util
import json
import re
import sys
import tempfile
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SEMANTIC_STATUSES = ("not-started", "in-progress", "blocked", "done")
PAYLOAD_FIELDS = (
    "planning_key",
    "title",
    "status",
    "pr_ref",
    "linear_id",
    "notion_level",
    "notion_step",
)
MAX_ATTEMPTS = 3
MAX_RERUNS_PER_CONTEXT = 2
REQUIRED_CHECK_CONTEXTS = ("foundation", "Ultrathink Muse Review")
RUBRIC_IDS = ("P1", "P2", "P3", "P4", "P5")
RETRYABLE_STATES = ("partial", "unavailable")
HITL_SOURCE_KINDS = ("runner-parked", "design-packet", "merge-gate", "sync")

_LINEAR_ID_RE = re.compile(r"^SPE-\d+$")
_GRAPH_ID_RE = re.compile(r"^ut-[0-9a-f]+-[0-9a-f]+$")
_PR_REF_RE = re.compile(r"^#\d+$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_HEAD_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_PHASE_HEADING_RE = re.compile(r"^###\s+Phase\s+(\d+):\s*(.*?)\s*$")
_PHASE_CHECK_RE = re.compile(r"^-\s*\[([ xX])\]\s*Phase\s+(\d+):\s*(.*?)\s*$")
_MILESTONE_RE = re.compile(r"^##\s+Milestone\s+v(\d+):\s*(.*?)\s*$")
_PROGRAMME_RE = re.compile(r"^##\s+Programme:\s*(.*?)\s*$")
_PR_REF_SEARCH_RE = re.compile(r"#\d+")


class IntegrationGateError(Exception):
    """Usage/IO/malformed-input failure (CLI exit 2)."""


# ---------------------------------------------------------------------------
# Canonical JSON + digests (section 2.7 discipline)
# ---------------------------------------------------------------------------


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def payload_digest(payload: dict[str, Any]) -> str:
    return "sha256:" + hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Secret patterns: imported from quality_gate, never copied (section 2.6)
# ---------------------------------------------------------------------------

_quality_gate_module: Any = None


def _load_quality_gate() -> Any:
    global _quality_gate_module
    if _quality_gate_module is not None:
        return _quality_gate_module
    sibling = Path(__file__).resolve().parent / "quality_gate.py"
    if not sibling.is_file():
        raise IntegrationGateError(f"quality_gate.py not found beside helper: {sibling}")
    spec = importlib.util.spec_from_file_location("quality_gate_patterns", sibling)
    if spec is None or spec.loader is None:  # pragma: no cover - import machinery
        raise IntegrationGateError("cannot load quality_gate.py secret patterns")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    _quality_gate_module = module
    return module


def load_secret_patterns() -> list[tuple[str, re.Pattern[str]]]:
    """Return quality_gate's own pattern list object (identity matters)."""
    module = _load_quality_gate()
    patterns: list[tuple[str, re.Pattern[str]]] | None = getattr(module, "_SECRET_PATTERNS", None)
    if patterns is None:
        raise IntegrationGateError("quality_gate.py exposes no _SECRET_PATTERNS list")
    return patterns


def scan_payload_secrets(text: str) -> list[str]:
    """Pattern names hit by ``text``; values are never returned."""
    module = _load_quality_gate()
    hits: list[str] = []
    for name, pattern in load_secret_patterns():
        if pattern.search(text):
            hits.append(f"secret_scan_hit:{name}")
    password_re = getattr(module, "_PASSWORD_RE", None)
    is_placeholder = getattr(module, "_is_placeholder", None)
    if password_re is not None:
        for match in password_re.finditer(text):
            value = match.group(1) if match.lastindex else ""
            if is_placeholder is not None and is_placeholder(value):
                continue
            hits.append("secret_scan_hit:password-assignment")
            break
    return hits


# ---------------------------------------------------------------------------
# Payload validation (section 2.6)
# ---------------------------------------------------------------------------


def validate_payload(
    payload: Any,
    sync_map: dict[str, Any] | None = None,
    *,
    require_live_fields: bool = False,
) -> list[str]:
    """Structural + secret validation of one canonical payload.

    Returns error codes (empty = valid).  Live field names (Linear status
    names, Notion property names) are only required when
    ``require_live_fields`` is set: a null-live projection-mode map is
    valid for projection, and missing live names then fail closed at
    attempt time instead of being guessed.
    """
    if not isinstance(payload, dict):
        return ["malformed_payload"]
    errors: list[str] = []
    keys = set(payload)
    for field in PAYLOAD_FIELDS:
        if field not in keys:
            errors.append(f"malformed_payload:missing:{field}")
    for field in sorted(keys - set(PAYLOAD_FIELDS)):
        errors.append(f"malformed_payload:unexpected:{field}")
    planning_key = payload.get("planning_key")
    if not isinstance(planning_key, str) or not planning_key.strip():
        errors.append("invalid_planning_key")
    title = payload.get("title")
    if not isinstance(title, str) or not title.strip():
        errors.append("invalid_title")
    if payload.get("status") not in SEMANTIC_STATUSES:
        errors.append("invalid_status")
    linear_id = payload.get("linear_id")
    if linear_id is not None and not (isinstance(linear_id, str) and _LINEAR_ID_RE.match(linear_id)):
        errors.append("invalid_linear_id")
    pr_ref = payload.get("pr_ref")
    if pr_ref is not None and not (isinstance(pr_ref, str) and _PR_REF_RE.match(pr_ref)):
        errors.append("invalid_pr_ref")
    level = payload.get("notion_level")
    step = payload.get("notion_step")
    if level not in (None, "Task", "Sub-Issue"):
        errors.append("invalid_notion_level")
    if level == "Sub-Issue":
        if not (isinstance(step, int) and not isinstance(step, bool) and step >= 1):
            errors.append("invalid_notion_step")
    elif step is not None:
        errors.append("invalid_notion_step")
    if sync_map is not None and level is not None:
        graph_id = sync_map.get("graph_id") if isinstance(sync_map, dict) else None
        if not (isinstance(graph_id, str) and _GRAPH_ID_RE.match(graph_id)):
            errors.append("invalid_graph_id")
    if require_live_fields and isinstance(sync_map, dict):
        status_map = sync_map.get("linear_status_map") or {}
        if linear_id is not None and not (
            isinstance(status_map.get(payload.get("status")), str)
            and str(status_map.get(payload.get("status"))).strip()
        ):
            errors.append("missing_linear_status_name")
        if level is not None:
            notion_fields = (sync_map.get("notion") or {}).get("fields") or {}
            for live_field in ("title", "status", "pr"):
                value = notion_fields.get(live_field)
                if not (isinstance(value, str) and value.strip()):
                    errors.append(f"missing_notion_field_name:{live_field}")
    if isinstance(title, str) and title.strip():
        errors.extend(scan_payload_secrets(canonical_json(payload)))
    deduped: list[str] = []
    for code in errors:
        if code not in deduped:
            deduped.append(code)
    return deduped


def _is_secret_error(errors: list[str]) -> bool:
    return any(code.startswith("secret_scan_hit:") for code in errors)


# ---------------------------------------------------------------------------
# sync-map validation (section 2.3; additionalProperties: false per level)
# ---------------------------------------------------------------------------

_SYNC_MAP_TOP_KEYS = {"schema_version", "h4_resume", "graph_id", "notion", "linear_status_map", "entities"}
_SYNC_MAP_NOTION_KEYS = {"data_source", "fields"}
_SYNC_MAP_FIELD_KEYS = {"title", "status", "pr"}
_SYNC_MAP_ENTITY_KEYS = {
    "planning_key",
    "kind",
    "linear_id",
    "parent_linear_id",
    "notion",
    "planning_dir",
    "pr_ref",
}
_SYNC_MAP_ENTITY_NOTION_KEYS = {"level", "step"}


def validate_sync_map(sync_map: Any) -> list[str]:
    """Return error codes for a sync-map document (empty = valid).

    A null-live map (``h4_resume: null``, live fields null) is valid
    projection-mode input.  Live fields are parent-authored only; this
    helper only validates shape, it never fills them in.
    """
    if not isinstance(sync_map, dict):
        return ["malformed_sync_map"]
    errors: list[str] = []
    keys = set(sync_map)
    for key in sorted(_SYNC_MAP_TOP_KEYS - keys):
        errors.append(f"malformed_sync_map:missing:{key}")
    for key in sorted(keys - _SYNC_MAP_TOP_KEYS):
        errors.append(f"malformed_sync_map:unexpected:{key}")
    if sync_map.get("schema_version") != 1:
        errors.append("invalid_schema_version")
    resume = sync_map.get("h4_resume")
    if resume is not None:
        if not isinstance(resume, dict) or set(resume) != {"recorded_by", "recorded_at", "note"}:
            errors.append("invalid_h4_resume")
        elif not all(isinstance(resume[k], str) and resume[k].strip() for k in resume):
            errors.append("invalid_h4_resume")
    graph_id = sync_map.get("graph_id")
    if graph_id is not None and not (isinstance(graph_id, str) and _GRAPH_ID_RE.match(graph_id)):
        errors.append("invalid_graph_id")
    notion = sync_map.get("notion")
    if not isinstance(notion, dict):
        errors.append("invalid_notion")
    else:
        if set(notion) != _SYNC_MAP_NOTION_KEYS:
            errors.append("malformed_sync_map:notion_keys")
        if notion.get("data_source") is not None and not isinstance(notion.get("data_source"), str):
            errors.append("invalid_notion_data_source")
        fields = notion.get("fields")
        if not isinstance(fields, dict) or set(fields) != _SYNC_MAP_FIELD_KEYS:
            errors.append("malformed_sync_map:notion_field_keys")
        elif any(v is not None and not isinstance(v, str) for v in fields.values()):
            errors.append("invalid_notion_fields")
    status_map = sync_map.get("linear_status_map")
    if not isinstance(status_map, dict) or set(status_map) != set(SEMANTIC_STATUSES):
        errors.append("malformed_sync_map:linear_status_map_keys")
    elif any(v is not None and not isinstance(v, str) for v in status_map.values()):
        errors.append("invalid_linear_status_map")
    entities = sync_map.get("entities")
    if not isinstance(entities, list):
        errors.append("malformed_sync_map:entities")
        return errors
    seen_keys: set[str] = set()
    for entity in entities:
        if not isinstance(entity, dict) or set(entity) != _SYNC_MAP_ENTITY_KEYS:
            errors.append("malformed_sync_map:entity_keys")
            continue
        planning_key = entity.get("planning_key")
        if not isinstance(planning_key, str) or not planning_key.strip():
            errors.append("invalid_entity_planning_key")
        elif planning_key in seen_keys:
            errors.append(f"duplicate_planning_key:{planning_key}")
        else:
            seen_keys.add(planning_key)
        if not isinstance(entity.get("kind"), str) or not entity.get("kind"):
            errors.append("invalid_entity_kind")
        for id_field in ("linear_id", "parent_linear_id"):
            value = entity.get(id_field)
            if value is not None and not (isinstance(value, str) and _LINEAR_ID_RE.match(value)):
                errors.append(f"invalid_{id_field}")
        pr_ref = entity.get("pr_ref")
        if pr_ref is not None and not (isinstance(pr_ref, str) and _PR_REF_RE.match(pr_ref)):
            errors.append("invalid_entity_pr_ref")
        if entity.get("planning_dir") is not None and not isinstance(entity.get("planning_dir"), str):
            errors.append("invalid_planning_dir")
        entity_notion = entity.get("notion")
        if entity_notion is not None:
            if not isinstance(entity_notion, dict) or set(entity_notion) != _SYNC_MAP_ENTITY_NOTION_KEYS:
                errors.append("malformed_sync_map:entity_notion_keys")
            else:
                level = entity_notion.get("level")
                step = entity_notion.get("step")
                if level not in ("Task", "Sub-Issue"):
                    errors.append("invalid_entity_notion_level")
                elif level == "Sub-Issue" and not (isinstance(step, int) and not isinstance(step, bool) and step >= 1):
                    errors.append("invalid_entity_notion_step")
                elif level == "Task" and step is not None:
                    errors.append("invalid_entity_notion_step")
    deduped: list[str] = []
    for code in errors:
        if code not in deduped:
            deduped.append(code)
    return deduped


def load_sync_map(path: Path) -> dict[str, Any]:
    try:
        doc: dict[str, Any] = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise IntegrationGateError(f"cannot read sync-map {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise IntegrationGateError(f"sync-map {path} is not valid JSON: {exc}") from exc
    errors = validate_sync_map(doc)
    if errors:
        raise IntegrationGateError(f"sync-map {path} invalid: {', '.join(errors)}")
    return doc


# ---------------------------------------------------------------------------
# project: pure .planning reader (sections 2.1, 2.4, 2.6)
# ---------------------------------------------------------------------------


def _extract_pr_ref(title: str) -> str | None:
    match = _PR_REF_SEARCH_RE.search(title)
    return match.group(0) if match else None


def _line_mentions_phase(line: str, number: int) -> bool:
    lowered = line.lower()
    # Word-boundary numeric match: "phase 1" must not match "phase 10"/"phase 11"
    # (nor "phase 2" match "phase 20"); leading zeros are tolerated ("phase 01").
    # Separators mirror the old semantics (space / hyphen / colon, via [\s:-]*).
    if re.search(rf"\bphase[\s:-]*0*{number}\b", lowered):
        return True
    # Ranges ("phases 16-20", "phases 16–20") mention every phase in between.
    for match in re.finditer(r"\bphases?\s*0*(\d+)\s*[-–—]\s*0*(\d+)\b", lowered):
        if number in range(int(match.group(1)), int(match.group(2)) + 1):
            return True
    return False


def _derive_status(number: int, checkbox: str | None, pr_ref: str | None, state_text: str, roadmap_text: str) -> str:
    if checkbox in ("x", "X"):
        return "done"
    for text in (state_text, roadmap_text):
        for line in text.splitlines():
            lowered = line.lower()
            if _line_mentions_phase(line, number) and ("parked-hitl" in lowered or "blocked" in lowered):
                return "blocked"
    if pr_ref:
        return "in-progress"
    return "not-started"


def _stale_line_suspect(number: int, checkbox: str | None, state_text: str) -> bool:
    if checkbox not in ("x", "X"):
        return False
    for line in state_text.splitlines():
        if _line_mentions_phase(line, number) and "pending merge" in line.lower():
            return True
    return False


def _read_planning_texts(root: Path) -> tuple[str, str]:
    roadmap_path = root / ".planning" / "ROADMAP.md"
    if not roadmap_path.is_file():
        raise IntegrationGateError(f"missing .planning/ROADMAP.md under {root}")
    try:
        roadmap_text = roadmap_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise IntegrationGateError(f"cannot read {roadmap_path}: {exc}") from exc
    state_path = root / ".planning" / "STATE.md"
    state_text = ""
    if state_path.is_file():
        try:
            state_text = state_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise IntegrationGateError(f"cannot read {state_path}: {exc}") from exc
    return roadmap_text, state_text


def _extract_entities(roadmap_text: str, state_text: str) -> list[dict[str, Any]]:
    phases: dict[int, dict[str, Any]] = {}
    milestones: list[dict[str, Any]] = []
    programme: dict[str, Any] | None = None
    for line in roadmap_text.splitlines():
        check_match = _PHASE_CHECK_RE.match(line)
        if check_match:
            number = int(check_match.group(2))
            entry = phases.setdefault(
                number, {"number": number, "heading_title": None, "check_title": None, "checkbox": None}
            )
            entry["checkbox"] = check_match.group(1)
            entry["check_title"] = check_match.group(3).strip()
            continue
        heading_match = _PHASE_HEADING_RE.match(line)
        if heading_match:
            number = int(heading_match.group(1))
            entry = phases.setdefault(
                number, {"number": number, "heading_title": None, "check_title": None, "checkbox": None}
            )
            entry["heading_title"] = heading_match.group(2).strip()
            continue
        milestone_match = _MILESTONE_RE.match(line)
        if milestone_match:
            number = int(milestone_match.group(1))
            title = milestone_match.group(2).strip()
            milestones.append(
                {
                    "planning_key": f"milestone:v{number}",
                    "kind": "milestone",
                    "title": title,
                    "status": "in-progress" if _extract_pr_ref(title) else "not-started",
                    "pr_ref": _extract_pr_ref(title),
                    "stale_line_suspect": False,
                }
            )
            continue
        programme_match = _PROGRAMME_RE.match(line)
        if programme_match:
            title = programme_match.group(1).strip()
            programme = {
                # Canonical key for this programme; matches the shipped
                # sync-map row (programme:routing), never programme:muse.
                "planning_key": "programme:routing",
                "kind": "programme",
                "title": title or "Programme",
                "status": "in-progress" if _extract_pr_ref(title) else "not-started",
                "pr_ref": _extract_pr_ref(title),
                "stale_line_suspect": False,
            }
    entities: list[dict[str, Any]] = []
    for number in sorted(phases):
        entry = phases[number]
        title = entry["heading_title"] if entry["heading_title"] else (entry["check_title"] or "")
        pr_ref = _extract_pr_ref(title) or _extract_pr_ref(entry["check_title"] or "")
        entities.append(
            {
                "planning_key": f"phase:{number}",
                "kind": "phase",
                "title": title,
                "status": _derive_status(number, entry["checkbox"], pr_ref, state_text, roadmap_text),
                "pr_ref": pr_ref,
                "stale_line_suspect": _stale_line_suspect(number, entry["checkbox"], state_text),
            }
        )
    entities.extend(sorted(milestones, key=lambda item: item["planning_key"]))
    if programme is not None:
        entities.append(programme)
    return entities


# Legacy programme:muse rows resolve to the canonical programme:routing row.
_PROGRAMME_KEY_ALIASES = {"programme:muse": "programme:routing"}


def _canonical_planning_key(planning_key: Any) -> str:
    key = planning_key if isinstance(planning_key, str) else ""
    return _PROGRAMME_KEY_ALIASES.get(key, key)


def _map_row_for(sync_map: dict[str, Any] | None, planning_key: str) -> dict[str, Any] | None:
    if not sync_map:
        return None
    wanted = _canonical_planning_key(planning_key)
    for row in sync_map.get("entities") or []:
        if isinstance(row, dict) and _canonical_planning_key(row.get("planning_key")) == wanted:
            return row
    return None


def project(root: str | Path, sync_map: dict[str, Any] | None = None, *, head_sha: str | None = None) -> dict[str, Any]:
    """Project ``.planning`` entities to canonical payloads + digests.

    Pure read: no writes, no live comparison.  Mapped entities are
    ``pending`` (``target_missing`` under a null-live map), unmapped
    entities are reported ``unmapped`` and never assigned invented ids.
    Secret hits refuse the entity: ``payload`` is ``None``, only the
    pattern name is reported.
    """
    root_path = Path(root)
    roadmap_text, state_text = _read_planning_texts(root_path)
    if sync_map is not None:
        map_errors = validate_sync_map(sync_map)
        if map_errors:
            raise IntegrationGateError(f"invalid sync-map: {', '.join(map_errors)}")
    else:
        default_map = root_path / ".planning" / "run-ledger" / "sync-map.json"
        if default_map.is_file():
            sync_map = load_sync_map(default_map)
    null_live = sync_map is None or sync_map.get("h4_resume") is None
    projected: list[dict[str, Any]] = []
    for entity in _extract_entities(roadmap_text, state_text):
        row = _map_row_for(sync_map, entity["planning_key"])
        notion = row.get("notion") if row else None
        payload = {
            "planning_key": entity["planning_key"],
            "title": entity["title"],
            "status": entity["status"],
            "pr_ref": entity["pr_ref"],
            "linear_id": row.get("linear_id") if row else None,
            "notion_level": notion.get("level") if isinstance(notion, dict) else None,
            "notion_step": notion.get("step") if isinstance(notion, dict) else None,
        }
        errors = validate_payload(payload, sync_map)
        secret_hit = _is_secret_error(errors)
        title_out = "" if secret_hit else entity["title"]
        if secret_hit:
            payload_out: dict[str, Any] | None = None
            digest_out: str | None = None
            sync_state = "pending"
            error_kind: str | None = "secret_scan_hit"
        elif errors:
            payload_out = payload
            digest_out = payload_digest(payload)
            sync_state = "pending"
            error_kind = "validation_failed"
        else:
            payload_out = payload
            digest_out = payload_digest(payload)
            if row is None:
                sync_state = "unmapped"
                error_kind = "unmapped"
            else:
                sync_state = "pending"
                error_kind = "target_missing" if null_live else None
        projected.append(
            {
                "planning_key": entity["planning_key"],
                "kind": entity["kind"],
                "title": title_out,
                "status": entity["status"],
                "pr_ref": entity["pr_ref"],
                "stale_line_suspect": entity["stale_line_suspect"],
                "mapped": row is not None,
                "sync_state": sync_state,
                "error_kind": error_kind,
                "payload": payload_out,
                "payload_digest": digest_out,
                "payload_valid": not errors,
                "errors": errors,
                "linear_id": payload["linear_id"],
                "parent_linear_id": row.get("parent_linear_id") if row else None,
                "notion": notion,
                "planning_dir": row.get("planning_dir") if row else None,
            }
        )
    return {
        "schema_version": 1,
        "mode": "projection",
        "generated_from_head": head_sha,
        "entities": projected,
    }


project_planning = project
# ---------------------------------------------------------------------------
# Sync planning primitives (sections 2.7-2.8, pure: caller owns transport)
# ---------------------------------------------------------------------------


def detect_drift(projected: dict[str, Any], live: dict[str, Any] | None) -> dict[str, Any]:
    """Owned-field drift between a projected payload and a live read-back."""
    if live is None:
        return {"drift": False, "fields": []}
    fields = sorted(field for field in PAYLOAD_FIELDS if field in projected and projected.get(field) != live.get(field))
    return {"drift": bool(fields), "fields": fields}


def plan_entity(payload: Any, live_rows: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Plan one entity against live read-backs keyed by natural key.

    Zero rows: ``target_missing``, no create.  More than one:
    ``duplicate_target`` drift, no writes.  One row with an equal digest:
    ``in-sync`` no-op.  One differing row: update owed, drift fields named.
    """
    planning_key = payload.get("planning_key") if isinstance(payload, dict) else None
    errors = validate_payload(payload)
    if errors:
        return {
            "planning_key": planning_key,
            "action": "refused",
            "sync_state": "pending",
            "error_kind": "secret_scan_hit" if _is_secret_error(errors) else "validation_failed",
            "errors": errors,
            "writes": 0,
            "drift_fields": [],
        }
    rows = live_rows or []
    if len(rows) == 0:
        return {
            "planning_key": planning_key,
            "action": "target_missing",
            "sync_state": "partial",
            "error_kind": "target_missing",
            "errors": [],
            "writes": 0,
            "drift_fields": [],
        }
    if len(rows) > 1:
        return {
            "planning_key": planning_key,
            "action": "duplicate_target",
            "sync_state": "drift",
            "error_kind": "duplicate_target",
            "errors": [],
            "writes": 0,
            "drift_fields": [],
        }
    drift = detect_drift(payload, rows[0])
    if payload_digest(payload) == payload_digest(rows[0]):
        return {
            "planning_key": planning_key,
            "action": "noop_in_sync",
            "sync_state": "in-sync",
            "error_kind": None,
            "errors": [],
            "writes": 0,
            "drift_fields": [],
        }
    return {
        "planning_key": planning_key,
        "action": "update_needed",
        "sync_state": "drift",
        "error_kind": None,
        "errors": [],
        "writes": 1,
        "drift_fields": drift["fields"],
    }


plan_sync_entity = plan_entity


def upsert_payload(store: dict[str, Any], payload: Any) -> dict[str, Any]:
    """Insert-or-update one payload in a dict store, by digest.

    This is the local dedup primitive behind crash-after-create safety:
    re-applying the same payload is a no-op (digest equal), never a
    second row.  Malformed or secret-bearing payloads are refused
    without mutating the store.  Update only: one key per planning_key.
    """
    if not isinstance(store, dict):
        raise IntegrationGateError("store must be a dict keyed by planning_key")
    errors = validate_payload(payload)
    if errors:
        return {
            "refused": True,
            "created": False,
            "updated": False,
            "noop": False,
            "digest": None,
            "errors": errors,
        }
    digest = payload_digest(payload)
    key = payload["planning_key"]
    existing = store.get(key)
    if existing is None:
        store[key] = copy.deepcopy(payload)
        return {"refused": False, "created": True, "updated": False, "noop": False, "digest": digest, "errors": []}
    if isinstance(existing, dict) and payload_digest(existing) == digest:
        return {"refused": False, "created": False, "updated": False, "noop": True, "digest": digest, "errors": []}
    store[key] = copy.deepcopy(payload)
    return {"refused": False, "created": False, "updated": True, "noop": False, "digest": digest, "errors": []}


def _result_state(result: Any) -> tuple[str | None, str | None, int]:
    if not isinstance(result, dict):
        return None, None, 0
    attempts = result.get("attempts", 0)
    if not isinstance(attempts, int) or isinstance(attempts, bool):
        attempts = 0
    return result.get("sync_state"), result.get("error_kind"), attempts


def _is_retryable(result: dict[str, Any], max_attempts: int = MAX_ATTEMPTS) -> bool:
    state, error_kind, attempts = _result_state(result)
    if attempts >= max_attempts:
        return False
    if state == "drift":
        return error_kind != "duplicate_target"
    return state in RETRYABLE_STATES


def select_retry_entities(results: list[dict[str, Any]], max_attempts: int = MAX_ATTEMPTS) -> list[str]:
    """Keys owed a retry: partial/drift(non-duplicate)/unavailable only."""
    selected: list[str] = []
    for result in results or []:
        if isinstance(result, dict) and _is_retryable(result, max_attempts):
            key = result.get("planning_key")
            if isinstance(key, str) and key not in selected:
                selected.append(key)
    return selected


def _normalize_apply_result(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        return {"sync_state": raw, "error_kind": None}
    if isinstance(raw, dict):
        return {
            "sync_state": raw.get("sync_state"),
            "error_kind": raw.get("error_kind"),
        }
    return {"sync_state": "unavailable", "error_kind": "transport_error"}


def run_sync_attempts(
    entities: list[dict[str, Any]],
    apply_fn: Callable[[dict[str, Any]], object],
    prior_results: dict[str, dict[str, Any]] | None = None,
    max_attempts: int = MAX_ATTEMPTS,
) -> dict[str, Any]:
    """Drive an injected pure ``apply_fn`` with the bounded retry budget.

    ``apply_fn(payload)`` returns a sync state string or a result dict.
    Entities already ``in-sync`` (or carrying a non-retryable prior
    result, or at budget) are never re-attempted.  Retryable failures
    are retried failed-only up to ``max_attempts`` total attempts
    (prior attempts count).  No sleeping, no unbounded loop, and no
    transport of its own: the caller supplies execution.
    """
    prior_results = prior_results or {}
    results: list[dict[str, Any]] = []
    attempts_by_key: dict[str | None, int] = {}
    for entity in entities or []:
        key: str | None = entity.get("planning_key") if isinstance(entity, dict) else None
        prior = prior_results.get(key) if isinstance(key, str) else None
        if isinstance(prior, dict):
            prior_state, prior_kind, prior_attempts = _result_state(prior)
            if prior_state == "in-sync" or not _is_retryable(prior, max_attempts):
                attempts_by_key[key] = prior_attempts
                results.append(
                    {
                        "planning_key": key,
                        "sync_state": prior_state,
                        "error_kind": prior_kind,
                        "attempts": prior_attempts,
                    }
                )
                continue
            attempts = prior_attempts
        else:
            attempts = 0
        current: dict[str, Any] = {"sync_state": "unavailable", "error_kind": "transport_error"}
        while max_attempts - attempts > 0:
            attempts += 1
            try:
                current = _normalize_apply_result(apply_fn(entity))
            except Exception:
                current = {"sync_state": "unavailable", "error_kind": "transport_error"}
            probe = {"sync_state": current["sync_state"], "error_kind": current["error_kind"], "attempts": attempts - 1}
            if not _is_retryable(probe, max_attempts):
                break
            if attempts >= max_attempts:
                break
        attempts_by_key[key] = attempts
        results.append(
            {
                "planning_key": key,
                "sync_state": current["sync_state"],
                "error_kind": current["error_kind"],
                "attempts": attempts,
            }
        )
    return {"results": results, "attempts": attempts_by_key}


# ---------------------------------------------------------------------------
# HITL persisted gate (section 3)
# ---------------------------------------------------------------------------


def _parse_iso_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    if parsed.utcoffset() != timezone.utc.utcoffset(None):
        return None
    return parsed


def hitl_record_id(question: str, option_ids: list[str], evidence_digest_value: str, source_kind: str) -> str:
    canonical = canonical_json(
        {
            "question": question,
            "options_ids": list(option_ids),
            "evidence_digest": evidence_digest_value,
            "source_kind": source_kind,
        }
    )
    return _sha256_hex(canonical)


def evidence_digest_for(evidence: list[dict[str, Any]]) -> str:
    return _sha256_hex(canonical_json(list(evidence)))


def _evidence_under_root(root: Path, rel: Any) -> Path | None:
    if not isinstance(rel, str) or not rel.strip():
        return None
    rel_path = Path(rel)
    if rel_path.is_absolute():
        return None
    candidate = (root / rel_path).resolve()
    root_resolved = root.resolve()
    if candidate != root_resolved and root_resolved not in candidate.parents:
        return None
    return candidate


def _evidence_errors(record: dict[str, Any], root: Path) -> list[str]:
    errors: list[str] = []
    evidence = record.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        return ["invalid_evidence"]
    for item in evidence:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("path"), str)
            or not isinstance(item.get("sha256"), str)
        ):
            errors.append("invalid_evidence_entry")
            continue
        if not _HEX64_RE.match(item["sha256"].removeprefix("sha256:")):
            errors.append("invalid_evidence_digest")
            continue
        path = _evidence_under_root(root, item["path"])
        if path is None:
            errors.append("unsafe_evidence_path")
        elif not path.is_file():
            errors.append("stale_evidence")
        elif file_sha256(path) != item["sha256"].removeprefix("sha256:"):
            errors.append("stale_evidence")
    return errors


def mint_hitl_record(
    *,
    question: str,
    options: list[Any],
    evidence: list[Any],
    source: dict[str, Any],
    resume_condition: str,
    on_answer: dict[str, Any],
    created_at: str,
    root: str | Path,
    supersedes: str | None = None,
) -> dict[str, Any]:
    """Build a content-addressed section 3.1 record (caller writes it)."""
    root_path = Path(root)
    normalized_options: list[dict[str, Any]] = []
    for option in options or []:
        if isinstance(option, str):
            normalized_options.append({"id": option, "label": option, "tradeoffs": []})
        elif isinstance(option, dict) and isinstance(option.get("id"), str) and option.get("id"):
            normalized_options.append(
                {
                    "id": option["id"],
                    "label": str(option.get("label") or option["id"]),
                    "tradeoffs": [str(item) for item in (option.get("tradeoffs") or [])],
                }
            )
        else:
            raise IntegrationGateError("hitl options must be ids or {id,label,tradeoffs} objects")
    if not normalized_options:
        raise IntegrationGateError("hitl record requires at least one option")
    if not isinstance(source, dict) or source.get("kind") not in HITL_SOURCE_KINDS:
        raise IntegrationGateError(f"hitl source.kind must be one of {HITL_SOURCE_KINDS}")
    normalized_evidence: list[dict[str, Any]] = []
    for item in evidence or []:
        if isinstance(item, str):
            path = _evidence_under_root(root_path, item)
            if path is None or not path.is_file():
                raise IntegrationGateError(f"evidence file missing or unsafe: {item}")
            normalized_evidence.append({"path": item, "sha256": file_sha256(path)})
        elif isinstance(item, dict) and isinstance(item.get("path"), str) and isinstance(item.get("sha256"), str):
            normalized_evidence.append({"path": item["path"], "sha256": item["sha256"].removeprefix("sha256:")})
        else:
            raise IntegrationGateError("hitl evidence entries must be paths or {path,sha256} objects")
    digest_value = evidence_digest_for(normalized_evidence)
    record_id = hitl_record_id(question, [o["id"] for o in normalized_options], digest_value, source["kind"])
    return {
        "schema_version": 1,
        "id": record_id,
        "created_at": created_at,
        "source": copy.deepcopy(source),
        "question": question,
        "options": normalized_options,
        "evidence": normalized_evidence,
        "evidence_digest": digest_value,
        "resume_condition": resume_condition,
        "on_answer": copy.deepcopy(on_answer),
        "status": "open",
        "answer": None,
        "supersedes": supersedes,
    }


def find_existing_hitl(
    records: list[dict[str, Any]],
    *,
    question: str,
    option_ids: list[str],
    evidence_digest_value: str,
    source_kind: str,
) -> dict[str, Any] | None:
    """Reuse rule (section 3.3): same content id reuses, never re-mints."""
    wanted = hitl_record_id(question, option_ids, evidence_digest_value, source_kind)
    for record in records or []:
        if isinstance(record, dict) and record.get("id") == wanted:
            return record
    return None


def validate_hitl_record(record: Any, root: str | Path) -> dict[str, Any]:
    """Validate schema + evidence freshness of a stored record."""
    root_path = Path(root)
    if not isinstance(record, dict):
        return {"valid": False, "error_kind": "invalid_record", "errors": ["malformed_record"]}
    errors: list[str] = []
    required = (
        "schema_version",
        "id",
        "created_at",
        "source",
        "question",
        "options",
        "evidence",
        "evidence_digest",
        "resume_condition",
        "on_answer",
        "status",
        "answer",
        "supersedes",
    )
    for field in required:
        if field not in record:
            errors.append(f"missing_field:{field}")
    if record.get("schema_version") != 1:
        errors.append("invalid_schema_version")
    record_id = record.get("id")
    if not isinstance(record_id, str) or not _HEX64_RE.match(record_id):
        errors.append("invalid_id")
    if _parse_iso_utc(record.get("created_at")) is None:
        errors.append("invalid_created_at")
    source = record.get("source")
    if not isinstance(source, dict) or source.get("kind") not in HITL_SOURCE_KINDS:
        errors.append("invalid_source_kind")
    if not isinstance(record.get("question"), str) or not str(record.get("question")).strip():
        errors.append("invalid_question")
    options = record.get("options")
    option_ids: list[str] = []
    if not isinstance(options, list) or not options:
        errors.append("invalid_options")
    else:
        for option in options:
            if not isinstance(option, dict) or not isinstance(option.get("id"), str) or not option.get("id"):
                errors.append("invalid_option_entry")
            else:
                option_ids.append(option["id"])
    if len(option_ids) != len(set(option_ids)):
        errors.append("duplicate_option_id")
    evidence_digest_value = record.get("evidence_digest")
    if not isinstance(evidence_digest_value, str) or not _HEX64_RE.match(evidence_digest_value.removeprefix("sha256:")):
        errors.append("invalid_evidence_digest")
    # Content-addressed integrity (section 3.3): recompute evidence_digest over
    # the mint-normalized evidence entries and the record id over the canonical
    # {question, options_ids, evidence_digest, source.kind} tuple. A persisted
    # record whose stored digests do not match its own content (forged or
    # tampered) is refused, never validated as fresh.
    evidence = record.get("evidence")
    if (
        isinstance(evidence, list)
        and evidence
        and all(
            isinstance(item, dict) and isinstance(item.get("path"), str) and isinstance(item.get("sha256"), str)
            for item in evidence
        )
        and isinstance(evidence_digest_value, str)
        and _HEX64_RE.match(evidence_digest_value.removeprefix("sha256:"))
    ):
        recomputed_evidence_digest = evidence_digest_for(
            [{"path": item["path"], "sha256": item["sha256"].removeprefix("sha256:")} for item in evidence]
        )
        if evidence_digest_value.removeprefix("sha256:") != recomputed_evidence_digest:
            errors.append("evidence_digest_mismatch")
        question = record.get("question")
        source_kind = source.get("kind") if isinstance(source, dict) else None
        if (
            isinstance(record_id, str)
            and _HEX64_RE.match(record_id)
            and isinstance(question, str)
            and question.strip()
            and isinstance(options, list)
            and len(option_ids) == len(options)
            and len(option_ids) == len(set(option_ids))
            and option_ids
            and source_kind in HITL_SOURCE_KINDS
        ):
            expected_id = hitl_record_id(
                question,
                option_ids,
                recomputed_evidence_digest,
                source_kind,
            )
            if record_id != expected_id:
                errors.append("id_mismatch")
    if not isinstance(record.get("resume_condition"), str) or not record.get("resume_condition"):
        errors.append("invalid_resume_condition")
    on_answer = record.get("on_answer")
    if not isinstance(on_answer, dict) or not isinstance(on_answer.get("action"), str) or not on_answer.get("action"):
        errors.append("invalid_on_answer")
    status = record.get("status")
    if status not in ("open", "answered"):
        errors.append("invalid_status")
    errors.extend(_evidence_errors(record, root_path))
    if status == "answered":
        answer = record.get("answer")
        if not isinstance(answer, dict):
            errors.append("invalid_answer")
        else:
            if answer.get("option_id") not in option_ids:
                errors.append("invalid_option")
            answered_by = answer.get("answered_by")
            if not isinstance(answered_by, str) or not answered_by.strip():
                errors.append("invalid_answered_by")
            if _parse_iso_utc(answer.get("answered_at")) is None:
                errors.append("invalid_answered_at")
    elif status == "open" and record.get("answer") is not None:
        errors.append("open_record_with_answer")
    error_kind = None
    if errors:
        error_kind = "stale_evidence" if "stale_evidence" in errors else "invalid_record"
    return {"valid": not errors, "error_kind": error_kind, "errors": errors}


def validate_hitl_answer(record: Any, answer: Any, root: str | Path) -> dict[str, Any]:
    """Validate one answer attempt in section 3.4 order.  Pure: no writes."""
    root_path = Path(root)
    base_errors = validate_hitl_record(record, root_path)["errors"]
    # Schema defects other than evidence freshness refuse before answering;
    # stale evidence is re-checked below so its error_kind wins per section 3.4(4).
    schema_errors = [code for code in base_errors if code != "stale_evidence"]
    if schema_errors:
        return {
            "valid": False,
            "error_kind": "invalid_record",
            "errors": schema_errors,
            "idempotent_noop": False,
            "record": copy.deepcopy(record) if isinstance(record, dict) else record,
        }
    if not isinstance(answer, dict):
        return {
            "valid": False,
            "error_kind": "invalid_answer",
            "errors": ["malformed_answer"],
            "idempotent_noop": False,
            "record": copy.deepcopy(record),
        }
    option_id = answer.get("option_id")
    if record.get("status") == "answered":
        existing = record.get("answer") or {}
        if option_id == existing.get("option_id"):
            return {
                "valid": True,
                "error_kind": None,
                "errors": [],
                "idempotent_noop": True,
                "record": copy.deepcopy(record),
            }
        return {
            "valid": False,
            "error_kind": "already_answered_conflict",
            "errors": ["already_answered_conflict"],
            "idempotent_noop": False,
            "record": copy.deepcopy(record),
        }
    option_ids = [o.get("id") for o in record.get("options") or [] if isinstance(o, dict)]
    if option_id not in option_ids:
        return {
            "valid": False,
            "error_kind": "invalid_option",
            "errors": ["invalid_option"],
            "idempotent_noop": False,
            "record": copy.deepcopy(record),
        }
    answered_by = answer.get("answered_by")
    if not isinstance(answered_by, str) or not answered_by.strip():
        return {
            "valid": False,
            "error_kind": "invalid_answered_by",
            "errors": ["invalid_answered_by"],
            "idempotent_noop": False,
            "record": copy.deepcopy(record),
        }
    evidence_errors = _evidence_errors(record, root_path)
    if evidence_errors:
        kind = "stale_evidence" if "stale_evidence" in evidence_errors else "invalid_evidence"
        return {
            "valid": False,
            "error_kind": kind,
            "errors": evidence_errors,
            "idempotent_noop": False,
            "record": copy.deepcopy(record),
        }
    if _parse_iso_utc(answer.get("answered_at")) is None:
        return {
            "valid": False,
            "error_kind": "invalid_answered_at",
            "errors": ["invalid_answered_at"],
            "idempotent_noop": False,
            "record": copy.deepcopy(record),
        }
    new_record = copy.deepcopy(record)
    new_record["status"] = "answered"
    new_record["answer"] = {
        "option_id": option_id,
        "answered_by": answered_by.strip(),
        "answered_at": answer.get("answered_at"),
        "note": str(answer.get("note") or ""),
    }
    return {"valid": True, "error_kind": None, "errors": [], "idempotent_noop": False, "record": new_record}


validate_answer = validate_hitl_answer
# ---------------------------------------------------------------------------
# merge-gate: pure SHA-bound evaluator (section 4)
# ---------------------------------------------------------------------------


def _rubric_map(raw: Any) -> dict[str, dict[str, Any]]:
    normalized: dict[str, dict[str, Any]] = {}
    if isinstance(raw, dict):
        for rubric_id, entry in raw.items():
            if rubric_id in RUBRIC_IDS:
                normalized[rubric_id] = entry if isinstance(entry, dict) else {"status": entry}
    elif isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict) and entry.get("id") in RUBRIC_IDS:
                normalized[entry["id"]] = entry
    return normalized


def evaluate_merge_gate(doc: Any) -> dict[str, Any]:
    """Evaluate one merge-gate input document.  Pure; executes nothing.

    Eligible requires every blocker absent: exact-head binding on all
    required checks and the Muse record, Muse 5/5 armed with evidence,
    rubric P1/P2/P3/P5 pass (P4 pass or honestly pending pre-merge),
    ``intent == "land"``, and same-SHA re-runs within budget.  Re-run
    counts from the input are surfaced in the verdict, never spent here.
    """
    blockers: list[str] = []

    def block(code: str) -> None:
        if code not in blockers:
            blockers.append(code)

    if not isinstance(doc, dict):
        return {
            "eligible": False,
            "state": "refused",
            "head_sha": None,
            "muse_score": None,
            "rubric": dict.fromkeys(RUBRIC_IDS, "fail"),
            "blockers": ["malformed_input"],
            "reruns_used": {},
        }
    head_sha = doc.get("head_sha")
    if not (isinstance(head_sha, str) and _HEAD_SHA_RE.match(head_sha)):
        block("invalid_head_sha")
        head_sha_out: str | None = head_sha if isinstance(head_sha, str) else None
    else:
        head_sha_out = head_sha

    reruns_used = doc.get("reruns_used") or {}
    reruns_out: dict[str, int] = {}
    if not isinstance(reruns_used, dict):
        block("malformed_reruns_used")
        reruns_used = {}
    for context in sorted(reruns_used, key=lambda item: str(item)):
        count = reruns_used[context]
        if not isinstance(count, int) or isinstance(count, bool) or 0 - count > 0:
            block(f"malformed_rerun_count:{context}")
            continue
        reruns_out[str(context)] = count
        if count > MAX_RERUNS_PER_CONTEXT:
            block(f"rerun_budget_exceeded:{context}")

    checks = doc.get("required_checks")
    seen_contexts: dict[str, dict[str, Any]] = {}
    if not isinstance(checks, list):
        block("malformed_required_checks")
        checks = []
    for check in checks:
        if not isinstance(check, dict) or not isinstance(check.get("context"), str) or not check.get("context"):
            block("malformed_required_check")
            continue
        context = check["context"]
        if context in seen_contexts:
            block(f"duplicate_required_check:{context}")
            continue
        seen_contexts[context] = check
    for context in REQUIRED_CHECK_CONTEXTS:
        if context not in seen_contexts:
            block(f"missing_required_check:{context}")
    for context in sorted(seen_contexts):
        check = seen_contexts[context]
        if check.get("sha") != head_sha:
            block(f"sha_mismatch:{context}")
        if check.get("conclusion") != "success":
            block(f"required_check_not_success:{context}")

    muse = doc.get("muse")
    muse_score: int | None = None
    if not isinstance(muse, dict):
        block("muse_missing")
    else:
        score = muse.get("score")
        muse_score = score if isinstance(score, int) and not isinstance(score, bool) else None
        if muse.get("head_sha") != head_sha:
            block("muse_sha_mismatch")
        if muse.get("score") != 5 or muse.get("max_score") != 5:
            block("muse_below_5")
        if muse.get("armed") is not True:
            block("auto_merge_not_armed")
        evidence_ref = muse.get("evidence_ref")
        if not (isinstance(evidence_ref, str) and evidence_ref.strip()):
            block("muse_evidence_missing")

    raw_rubric = doc.get("rubric")
    if isinstance(raw_rubric, list):
        # A later "pass" must not silently overwrite an earlier "fail".
        ids = [entry.get("id") for entry in raw_rubric if isinstance(entry, dict)]
        for rubric_id in RUBRIC_IDS:
            if ids.count(rubric_id) > 1:
                block(f"duplicate_rubric:{rubric_id}")
    rubric_in = _rubric_map(raw_rubric)
    rubric_out: dict[str, str] = {}
    for rubric_id in RUBRIC_IDS:
        entry = rubric_in.get(rubric_id)
        if entry is None:
            block(f"rubric_missing:{rubric_id}")
            rubric_out[rubric_id] = "fail"
            continue
        status = entry.get("status")
        evidence_ref = entry.get("evidence_ref")
        has_evidence = isinstance(evidence_ref, str) and bool(evidence_ref.strip())
        if status == "waived":
            block(f"rubric_waived:{rubric_id}")
            rubric_out[rubric_id] = "fail"
        elif status == "pass":
            rubric_out[rubric_id] = "pass"
            if not has_evidence:
                block(f"rubric_evidence_missing:{rubric_id}")
        elif status == "pending_post_merge" and rubric_id == "P4":
            rubric_out[rubric_id] = "pending_post_merge"
        elif status == "pending_post_merge":
            block(f"rubric_pending_not_allowed:{rubric_id}")
            rubric_out[rubric_id] = "fail"
        elif status == "fail":
            block(f"rubric_fail:{rubric_id}")
            rubric_out[rubric_id] = "fail"
        else:
            block(f"rubric_invalid_status:{rubric_id}")
            rubric_out[rubric_id] = "fail"

    if doc.get("intent") != "land":
        block("intent_not_land")

    eligible = not blockers
    return {
        "eligible": eligible,
        "state": "eligible" if eligible else "refused",
        "head_sha": head_sha_out,
        "muse_score": muse_score,
        "rubric": rubric_out,
        "blockers": blockers,
        "reruns_used": reruns_out,
    }


merge_gate = evaluate_merge_gate
# ---------------------------------------------------------------------------
# --self-test (tempfile fixtures only; asserts the transport ban, F-N6-1)
# ---------------------------------------------------------------------------


def _transport_roots_in(source: str) -> set[str]:
    forbidden = {
        "ur" + "llib",
        "ht" + "tp",
        "so" + "cket",
        "req" + "uests",
        "htt" + "px",
        "ftp" + "lib",
        "smtp" + "lib",
        "telnet" + "lib",
    }
    tree = ast.parse(source)
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    return roots & forbidden


def _self_test_eligible_doc(head_sha: str) -> dict[str, Any]:
    return {
        "pr_number": 1,
        "head_sha": head_sha,
        "required_checks": [
            {"context": "foundation", "conclusion": "success", "sha": head_sha},
            {"context": "Ultrathink Muse Review", "conclusion": "success", "sha": head_sha},
        ],
        "muse": {
            "score": 5,
            "max_score": 5,
            "head_sha": head_sha,
            "armed": True,
            "evidence_ref": "muse-run-1",
        },
        "rubric": [
            {"id": "P1", "status": "pass", "evidence_ref": "scope-digest"},
            {"id": "P2", "status": "pass", "evidence_ref": "foundation-run-1"},
            {"id": "P3", "status": "pass", "evidence_ref": "gate-counts"},
            {"id": "P4", "status": "pending_post_merge", "evidence_ref": ""},
            {"id": "P5", "status": "pass", "evidence_ref": "review-comment-1"},
        ],
        "intent": "land",
        "reruns_used": {"foundation": 1},
    }


def _self_test() -> int:
    failures: list[str] = []

    def check(condition: bool, label: str) -> None:
        if not condition:
            failures.append(label)

    source = Path(__file__).read_text(encoding="utf-8")
    check(not _transport_roots_in(source), "transport import present")
    patterns = load_secret_patterns()
    check(patterns is _load_quality_gate()._SECRET_PATTERNS, "secret patterns not imported from quality_gate")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        planning = root / ".planning"
        planning.mkdir(parents=True)
        token = "ghp_" + "A" * 24
        (planning / "ROADMAP.md").write_text(
            "# Roadmap\n\n"
            "## Milestone v1: Alpha\n"
            "- [x] Phase 1: Done phase #12\n"
            "- [ ] Phase 2: Next phase\n"
            "### Phase 2: Next phase\n"
            "### Phase 3:\n"
            f"### Phase 4: leaked {token}\n"
            "## Programme: Muse routing\n",
            encoding="utf-8",
        )
        (planning / "STATE.md").write_text(
            "# State\n\n- Phase 1 pending merge for review\n- Phase 2 blocked on a decision\n",
            encoding="utf-8",
        )
        (planning / "evidence.txt").write_text("evidence-bytes\n", encoding="utf-8")
        sync_map = {
            "schema_version": 1,
            "h4_resume": None,
            "graph_id": None,
            "notion": {"data_source": None, "fields": {"title": None, "status": None, "pr": None}},
            "linear_status_map": dict.fromkeys(SEMANTIC_STATUSES),
            "entities": [
                {
                    "planning_key": "phase:2",
                    "kind": "phase",
                    "linear_id": "SPE-49101",
                    "parent_linear_id": "SPE-49093",
                    "notion": None,
                    "planning_dir": None,
                    "pr_ref": None,
                }
            ],
        }
        result = project(root, sync_map, head_sha="a" * 40)
        by_key = {entity["planning_key"]: entity for entity in result["entities"]}
        check(by_key.get("phase:1", {}).get("status") == "done", "phase:1 not done")
        check(by_key.get("phase:1", {}).get("stale_line_suspect") is True, "phase:1 stale flag missing")
        check(by_key.get("phase:2", {}).get("status") == "blocked", "phase:2 not blocked")
        check(by_key.get("phase:2", {}).get("sync_state") == "pending", "phase:2 not pending")
        check(by_key.get("phase:2", {}).get("error_kind") == "target_missing", "phase:2 not target_missing")
        phase2_payload = by_key.get("phase:2", {}).get("payload") or {}
        check(
            by_key.get("phase:2", {}).get("payload_digest") == payload_digest(phase2_payload), "phase:2 digest mismatch"
        )
        check("invalid_title" in by_key.get("phase:3", {}).get("errors", []), "phase:3 malformed not refused")
        check(by_key.get("phase:4", {}).get("payload") is None, "phase:4 secret payload not refused")
        check(by_key.get("phase:4", {}).get("error_kind") == "secret_scan_hit", "phase:4 secret not named")
        check(token not in canonical_json(result), "secret value leaked into projection")
        check("milestone:v1" in by_key, "milestone entity missing")
        check("programme:routing" in by_key, "programme entity missing")

        valid_payload = {
            "planning_key": "phase:2",
            "title": "Next phase",
            "status": "blocked",
            "pr_ref": None,
            "linear_id": "SPE-49101",
            "notion_level": None,
            "notion_step": None,
        }
        check(plan_entity(valid_payload, [])["action"] == "target_missing", "planner target_missing")
        check(plan_entity(valid_payload, [dict(valid_payload)])["sync_state"] == "in-sync", "planner in-sync")
        duplicate = plan_entity(valid_payload, [dict(valid_payload), dict(valid_payload)])
        check(duplicate["error_kind"] == "duplicate_target" and duplicate["writes"] == 0, "planner duplicate")
        drifted = dict(valid_payload, title="Changed elsewhere")
        drift_plan = plan_entity(valid_payload, [drifted])
        check(
            drift_plan["action"] == "update_needed" and drift_plan["drift_fields"] == ["title"], "planner drift fields"
        )

        store: dict[str, Any] = {}
        first = upsert_payload(store, valid_payload)
        second = upsert_payload(store, valid_payload)
        check(first["created"] and second["noop"] and len(store) == 1, "upsert dedup by digest")
        check(
            upsert_payload(store, {"planning_key": "phase:9"})["refused"] and len(store) == 1,
            "malformed upsert not refused",
        )

        calls: list[str] = []

        def apply_fn(entity: dict[str, Any]) -> str:
            calls.append(entity["planning_key"])
            if entity["planning_key"] == "phase:2" and calls.count("phase:2") == 1:
                raise RuntimeError("simulated crash after create")
            return "in-sync"

        prior = {"phase:1": {"planning_key": "phase:1", "sync_state": "in-sync", "error_kind": None, "attempts": 1}}
        retry_doc = run_sync_attempts(
            [{"planning_key": "phase:1"}, valid_payload],
            apply_fn,
            prior_results=prior,
        )
        check("phase:1" not in calls, "in-sync entity re-attempted")
        check(retry_doc["attempts"].get("phase:2") == 2, "failed-only retry count")
        check(retry_doc["results"][1]["sync_state"] == "in-sync", "retry did not reach in-sync")

        record = mint_hitl_record(
            question="Which tool should run?",
            options=[{"id": "ci-ship", "label": "ci-ship", "tradeoffs": ["score 3"]}, "watch-pr"],
            evidence=[".planning/evidence.txt"],
            source={"kind": "runner-parked", "ref": "run-1"},
            resume_condition="re-dispatch explicit tool",
            on_answer={"action": "explicit-redispatch", "tool_option_field": "id"},
            created_at="2026-01-01T00:00:00Z",
            root=root,
        )
        check(validate_hitl_record(record, root)["valid"], "minted hitl record invalid")
        answer = {
            "option_id": "ci-ship",
            "answered_by": "human-1",
            "answered_at": "2026-01-01T01:00:00Z",
            "note": "",
        }
        answered = validate_hitl_answer(record, answer, root)
        check(answered["valid"] and answered["record"]["status"] == "answered", "hitl answer refused")
        check(record["status"] == "open", "hitl answer mutated original")
        answered_record = answered["record"]
        conflict = validate_hitl_answer(answered_record, dict(answer, option_id="watch-pr"), root)
        check(
            not conflict["valid"] and conflict["error_kind"] == "already_answered_conflict",
            "answered conflict not refused",
        )
        noop = validate_hitl_answer(answered_record, answer, root)
        check(noop["valid"] and noop["idempotent_noop"], "same-option answer not idempotent")
        check(
            not validate_hitl_answer(record, dict(answer, option_id="nope"), root)["valid"], "invalid option accepted"
        )
        (planning / "evidence.txt").write_text("tampered\n", encoding="utf-8")
        stale = validate_hitl_answer(record, answer, root)
        check(not stale["valid"] and stale["error_kind"] == "stale_evidence", "stale evidence not refused")
        check(stale["record"]["status"] == "open", "stale refusal mutated record")

    head = "a" * 40
    eligible_doc = _self_test_eligible_doc(head)
    verdict = evaluate_merge_gate(eligible_doc)
    check(verdict["eligible"] and verdict["rubric"]["P4"] == "pending_post_merge", "eligible merge refused")
    check(verdict["reruns_used"] == {"foundation": 1}, "reruns not surfaced")
    changed = copy.deepcopy(eligible_doc)
    changed["head_sha"] = "b" * 40
    changed_verdict = evaluate_merge_gate(changed)
    check(not changed_verdict["eligible"], "SHA change accepted")
    check("muse_sha_mismatch" in changed_verdict["blockers"], "muse SHA mismatch not named")
    check("sha_mismatch:foundation" in changed_verdict["blockers"], "check SHA mismatch not named")
    low = copy.deepcopy(eligible_doc)
    low["muse"]["score"] = 4
    check("muse_below_5" in evaluate_merge_gate(low)["blockers"], "muse below five not refused")
    waived = copy.deepcopy(eligible_doc)
    waived["rubric"][1]["status"] = "waived"
    check("rubric_waived:P2" in evaluate_merge_gate(waived)["blockers"], "waived rubric not refused")
    skipped = copy.deepcopy(eligible_doc)
    skipped["required_checks"][0]["conclusion"] = "skipped"
    check(
        "required_check_not_success:foundation" in evaluate_merge_gate(skipped)["blockers"],
        "skipped required check not refused",
    )
    over = copy.deepcopy(eligible_doc)
    over["reruns_used"] = {"foundation": 3}
    check("rerun_budget_exceeded:foundation" in evaluate_merge_gate(over)["blockers"], "rerun budget not enforced")
    unarmed = copy.deepcopy(eligible_doc)
    unarmed["muse"]["armed"] = False
    check("auto_merge_not_armed" in evaluate_merge_gate(unarmed)["blockers"], "unarmed muse not refused")

    if failures:
        print(json.dumps({"self_test": "fail", "failures": failures}, sort_keys=True))
        return 1
    print(json.dumps({"self_test": "pass", "failures": []}, sort_keys=True))
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _print_json(doc: Any) -> None:
    print(json.dumps(doc, sort_keys=True, indent=2, ensure_ascii=False))


def _read_json_file(path_text: str) -> Any:
    if path_text == "-":
        text = sys.stdin.read()
    else:
        try:
            text = Path(path_text).read_text(encoding="utf-8")
        except OSError as exc:
            raise IntegrationGateError(f"cannot read {path_text}: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise IntegrationGateError(f"{path_text} is not valid JSON: {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="run tempfile fixtures and exit")
    subparsers = parser.add_subparsers(dest="command")

    project_parser = subparsers.add_parser("project", help="pure .planning projection")
    project_parser.add_argument("--repo", default=".", help="repository root")
    project_parser.add_argument("--sync-map", default=None, help="sync-map.json path")
    project_parser.add_argument("--head-sha", default=None, help="head SHA to bind the report to")

    hitl_parser = subparsers.add_parser("hitl-validate", help="validate a HITL record or answer")
    hitl_parser.add_argument("record", help="HITL record JSON path (or - for stdin)")
    hitl_parser.add_argument("--repo", default=".", help="repository root for evidence digests")
    hitl_parser.add_argument("--answer", default=None, help="answer JSON path (or - for stdin)")

    merge_parser = subparsers.add_parser("merge-gate", help="pure SHA-bound merge evaluator")
    merge_parser.add_argument("input", help="merge-gate input JSON path (or - for stdin)")

    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    try:
        if args.command == "project":
            sync_map = load_sync_map(Path(args.sync_map)) if args.sync_map else None
            _print_json(project(args.repo, sync_map, head_sha=args.head_sha))
            return 0
        if args.command == "hitl-validate":
            record = _read_json_file(args.record)
            if args.answer:
                answer = _read_json_file(args.answer)
                result = validate_hitl_answer(record, answer, args.repo)
            else:
                result = validate_hitl_record(record, args.repo)
            _print_json(result)
            return 0 if result["valid"] else 1
        if args.command == "merge-gate":
            doc = _read_json_file(args.input)
            verdict = evaluate_merge_gate(doc)
            _print_json(verdict)
            return 0 if verdict["eligible"] else 1
    except IntegrationGateError as exc:
        _print_json({"valid": False, "eligible": False, "error_kind": "io_or_usage", "errors": [str(exc)]})
        return 2
    parser.print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
