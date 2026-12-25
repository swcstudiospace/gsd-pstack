"""R-4 drift fixtures, local half (design-n7 R-4; AC-RISK-4-local).

Offline mechanism proof before any live tracker write exists: a fixture
.planning state file is projected to the canonical payload of design-n6
SS2.6, and compared against a FAKE external store (plain dict). Owned
fields are exactly the SS2.6 payload fields (planning_key, title, status,
pr_ref, linear_id, notion_level, notion_step); SS2.7 forbids sync from
touching any other field (assignees, labels, descriptions), so divergence
in non-owned fields is ignored while owned-field divergence is `drift`
(.planning wins, SS2.5 — a correction owed, never adopted as truth, and
classification itself writes nothing). A secret canary anywhere in the
projected payload bytes refuses the entity (`secret_scan_hit`, SS2.6),
naming only the pattern, never the value — the scan reuses
quality_gate's pattern list by import, never a copied second list
(SS2.6). The optimistic half of R-4: a write carrying a snapshot taken at
read time is refused when the store moved behind the writer, naming the
field and both values, store unchanged — never last-writer-wins.

No live reads/writes (H4-gated, parent-only); tempfile + dict only.
Run: python3 -m unittest tests.test_risk_drift
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"

GH_CANARY = "ghp_" + "CanaryA" * 5
SK_CANARY = "sk-" + "CanaryB" * 4


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import quality_gate
else:
    quality_gate = _load("quality_gate_risk_drift", SCRIPTS / "quality_gate.py")

# Owned = the design-n6 SS2.6 canonical payload, and nothing else.
OWNED_FIELDS = (
    "planning_key", "title", "status", "pr_ref", "linear_id",
    "notion_level", "notion_step",
)
# SS2.7: sync never touches these, so their divergence cannot be drift.
NON_OWNED_FIELDS = ("assignees", "labels", "description", "comments")

SEMANTIC_STATUSES = ("not-started", "in-progress", "blocked", "done")

PLANNING_FIXTURE = """\
planning_key: n6.s2
title: Routing loop gates
status: in-progress
pr_ref: #62
linear_id: SPE-49103
notion_level: Sub-Issue
notion_step: 3
"""

EXPECTED_PAYLOAD: dict[str, Any] = {
    "planning_key": "n6.s2",
    "title": "Routing loop gates",
    "status": "in-progress",
    "pr_ref": "#62",
    "linear_id": "SPE-49103",
    "notion_level": "Sub-Issue",
    "notion_step": 3,
}


def project_planning_state(text: str) -> dict[str, Any]:
    """SS2.6 projection: fixture .planning state -> canonical payload."""
    raw: dict[str, str] = {}
    for line in text.splitlines():
        if ": " in line:
            key, value = line.split(": ", 1)
            raw[key.strip()] = value.strip()
    payload: dict[str, Any] = {field: raw[field] for field in OWNED_FIELDS}
    if payload["notion_step"].isdigit():
        payload["notion_step"] = int(payload["notion_step"])
    return payload


def canonical_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def payload_digest(payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_bytes(payload)).hexdigest()


def secret_scan(payload: dict[str, Any]) -> str | None:
    """Return the SS2.6 pattern name on a hit, else None. Never the value."""
    blob = canonical_bytes(payload).decode()
    for name, pattern in quality_gate._SECRET_PATTERNS:
        if pattern.search(blob):
            return name
    return None


def validate_payload(payload: dict[str, Any]) -> tuple[str | None, str | None]:
    """SS2.6 validation gate. Returns (error_kind, detail) or (None, None)."""
    hit = secret_scan(payload)
    if hit:
        return "secret_scan_hit", f"pattern={hit}"
    if not str(payload.get("title", "")).strip():
        return "invalid_payload", "title empty"
    if payload.get("status") not in SEMANTIC_STATUSES:
        return "invalid_payload", f"status={payload.get('status')!r}"
    return None, None


def classify_sync_state(projected: dict[str, Any],
                        live_record: dict[str, Any] | None) -> dict[str, Any]:
    """SS2.5 classification of a projection vs live read-back. Pure: no writes."""
    error_kind, detail = validate_payload(projected)
    if error_kind:
        return {"state": "pending", "error_kind": error_kind, "detail": detail,
                "fields": []}
    if live_record is None:
        return {"state": "pending", "error_kind": "target_missing",
                "detail": "no live record", "fields": []}
    differing = [f for f in OWNED_FIELDS if projected.get(f) != live_record.get(f)]
    if not differing:
        return {"state": "in-sync", "error_kind": None, "detail": "",
                "fields": []}
    return {
        "state": "drift",
        "error_kind": None,
        "detail": "; ".join(
            f"{f}: planning={projected.get(f)!r} live={live_record.get(f)!r}"
            for f in differing
        ),
        "fields": differing,
    }


class StaleSnapshotError(RuntimeError):
    pass


class DirectionError(RuntimeError):
    pass


def owned_snapshot(record: dict[str, Any]) -> dict[str, Any]:
    return {f: record.get(f) for f in OWNED_FIELDS}


def optimistic_write(store: dict[str, dict[str, Any]], key: str,
                     snapshot: dict[str, Any], new_values: dict[str, Any],
                     target: str = "linear") -> bool:
    """R-4 optimistic write: refuse when the store moved since the read.

    Mirrors write only to tracker stores; an owner (.planning) target is
    refused by direction (design-n7 R-4 / F-A7). On refusal the store is
    unchanged. On success only owned fields are applied.
    """
    if target == "planning":
        raise DirectionError("mirror write addressed at owner (.planning) store refused")
    error_kind, detail = validate_payload(new_values)
    if error_kind:
        raise StaleSnapshotError(f"payload refused ({error_kind}: {detail})")
    current = owned_snapshot(store[key])
    if current != snapshot:
        moved = [f for f in OWNED_FIELDS if snapshot.get(f) != current.get(f)]
        named = "; ".join(
            f"{f}: snapshot={snapshot.get(f)!r} current={current.get(f)!r}"
            for f in moved
        )
        raise StaleSnapshotError(f"stale snapshot, refusing write: {named}")
    for field in OWNED_FIELDS:
        if field in new_values:
            store[key][field] = new_values[field]
    return True


def fake_store(**overrides: object) -> dict[str, dict[str, Any]]:
    record = dict(EXPECTED_PAYLOAD)
    record.update({
        "assignees": ["alice"],
        "labels": ["routing"],
        "description": "tracker-side description",
        "comments": ["looks fine"],
    })
    record.update(overrides)
    return {EXPECTED_PAYLOAD["planning_key"]: record}


class DriftCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.planning = Path(self._tmp.name) / ".planning" / "STATE-fixture.md"
        self.planning.parent.mkdir(parents=True)
        self.planning.write_text(PLANNING_FIXTURE, encoding="utf-8")
        self.projected = project_planning_state(self.planning.read_text(encoding="utf-8"))
        self.store = fake_store()
        self.key = EXPECTED_PAYLOAD["planning_key"]


class TestProjection(DriftCase):
    def test_fixture_planning_state_projects_to_canonical_payload(self) -> None:
        self.assertEqual(self.projected, EXPECTED_PAYLOAD)

    def test_identical_owned_fields_in_sync_by_digest(self) -> None:
        result = classify_sync_state(self.projected, self.store[self.key])
        self.assertEqual(result["state"], "in-sync")
        self.assertEqual(payload_digest(self.projected),
                         payload_digest(owned_snapshot(self.store[self.key])))


class TestDriftClassification(DriftCase):
    def test_owned_field_divergence_is_drift_planning_wins(self) -> None:
        self.store[self.key]["status"] = "done"  # intervening tracker-side edit
        before = json.loads(json.dumps(self.store))
        result = classify_sync_state(self.projected, self.store[self.key])
        self.assertEqual(result["state"], "drift")
        self.assertEqual(result["fields"], ["status"])
        self.assertIn("planning='in-progress'", result["detail"])
        self.assertIn("live='done'", result["detail"])
        # Classification is read-only: neither side adopted the other.
        self.assertEqual(self.store, before)
        self.assertEqual(self.projected["status"], "in-progress")

    def test_non_owned_divergence_ignored(self) -> None:
        self.store[self.key].update({
            "assignees": ["bob", "carol"],
            "labels": ["changed", "labels"],
            "description": "rewritten elsewhere",
            "comments": [],
        })
        result = classify_sync_state(self.projected, self.store[self.key])
        self.assertEqual(result["state"], "in-sync")
        self.assertEqual(result["fields"], [])

    def test_missing_live_record_is_pending_not_in_sync(self) -> None:
        result = classify_sync_state(self.projected, None)
        self.assertEqual(result["state"], "pending")
        self.assertEqual(result["error_kind"], "target_missing")


class TestSecretCanaryRefusal(DriftCase):
    def test_canary_in_payload_refused_without_leaking_value(self) -> None:
        for canary, pattern in ((GH_CANARY, "github_token"), (SK_CANARY, "api_key_sk")):
            with self.subTest(pattern=pattern):
                poisoned = dict(self.projected, title=f"Routing {canary} gates")
                before = json.loads(json.dumps(self.store))
                result = classify_sync_state(poisoned, self.store[self.key])
                self.assertEqual(result["state"], "pending")
                self.assertEqual(result["error_kind"], "secret_scan_hit")
                self.assertIn(f"pattern={pattern}", result["detail"])
                self.assertNotIn(canary, json.dumps(result))
                self.assertEqual(self.store, before)

    def test_canary_payload_write_refused_store_unchanged(self) -> None:
        poisoned = dict(self.projected, title=f"Routing {GH_CANARY} gates")
        before = json.loads(json.dumps(self.store))
        with self.assertRaises(StaleSnapshotError):
            optimistic_write(
                self.store, self.key, owned_snapshot(self.store[self.key]), poisoned)
        self.assertEqual(self.store, before)
        self.assertNotIn(GH_CANARY, json.dumps(self.store))


class TestOptimisticWrite(DriftCase):
    def test_intervening_mutation_refused_store_unchanged(self) -> None:
        snapshot = owned_snapshot(self.store[self.key])  # read S
        self.store[self.key]["status"] = "done"          # mutated behind writer
        with self.assertRaises(StaleSnapshotError) as ctx:
            optimistic_write(self.store, self.key, snapshot, self.projected)
        message = str(ctx.exception)
        self.assertIn("status", message)
        self.assertIn("'in-progress'", message)
        self.assertIn("'done'", message)
        # Never last-writer-wins: the intervening edit survives.
        self.assertEqual(self.store[self.key]["status"], "done")

    def test_no_intervening_mutation_write_proceeds_owned_only(self) -> None:
        snapshot = owned_snapshot(self.store[self.key])
        new_values = dict(self.projected, status="blocked", pr_ref="#63")
        self.assertTrue(
            optimistic_write(self.store, self.key, snapshot, new_values))
        self.assertEqual(self.store[self.key]["status"], "blocked")
        self.assertEqual(self.store[self.key]["pr_ref"], "#63")
        # Non-owned tracker fields are never touched by the write.
        self.assertEqual(self.store[self.key]["assignees"], ["alice"])
        self.assertEqual(self.store[self.key]["labels"], ["routing"])

    def test_mirror_write_to_owner_store_refused(self) -> None:
        snapshot = owned_snapshot(self.store[self.key])
        with self.assertRaises(DirectionError):
            optimistic_write(self.store, self.key, snapshot, self.projected,
                             target="planning")
        self.assertEqual(self.store[self.key]["status"], "in-progress")


if __name__ == "__main__":
    unittest.main()
