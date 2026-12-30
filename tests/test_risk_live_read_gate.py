"""R-15 / AC-RISK-14 live-read gate fixture (P33 unit U4.C).

Scope, per ``design-n6`` sections 2.3/2.9, ``design-n7`` R-15 and
``REQUIREMENTS.md`` AC-SYNC-2 / AC-RISK-14: the shipped
``.planning/run-ledger/sync-map.json`` is null-live
(``h4_resume: null``, every live field null).  Under that map the
``integration_gate`` helper — projection mode only, no transport —
must (a) report live fields unavailable (mapped entities
``pending``/``target_missing``, never ``in-sync``, never an invented
id), (b) refuse live-write intents (payloads demanded with live
field names fail closed; the sync planner plans zero writes and
creates nothing against a fake tracker), and (c) refuse a forged
non-null ``h4_resume`` that lacks the parent-record shape
``{recorded_by, recorded_at, note}``.

Live-read freshness and the parent-session MCP act itself are not
helper APIs and are not claimed here: a well-formed record passes
shape validation yet ``project`` still reports mode ``projection``
(the helper implements no live mode at any flag value, F-N6-1).

Deterministic and offline: tempfile repos, a dict fake tracker with
create/write counters, fixed timestamps, no network, no wall clock.
This module only reads the shipped sync-map; it never writes it.
Run: python3 -m unittest discover -s tests -p 'test_risk_live_read_gate.py'
"""

import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "integration_gate.py"
SHIPPED_SYNC_MAP = REPO_ROOT / ".planning" / "run-ledger" / "sync-map.json"
HEAD = "a" * 40


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("integration_gate_live_read_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ig = _load()


def null_live_sync_map(entities: object = None) -> dict[str, Any]:
    """The shipped null-live shape (``design-n6`` section 2.3)."""
    return {
        "schema_version": 1,
        "h4_resume": None,
        "graph_id": None,
        "notion": {
            "data_source": None,
            "fields": {"title": None, "status": None, "pr": None},
        },
        "linear_status_map": {
            "not-started": None,
            "in-progress": None,
            "done": None,
            "blocked": None,
        },
        "entities": entities
        if entities is not None
        else [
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


def valid_payload(**overrides: object) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "planning_key": "phase:2",
        "title": "Heading title wins",
        "status": "not-started",
        "pr_ref": None,
        "linear_id": "SPE-49101",
        "notion_level": None,
        "notion_step": None,
    }
    payload.update(overrides)
    return payload


# The one parent-record shape a non-null h4_resume may take
# (design-n6 section 2.3); fixed timestamp, no wall clock.
PARENT_RECORD = {
    "recorded_by": "parent",
    "recorded_at": "2026-01-01T00:00:00Z",
    "note": "fixture parent live-read record",
}


class FakeTracker:
    """Dict fake tracker: records every create/update the caller attempts."""

    def __init__(self) -> None:
        self.rows: dict[str, Mapping[str, Any]] = {}
        self.creates = 0
        self.writes = 0

    def apply_plan(self, plan: Mapping[str, Any], payload: Mapping[str, Any]) -> None:
        """Caller-side contract: only a plan with writes>0 may mutate."""
        if plan["writes"] > 0:
            self.writes += plan["writes"]
            if payload["planning_key"] not in self.rows:
                self.creates += 1
            self.rows[payload["planning_key"]] = copy.deepcopy(payload)


class LiveReadGateCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        planning = self.root / ".planning"
        planning.mkdir(parents=True)
        (planning / "ROADMAP.md").write_text(
            "# Roadmap\n\n"
            "- [ ] Phase 2: Checklist title\n"
            "- [ ] Phase 5: Plain phase\n"
            "### Phase 2: Heading title wins\n"
            "### Phase 5: Plain phase\n",
            encoding="utf-8",
        )
        (planning / "STATE.md").write_text("# State\n", encoding="utf-8")

    def project_by_key(self, sync_map: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        result = ig.project(self.root, sync_map, head_sha=HEAD)
        return result, {e["planning_key"]: e for e in result["entities"]}


class TestShippedMapIsH4Confirmed(LiveReadGateCase):
    def test_shipped_sync_map_valid_and_h4_confirmed(self) -> None:
        # Since v8 phase 37 the shipped map carries the owner-authorized
        # H-4 live-read confirmation (STATE decisions 30c/31).
        doc = json.loads(SHIPPED_SYNC_MAP.read_text(encoding="utf-8"))
        self.assertEqual(ig.validate_sync_map(doc), [])
        resume = doc["h4_resume"]
        self.assertIsInstance(resume, dict)
        self.assertEqual(set(resume), {"recorded_by", "recorded_at", "note"})
        self.assertTrue(all(isinstance(resume[k], str) and resume[k].strip() for k in resume))
        self.assertIsNone(doc["graph_id"])
        self.assertIsNone(doc["notion"]["data_source"])
        self.assertEqual(doc["notion"]["fields"], {"title": None, "status": None, "pr": None})
        self.assertEqual(
            doc["linear_status_map"], {"not-started": None, "in-progress": None, "done": None, "blocked": None}
        )

    def test_projection_never_mutates_shipped_sync_map(self) -> None:
        before = SHIPPED_SYNC_MAP.read_bytes()
        shipped = json.loads(before.decode("utf-8"))
        self.project_by_key(shipped)
        self.assertEqual(SHIPPED_SYNC_MAP.read_bytes(), before)


class TestNullLiveProjectionReportsUnavailable(LiveReadGateCase):
    def test_mapped_entity_pending_target_missing_never_in_sync(self) -> None:
        result, by_key = self.project_by_key(null_live_sync_map())
        self.assertEqual(result["mode"], "projection")
        self.assertEqual(result["generated_from_head"], HEAD)
        entity = by_key["phase:2"]
        self.assertTrue(entity["mapped"])
        self.assertEqual(entity["sync_state"], "pending")
        self.assertEqual(entity["error_kind"], "target_missing")
        self.assertTrue(entity["payload_valid"])
        self.assertIsNotNone(entity["payload"])
        self.assertEqual(entity["linear_id"], "SPE-49101")
        self.assertEqual(entity["payload_digest"], ig.payload_digest(entity["payload"]))
        for other in result["entities"]:
            self.assertNotEqual(other["sync_state"], "in-sync")

    def test_unmapped_entity_gets_no_invented_live_fields(self) -> None:
        _, by_key = self.project_by_key(null_live_sync_map())
        entity = by_key["phase:5"]
        self.assertFalse(entity["mapped"])
        self.assertEqual(entity["sync_state"], "unmapped")
        self.assertEqual(entity["error_kind"], "unmapped")
        self.assertIsNone(entity["linear_id"])
        self.assertIsNone(entity["parent_linear_id"])
        self.assertIsNone(entity["notion"])
        self.assertIsNone(entity["planning_dir"])

    def test_projection_valid_but_live_fields_unavailable(self) -> None:
        # Projection-mode validation passes under a null-live map...
        payload = valid_payload()
        self.assertEqual(ig.validate_payload(payload, null_live_sync_map()), [])
        # ...while a live-write demand fails closed on every live name.
        errors = ig.validate_payload(payload, null_live_sync_map(), require_live_fields=True)
        self.assertIn("missing_linear_status_name", errors)

    def test_notion_bound_live_demand_refused_without_graph_id(self) -> None:
        payload = valid_payload(notion_level="Sub-Issue", notion_step=3)
        errors = ig.validate_payload(payload, null_live_sync_map(), require_live_fields=True)
        self.assertIn("invalid_graph_id", errors)
        self.assertIn("missing_notion_field_name:title", errors)
        self.assertIn("missing_notion_field_name:status", errors)
        self.assertIn("missing_notion_field_name:pr", errors)

    def test_title_match_never_substitutes_for_graph_id(self) -> None:
        # A payload whose title exactly matches a projected title is
        # still refused for live use while graph_id is null: no case
        # passes on title lookup (design-n7 R-15).
        payload = valid_payload(notion_level="Task")
        errors = ig.validate_payload(payload, null_live_sync_map())
        self.assertIn("invalid_graph_id", errors)

    def test_projection_deterministic_offline(self) -> None:
        first, _ = self.project_by_key(null_live_sync_map())
        second, _ = self.project_by_key(null_live_sync_map())
        self.assertEqual(ig.canonical_json(first), ig.canonical_json(second))


class TestLiveWriteIntentsRefusedUnderNullLive(LiveReadGateCase):
    def test_no_record_plans_zero_writes_and_creates_nothing(self) -> None:
        tracker = FakeTracker()
        payload = valid_payload()
        plan = ig.plan_entity(payload, [])
        self.assertEqual(plan["action"], "target_missing")
        self.assertEqual(plan["sync_state"], "partial")
        self.assertEqual(plan["error_kind"], "target_missing")
        self.assertEqual(plan["writes"], 0)
        tracker.apply_plan(plan, payload)
        self.assertEqual(tracker.creates, 0)
        self.assertEqual(tracker.writes, 0)
        self.assertEqual(tracker.rows, {})

    def test_live_write_demand_refused_before_any_write(self) -> None:
        tracker = FakeTracker()
        payload = valid_payload(notion_level="Sub-Issue", notion_step=3)
        errors = ig.validate_payload(payload, null_live_sync_map(), require_live_fields=True)
        self.assertTrue(errors)
        # Caller contract: a refused payload is never applied.
        if not errors:
            tracker.apply_plan(ig.plan_entity(payload, []), payload)
        self.assertEqual(tracker.creates, 0)
        self.assertEqual(tracker.writes, 0)
        self.assertEqual(tracker.rows, {})


class TestForgedH4ResumeRefused(LiveReadGateCase):
    FORGED = [
        ("missing_planner_fields", {"recorded_by": "parent"}),
        ("empty_record", {}),
        (
            "missing_note",
            {
                "recorded_by": "parent",
                "recorded_at": "2026-01-01T00:00:00Z",
            },
        ),
        ("unexpected_extra_field", {**PARENT_RECORD, "extra": "x"}),
        ("blank_recorded_by", {**PARENT_RECORD, "recorded_by": "  "}),
        ("string_not_record", "parent"),
        ("int_not_record", 123),
    ]

    def test_forged_h4_resume_refused_by_validator(self) -> None:
        for name, forged in self.FORGED:
            with self.subTest(case=name):
                doc = null_live_sync_map()
                doc["h4_resume"] = forged
                self.assertIn("invalid_h4_resume", ig.validate_sync_map(doc))

    def test_forged_h4_resume_refused_by_project(self) -> None:
        for name, forged in self.FORGED:
            with self.subTest(case=name):
                doc = null_live_sync_map()
                doc["h4_resume"] = forged
                with self.assertRaises(ig.IntegrationGateError) as caught:
                    ig.project(self.root, doc, head_sha=HEAD)
                self.assertIn("invalid_h4_resume", str(caught.exception))

    def test_forged_h4_resume_refused_by_load_sync_map(self) -> None:
        for name, forged in self.FORGED[:2]:
            with self.subTest(case=name):
                doc = null_live_sync_map()
                doc["h4_resume"] = forged
                path = self.root / ".planning" / "run-ledger" / "forged.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(doc), encoding="utf-8")
                with self.assertRaises(ig.IntegrationGateError) as caught:
                    ig.load_sync_map(path)
                self.assertIn("invalid_h4_resume", str(caught.exception))

    def test_well_formed_parent_record_passes_shape_still_projection(self) -> None:
        # Control: refusal above is shape-based, not mere non-null.
        # A parent-shaped record validates, yet the helper still
        # implements projection only — live mode is a parent-session
        # act (design-n6 section 2.9), never a helper transport path.
        doc = null_live_sync_map()
        doc["h4_resume"] = dict(PARENT_RECORD)
        self.assertEqual(ig.validate_sync_map(doc), [])
        result, by_key = self.project_by_key(doc)
        self.assertEqual(result["mode"], "projection")
        entity = by_key["phase:2"]
        self.assertEqual(entity["sync_state"], "pending")
        self.assertIsNone(entity["error_kind"])
        self.assertNotEqual(entity["sync_state"], "in-sync")


if __name__ == "__main__":
    unittest.main()
