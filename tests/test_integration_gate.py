"""Stdlib unittest suite for omp-plugin/scripts/integration_gate.py.

Offline fixtures only (tempfile repos, dict fake stores, fixed
timestamps): projection, HITL validation, merge-gate evaluation, dedup
and bounded retry per design-n6 sections 2-4 / design-n7 R-1, R-2,
R-4, R-8, R-9, R-10.
Run: python3 -m unittest discover -s tests -p 'test_integration_gate.py'
"""

import ast
import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "integration_gate.py"
SHIPPED_SYNC_MAP = REPO_ROOT / ".planning" / "run-ledger" / "sync-map.json"
HEAD = "a" * 40
OTHER_HEAD = "b" * 40


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("integration_gate_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ig = _load()


def null_live_sync_map(entities: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "h4_resume": None,
        "graph_id": None,
        "notion": {"data_source": None, "fields": {"title": None, "status": None, "pr": None}},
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
        "title": "Next phase",
        "status": "in-progress",
        "pr_ref": "#62",
        "linear_id": "SPE-49101",
        "notion_level": None,
        "notion_step": None,
    }
    payload.update(overrides)
    return payload


def eligible_merge_doc(head_sha: str = HEAD) -> dict[str, Any]:
    return {
        "pr_number": 7,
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


class TempRepoCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.planning = self.root / ".planning"
        self.planning.mkdir(parents=True)

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_roadmap(self, text: str) -> Path:
        return self.write(".planning/ROADMAP.md", text)

    def write_state(self, text: str) -> Path:
        return self.write(".planning/STATE.md", text)


class TransportBanTest(unittest.TestCase):
    def test_no_transport_imports_in_helper_source(self) -> None:
        tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
        roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                roots.add(node.module.split(".")[0])
        forbidden = {
            "ur" + "llib",
            "ht" + "tp",
            "so" + "cket",
            "req" + "uests",
            "htt" + "px",
            "ftp" + "lib",
            "smtp" + "lib",
            "telnet" + "lib",
            "subprocess",
        }
        self.assertTrue(roots.isdisjoint(forbidden), roots & forbidden)

    def test_secret_patterns_are_quality_gate_object(self) -> None:
        quality_gate = ig._load_quality_gate()
        self.assertIs(ig.load_secret_patterns(), quality_gate._SECRET_PATTERNS)


class ProjectTest(TempRepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.token = "ghp_" + "A" * 24
        self.write_roadmap(
            "# Roadmap\n\n"
            "## Milestone v1: Alpha\n"
            "- [x] Phase 1: Done phase #12\n"
            "- [ ] Phase 2: Checklist title\n"
            "- [ ] Phase 5: Plain phase\n"
            "### Phase 2: Heading title wins\n"
            "### Phase 3: Half done phase #34\n"
            "### Phase 4:\n"
            f"### Phase 6: leaked {self.token}\n"
            "## Programme: Muse routing\n"
        )
        self.write_state("# State\n\n- Phase 1 pending merge for review\n- Phase 2 blocked on a decision\n")

    def project_by_key(self, sync_map: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
        sync_map = null_live_sync_map() if sync_map is None else sync_map
        result = ig.project(self.root, sync_map, head_sha=HEAD)
        return result, {e["planning_key"]: e for e in result["entities"]}

    def test_union_of_heading_and_checklist_is_one_phase_entity(self) -> None:
        _, by_key = self.project_by_key()
        self.assertIn("phase:2", by_key)
        self.assertEqual(by_key["phase:2"]["title"], "Heading title wins")
        self.assertEqual(by_key["phase:2"]["pr_ref"], None)

    def test_status_derivation_done_blocked_in_progress_not_started(self) -> None:
        _, by_key = self.project_by_key()
        self.assertEqual(by_key["phase:1"]["status"], "done")
        self.assertEqual(by_key["phase:2"]["status"], "blocked")
        self.assertEqual(by_key["phase:3"]["status"], "in-progress")
        self.assertEqual(by_key["phase:5"]["status"], "not-started")

    def test_stale_line_suspect_reported_not_corrected(self) -> None:
        _, by_key = self.project_by_key()
        self.assertTrue(by_key["phase:1"]["stale_line_suspect"])
        self.assertFalse(by_key["phase:2"]["stale_line_suspect"])

    def test_milestone_and_programme_entities(self) -> None:
        _, by_key = self.project_by_key()
        self.assertEqual(by_key["milestone:v1"]["kind"], "milestone")
        self.assertEqual(by_key["programme:routing"]["kind"], "programme")
        self.assertEqual(by_key["programme:routing"]["title"], "Muse routing")

    def test_line_mentions_phase_word_boundaries_and_ranges(self) -> None:
        mention = ig._line_mentions_phase
        self.assertTrue(mention("Phase 1 blocked", 1))
        self.assertTrue(mention("phase-1 blocked", 1))
        self.assertTrue(mention("Phase:1 blocked", 1))
        self.assertTrue(mention("phase 01 blocked", 1))
        self.assertFalse(mention("Phase 10 blocked", 1))
        self.assertFalse(mention("Phase 11 blocked", 1))
        self.assertFalse(mention("Phase 19 blocked", 1))
        self.assertFalse(mention("Phase 20 blocked", 2))
        self.assertTrue(mention("Phase 20 blocked", 20))
        self.assertFalse(mention("subphase 1 blocked", 1))
        self.assertTrue(mention("phases 16-20 blocked", 16))
        self.assertTrue(mention("phases 16-20 blocked", 18))
        self.assertTrue(mention("phases 16-20 blocked", 20))
        self.assertTrue(mention("phases 16–20 blocked", 19))
        self.assertFalse(mention("phases 16-20 blocked", 15))
        self.assertFalse(mention("phases 16-20 blocked", 21))
        self.assertFalse(mention("phases 16-20 blocked", 1))

    def test_phase_status_no_prefix_collision_with_10_20(self) -> None:
        self.write_roadmap(
            "# Roadmap\n\n"
            "- [ ] Phase 1: One\n"
            "- [ ] Phase 2: Two\n"
            "- [ ] Phase 10: Ten\n"
            "- [ ] Phase 20: Twenty\n"
            "### Phase 1: One\n"
            "### Phase 2: Two\n"
            "### Phase 10: Ten\n"
            "### Phase 20: Twenty\n"
        )
        self.write_state("- Phase 10 blocked on ten\n- Phase 20 parked-hitl for twenty\n")
        _, by_key = self.project_by_key()
        self.assertEqual(by_key["phase:1"]["status"], "not-started")
        self.assertEqual(by_key["phase:2"]["status"], "not-started")
        self.assertEqual(by_key["phase:10"]["status"], "blocked")
        self.assertEqual(by_key["phase:20"]["status"], "blocked")

    def test_stale_line_no_prefix_collision_with_10_20(self) -> None:
        self.write_roadmap(
            "# Roadmap\n\n"
            "- [x] Phase 1: One #11\n"
            "- [x] Phase 2: Two #12\n"
            "- [x] Phase 10: Ten #110\n"
            "- [x] Phase 20: Twenty #120\n"
            "### Phase 1: One\n"
            "### Phase 2: Two\n"
            "### Phase 10: Ten\n"
            "### Phase 20: Twenty\n"
        )
        self.write_state(
            "- Phase 10 pending merge for ten\n- Phase 20 pending merge for twenty\n- Phase 2 pending merge for two\n"
        )
        _, by_key = self.project_by_key()
        self.assertFalse(by_key["phase:1"]["stale_line_suspect"])
        self.assertTrue(by_key["phase:2"]["stale_line_suspect"])
        self.assertTrue(by_key["phase:10"]["stale_line_suspect"])
        self.assertTrue(by_key["phase:20"]["stale_line_suspect"])

    def test_shipped_sync_map_programme_entity_mapped(self) -> None:
        shipped = json.loads(SHIPPED_SYNC_MAP.read_text(encoding="utf-8"))
        _, by_key = self.project_by_key(sync_map=shipped)
        entity = by_key["programme:routing"]
        self.assertTrue(entity["mapped"])
        self.assertNotEqual(entity["sync_state"], "unmapped")
        self.assertEqual(entity["linear_id"], "SPE-49088")

    def test_legacy_muse_programme_row_matches_routing_entity(self) -> None:
        legacy = null_live_sync_map()
        legacy["entities"] = [
            {
                "planning_key": "programme:muse",
                "kind": "programme",
                "linear_id": "SPE-49088",
                "parent_linear_id": None,
                "notion": None,
                "planning_dir": None,
                "pr_ref": None,
            }
        ]
        _, by_key = self.project_by_key(sync_map=legacy)
        self.assertTrue(by_key["programme:routing"]["mapped"])
        self.assertEqual(by_key["programme:routing"]["linear_id"], "SPE-49088")

    def test_mapped_entity_pending_target_missing_with_digest(self) -> None:
        result, by_key = self.project_by_key()
        entity = by_key["phase:2"]
        self.assertTrue(entity["mapped"])
        self.assertEqual(entity["sync_state"], "pending")
        self.assertEqual(entity["error_kind"], "target_missing")
        self.assertEqual(entity["linear_id"], "SPE-49101")
        self.assertEqual(entity["payload_digest"], ig.payload_digest(entity["payload"]))
        self.assertEqual(result["generated_from_head"], HEAD)
        self.assertEqual(result["mode"], "projection")

    def test_unmapped_entity_never_gets_invented_id(self) -> None:
        _, by_key = self.project_by_key()
        entity = by_key["phase:5"]
        self.assertFalse(entity["mapped"])
        self.assertEqual(entity["sync_state"], "unmapped")
        self.assertIsNone(entity["linear_id"])
        self.assertIsNone(entity["planning_dir"])

    def test_secret_title_refused_not_stripped_and_not_leaked(self) -> None:
        result, by_key = self.project_by_key()
        entity = by_key["phase:6"]
        self.assertIsNone(entity["payload"])
        self.assertIsNone(entity["payload_digest"])
        self.assertEqual(entity["error_kind"], "secret_scan_hit")
        self.assertTrue(any(code.startswith("secret_scan_hit:") for code in entity["errors"]))
        self.assertNotIn(self.token, ig.canonical_json(result))

    def test_empty_title_phase_is_invalid(self) -> None:
        _, by_key = self.project_by_key()
        self.assertIn("invalid_title", by_key["phase:4"]["errors"])
        self.assertFalse(by_key["phase:4"]["payload_valid"])

    def test_missing_roadmap_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ig.IntegrationGateError):
                ig.project(tmp, null_live_sync_map())

    def test_malformed_sync_map_raises(self) -> None:
        bad = null_live_sync_map()
        bad["unexpected"] = True
        with self.assertRaises(ig.IntegrationGateError):
            ig.project(self.root, bad)

    def test_projection_is_deterministic(self) -> None:
        first, _ = self.project_by_key()
        second, _ = self.project_by_key()
        self.assertEqual(ig.canonical_json(first), ig.canonical_json(second))


class SyncMapShapeTest(unittest.TestCase):
    def test_shipped_sync_map_is_valid_and_h4_confirmed(self) -> None:
        # Since v8 phase 37 the shipped map carries the owner-authorized
        # H-4 live-read confirmation (STATE decisions 30c/31); the other
        # live fields stay null (projection-only beyond the confirmation).
        doc = json.loads(SHIPPED_SYNC_MAP.read_text(encoding="utf-8"))
        self.assertEqual(ig.validate_sync_map(doc), [])
        resume = doc["h4_resume"]
        self.assertIsInstance(resume, dict)
        self.assertEqual(set(resume), {"recorded_by", "recorded_at", "note"})
        self.assertTrue(all(isinstance(resume[k], str) and resume[k].strip() for k in resume))
        self.assertIsNone(doc["graph_id"])
        self.assertIsNone(doc["notion"]["data_source"])
        self.assertEqual(
            doc["notion"]["fields"],
            {"title": None, "status": None, "pr": None},
        )
        self.assertEqual(
            doc["linear_status_map"],
            {"not-started": None, "in-progress": None, "done": None, "blocked": None},
        )
        self.assertEqual(doc["entities"][0]["planning_key"], "programme:routing")
        self.assertEqual(doc["entities"][0]["linear_id"], "SPE-49088")
        self.assertIsNone(doc["entities"][0]["planning_dir"])
        self.assertIsNone(doc["entities"][0]["notion"])

    def test_extra_keys_at_every_level_refused(self) -> None:
        doc = null_live_sync_map()
        doc["notion"]["surprise"] = 1
        self.assertTrue(ig.validate_sync_map(doc))
        doc = null_live_sync_map()
        doc["entities"][0]["surprise"] = 1
        self.assertTrue(ig.validate_sync_map(doc))

    def test_bad_linear_id_and_partial_h4_resume_refused(self) -> None:
        doc = null_live_sync_map()
        doc["entities"][0]["linear_id"] = "PROJ-1"
        self.assertIn("invalid_linear_id", ig.validate_sync_map(doc))
        doc = null_live_sync_map()
        doc["h4_resume"] = {"recorded_by": "parent"}
        self.assertIn("invalid_h4_resume", ig.validate_sync_map(doc))


class PayloadValidationTest(unittest.TestCase):
    def test_valid_payload(self) -> None:
        self.assertEqual(ig.validate_payload(valid_payload()), [])

    def test_malformed_payload_refused(self) -> None:
        payload = valid_payload()
        del payload["status"]
        payload["extra_field"] = 1
        errors = ig.validate_payload(payload)
        self.assertIn("malformed_payload:missing:status", errors)
        self.assertIn("malformed_payload:unexpected:extra_field", errors)
        plan = ig.plan_entity(payload, [])
        self.assertEqual(plan["action"], "refused")
        self.assertEqual(plan["writes"], 0)

    def test_field_rules(self) -> None:
        self.assertIn("invalid_title", ig.validate_payload(valid_payload(title="  ")))
        self.assertIn("invalid_status", ig.validate_payload(valid_payload(status="running")))
        self.assertIn("invalid_linear_id", ig.validate_payload(valid_payload(linear_id="PX-2")))
        self.assertIn("invalid_pr_ref", ig.validate_payload(valid_payload(pr_ref="PR-2")))

    def test_notion_step_rules(self) -> None:
        sub = valid_payload(notion_level="Sub-Issue", notion_step=3)
        self.assertEqual(ig.validate_payload(sub), [])
        self.assertIn("invalid_notion_step", ig.validate_payload(valid_payload(notion_level="Sub-Issue")))
        self.assertIn("invalid_notion_step", ig.validate_payload(valid_payload(notion_level="Task", notion_step=3)))

    def test_secret_payload_refused_by_name_only(self) -> None:
        token = "ghp_" + "B" * 24
        errors = ig.validate_payload(valid_payload(title=f"leak {token}"))
        self.assertTrue(any(code.startswith("secret_scan_hit:") for code in errors), errors)
        self.assertNotIn(token, " ".join(errors))

    def test_graph_id_required_when_notion_bound(self) -> None:
        sub = valid_payload(notion_level="Sub-Issue", notion_step=1)
        sync_map = null_live_sync_map()
        self.assertIn("invalid_graph_id", ig.validate_payload(sub, sync_map))
        sync_map["graph_id"] = "ut-abc123-def456"
        self.assertEqual(ig.validate_payload(sub, sync_map), [])

    def test_live_field_names_required_only_when_demanded(self) -> None:
        sync_map = null_live_sync_map()
        errors = ig.validate_payload(valid_payload(), sync_map, require_live_fields=True)
        self.assertIn("missing_linear_status_name", errors)
        self.assertEqual(ig.validate_payload(valid_payload(), sync_map), [])


class CountingStore(dict[str, Any]):
    def __init__(self) -> None:
        super().__init__()
        self.creates = 0
        self.sets = 0

    def __setitem__(self, key: str, value: Any) -> None:
        self.sets += 1
        if key not in self:
            self.creates += 1
        super().__setitem__(key, value)


class PlannerDedupTest(unittest.TestCase):
    def test_target_missing_no_create(self) -> None:
        plan = ig.plan_entity(valid_payload(), [])
        self.assertEqual(plan["action"], "target_missing")
        self.assertEqual(plan["writes"], 0)

    def test_in_sync_noop_zero_writes(self) -> None:
        plan = ig.plan_entity(valid_payload(), [valid_payload()])
        self.assertEqual(plan["sync_state"], "in-sync")
        self.assertEqual(plan["writes"], 0)

    def test_duplicate_target_drift_no_writes(self) -> None:
        plan = ig.plan_entity(valid_payload(), [valid_payload(), valid_payload()])
        self.assertEqual(plan["sync_state"], "drift")
        self.assertEqual(plan["error_kind"], "duplicate_target")
        self.assertEqual(plan["writes"], 0)

    def test_drift_detection_on_owned_fields(self) -> None:
        live = valid_payload(title="Human edit", status="done", pr_ref="#99")
        drift = ig.detect_drift(valid_payload(), live)
        self.assertTrue(drift["drift"])
        self.assertEqual(drift["fields"], ["pr_ref", "status", "title"])
        plan = ig.plan_entity(valid_payload(), [live])
        self.assertEqual(plan["action"], "update_needed")
        self.assertEqual(plan["drift_fields"], ["pr_ref", "status", "title"])

    def test_no_drift_on_equal_or_missing_live(self) -> None:
        self.assertFalse(ig.detect_drift(valid_payload(), valid_payload())["drift"])
        self.assertFalse(ig.detect_drift(valid_payload(), None)["drift"])

    def test_upsert_same_payload_twice_creates_once(self) -> None:
        store = CountingStore()
        first = ig.upsert_payload(store, valid_payload())
        second = ig.upsert_payload(store, valid_payload())
        self.assertTrue(first["created"])
        self.assertTrue(second["noop"])
        self.assertEqual(len(store), 1)
        self.assertEqual(store.creates, 1)

    def test_crash_after_create_then_retry_dedupes_by_digest(self) -> None:
        store = CountingStore()
        calls: list[str] = []

        def apply_fn(entity: dict[str, Any]) -> str:
            calls.append(entity["planning_key"])
            result = ig.upsert_payload(store, entity)
            # Crash after the create landed, before any verdict store-back.
            if len(calls) == 1:
                raise RuntimeError("simulated crash after create")
            return "pending" if result["refused"] else "in-sync"

        outcome = ig.run_sync_attempts([valid_payload()], apply_fn)
        self.assertEqual(len(store), 1)
        self.assertEqual(store.creates, 1)
        self.assertEqual(outcome["attempts"]["phase:2"], 2)
        self.assertEqual(outcome["results"][0]["sync_state"], "in-sync")


class RetryTest(unittest.TestCase):
    def test_partial_failure_retry_failed_only_counting(self) -> None:
        calls = {"phase:1": 0, "phase:2": 0, "phase:3": 0}

        def apply_fn(entity: dict[str, Any]) -> dict[str, str] | str:
            key = entity["planning_key"]
            calls[key] += 1
            if key == "phase:2" and calls[key] == 1:
                return {"sync_state": "partial", "error_kind": "transport_error"}
            return "in-sync"

        entities = [
            valid_payload(planning_key="phase:1"),
            valid_payload(planning_key="phase:2"),
            valid_payload(planning_key="phase:3"),
        ]
        prior = {
            "phase:1": {
                "planning_key": "phase:1",
                "sync_state": "in-sync",
                "error_kind": None,
                "attempts": 1,
            },
        }
        outcome = ig.run_sync_attempts(entities, apply_fn, prior_results=prior)
        self.assertEqual(calls, {"phase:1": 0, "phase:2": 2, "phase:3": 1})
        self.assertEqual(outcome["attempts"], {"phase:1": 1, "phase:2": 2, "phase:3": 1})
        states = {r["planning_key"]: r["sync_state"] for r in outcome["results"]}
        self.assertEqual(states, {"phase:1": "in-sync", "phase:2": "in-sync", "phase:3": "in-sync"})

    def test_always_failing_entity_stops_at_budget(self) -> None:
        calls: list[str] = []

        def apply_fn(entity: dict[str, Any]) -> dict[str, str]:
            calls.append(entity["planning_key"])
            return {"sync_state": "unavailable", "error_kind": "transport_error"}

        outcome = ig.run_sync_attempts([valid_payload()], apply_fn)
        self.assertEqual(len(calls), 3)
        self.assertEqual(outcome["attempts"]["phase:2"], 3)
        self.assertEqual(outcome["results"][0]["sync_state"], "unavailable")

    def test_select_retry_entities_excludes_terminal_and_duplicate(self) -> None:
        results = [
            {"planning_key": "a", "sync_state": "in-sync", "error_kind": None, "attempts": 1},
            {"planning_key": "b", "sync_state": "partial", "error_kind": "target_missing", "attempts": 1},
            {"planning_key": "c", "sync_state": "drift", "error_kind": "duplicate_target", "attempts": 1},
            {"planning_key": "d", "sync_state": "drift", "error_kind": None, "attempts": 1},
            {"planning_key": "e", "sync_state": "unavailable", "error_kind": "transport_error", "attempts": 3},
            {"planning_key": "f", "sync_state": "pending", "error_kind": "validation_failed", "attempts": 1},
        ]
        self.assertEqual(ig.select_retry_entities(results), ["b", "d"])


class HitlTest(TempRepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.write(".planning/evidence.txt", "evidence-bytes\n")
        self.record = ig.mint_hitl_record(
            question="Which tool should run?",
            options=[
                {"id": "ci-ship", "label": "ci-ship", "tradeoffs": ["score 3"]},
                "watch-pr",
            ],
            evidence=[".planning/evidence.txt"],
            source={"kind": "runner-parked", "ref": "run-1"},
            resume_condition="re-dispatch explicit tool",
            on_answer={"action": "explicit-redispatch", "tool_option_field": "id"},
            created_at="2026-01-01T00:00:00Z",
            root=self.root,
        )
        self.answer = {
            "option_id": "ci-ship",
            "answered_by": "human-1",
            "answered_at": "2026-01-01T01:00:00Z",
            "note": "ship it",
        }

    def test_minted_record_valid_and_content_addressed(self) -> None:
        self.assertTrue(ig.validate_hitl_record(self.record, self.root)["valid"])
        self.assertEqual(len(self.record["id"]), 64)
        found = ig.find_existing_hitl(
            [self.record],
            question="Which tool should run?",
            option_ids=["ci-ship", "watch-pr"],
            evidence_digest_value=self.record["evidence_digest"],
            source_kind="runner-parked",
        )
        self.assertIs(found, self.record)

    def test_answer_happy_path_does_not_mutate_open_record(self) -> None:
        result = ig.validate_hitl_answer(self.record, self.answer, self.root)
        self.assertTrue(result["valid"])
        self.assertEqual(result["record"]["status"], "answered")
        self.assertEqual(result["record"]["answer"]["option_id"], "ci-ship")
        self.assertEqual(self.record["status"], "open")
        self.assertIsNone(self.record["answer"])

    def test_option_membership_and_answer_fields_refused(self) -> None:
        bad_option = ig.validate_hitl_answer(
            self.record,
            dict(self.answer, option_id="nope"),
            self.root,
        )
        self.assertEqual(bad_option["error_kind"], "invalid_option")
        bad_by = ig.validate_hitl_answer(
            self.record,
            dict(self.answer, answered_by="  "),
            self.root,
        )
        self.assertEqual(bad_by["error_kind"], "invalid_answered_by")
        bad_at = ig.validate_hitl_answer(
            self.record,
            dict(self.answer, answered_at="2026-01-01T01:00:00"),
            self.root,
        )
        self.assertEqual(bad_at["error_kind"], "invalid_answered_at")

    def test_stale_hash_hitl_refused_and_record_unchanged(self) -> None:
        self.write(".planning/evidence.txt", "tampered\n")
        result = ig.validate_hitl_answer(self.record, self.answer, self.root)
        self.assertFalse(result["valid"])
        self.assertEqual(result["error_kind"], "stale_evidence")
        self.assertEqual(result["record"]["status"], "open")

    def test_missing_evidence_file_is_stale(self) -> None:
        (self.root / ".planning" / "evidence.txt").unlink()
        result = ig.validate_hitl_answer(self.record, self.answer, self.root)
        self.assertEqual(result["error_kind"], "stale_evidence")

    def test_already_answered_immutable_and_idempotent_noop(self) -> None:
        answered = ig.validate_hitl_answer(self.record, self.answer, self.root)["record"]
        conflict = ig.validate_hitl_answer(
            answered,
            dict(self.answer, option_id="watch-pr"),
            self.root,
        )
        self.assertFalse(conflict["valid"])
        self.assertEqual(conflict["error_kind"], "already_answered_conflict")
        self.assertEqual(conflict["record"], answered)
        noop = ig.validate_hitl_answer(answered, dict(self.answer), self.root)
        self.assertTrue(noop["valid"])
        self.assertTrue(noop["idempotent_noop"])
        self.assertEqual(noop["record"], answered)

    def test_changed_mind_is_new_superseding_record(self) -> None:
        answered = ig.validate_hitl_answer(self.record, self.answer, self.root)["record"]
        renewed = ig.mint_hitl_record(
            question="Which tool should run?",
            options=[{"id": "ci-ship"}, {"id": "watch-pr"}],
            evidence=[".planning/evidence.txt"],
            source={"kind": "runner-parked", "ref": "run-2"},
            resume_condition="re-dispatch explicit tool",
            on_answer={"action": "explicit-redispatch", "tool_option_field": "id"},
            created_at="2026-01-01T02:00:00Z",
            root=self.root,
            supersedes=answered["id"],
        )
        self.assertEqual(renewed["supersedes"], answered["id"])
        result = ig.validate_hitl_answer(
            renewed,
            dict(self.answer, option_id="watch-pr"),
            self.root,
        )
        self.assertTrue(result["valid"])

    def test_record_schema_missing_field_refused(self) -> None:
        broken = copy.deepcopy(self.record)
        del broken["evidence_digest"]
        result = ig.validate_hitl_record(broken, self.root)
        self.assertFalse(result["valid"])
        self.assertIn("missing_field:evidence_digest", result["errors"])

    def test_forged_record_id_refused_record_and_answer(self) -> None:
        forged = copy.deepcopy(self.record)
        forged["id"] = "0" * 64
        result = ig.validate_hitl_record(forged, self.root)
        self.assertFalse(result["valid"])
        self.assertIn("id_mismatch", result["errors"])
        answer_result = ig.validate_hitl_answer(forged, self.answer, self.root)
        self.assertFalse(answer_result["valid"])
        self.assertIn("id_mismatch", answer_result["errors"])
        self.assertEqual(answer_result["record"]["status"], "open")

    def test_forged_evidence_digest_refused(self) -> None:
        forged = copy.deepcopy(self.record)
        forged["evidence_digest"] = "f" * 64
        result = ig.validate_hitl_record(forged, self.root)
        self.assertFalse(result["valid"])
        self.assertIn("evidence_digest_mismatch", result["errors"])
        answer_result = ig.validate_hitl_answer(forged, self.answer, self.root)
        self.assertFalse(answer_result["valid"])
        self.assertIn("evidence_digest_mismatch", answer_result["errors"])
        self.assertEqual(answer_result["record"]["status"], "open")

    def test_tampered_evidence_entry_refused(self) -> None:
        tampered = copy.deepcopy(self.record)
        tampered["evidence"][0]["sha256"] = "0" * 64
        result = ig.validate_hitl_record(tampered, self.root)
        self.assertFalse(result["valid"])
        self.assertIn("evidence_digest_mismatch", result["errors"])
        self.assertIn("id_mismatch", result["errors"])
        answer_result = ig.validate_hitl_answer(tampered, self.answer, self.root)
        self.assertFalse(answer_result["valid"])
        self.assertIn("evidence_digest_mismatch", answer_result["errors"])
        self.assertEqual(answer_result["record"]["status"], "open")
        self.assertEqual(answer_result["record"], tampered)


class MergeGateTest(unittest.TestCase):
    def test_eligible_with_p4_pending_post_merge_honesty(self) -> None:
        verdict = ig.evaluate_merge_gate(eligible_merge_doc())
        self.assertTrue(verdict["eligible"])
        self.assertEqual(verdict["state"], "eligible")
        self.assertEqual(verdict["muse_score"], 5)
        self.assertEqual(verdict["rubric"]["P4"], "pending_post_merge")
        self.assertEqual(verdict["blockers"], [])
        self.assertEqual(verdict["reruns_used"], {"foundation": 1})

    def test_p4_pass_is_complete_rubric(self) -> None:
        doc = eligible_merge_doc()
        doc["rubric"][3] = {"id": "P4", "status": "pass", "evidence_ref": "merge-ci-run"}
        verdict = ig.evaluate_merge_gate(doc)
        self.assertTrue(verdict["eligible"])
        self.assertEqual(verdict["rubric"]["P4"], "pass")

    def test_sha_change_rescore_refused(self) -> None:
        doc = eligible_merge_doc()
        doc["head_sha"] = OTHER_HEAD
        verdict = ig.evaluate_merge_gate(doc)
        self.assertFalse(verdict["eligible"])
        self.assertEqual(verdict["state"], "refused")
        self.assertIn("muse_sha_mismatch", verdict["blockers"])
        self.assertIn("sha_mismatch:foundation", verdict["blockers"])
        self.assertIn("sha_mismatch:Ultrathink Muse Review", verdict["blockers"])

    def test_skipped_required_check_refused(self) -> None:
        doc = eligible_merge_doc()
        doc["required_checks"][0]["conclusion"] = "skipped"
        verdict = ig.evaluate_merge_gate(doc)
        self.assertFalse(verdict["eligible"])
        self.assertIn("required_check_not_success:foundation", verdict["blockers"])

    def test_failed_and_missing_required_checks_refused(self) -> None:
        doc = eligible_merge_doc()
        doc["required_checks"] = doc["required_checks"][:1]
        verdict = ig.evaluate_merge_gate(doc)
        self.assertIn("missing_required_check:Ultrathink Muse Review", verdict["blockers"])
        doc = eligible_merge_doc()
        doc["required_checks"][1]["conclusion"] = "failure"
        verdict = ig.evaluate_merge_gate(doc)
        self.assertIn("required_check_not_success:Ultrathink Muse Review", verdict["blockers"])

    def test_missing_muse_record_refused(self) -> None:
        doc = eligible_merge_doc()
        del doc["muse"]
        result = ig.evaluate_merge_gate(doc)
        self.assertFalse(result["eligible"])
        self.assertEqual(result["blockers"], ["muse_missing"])

    def test_muse_without_evidence_ref_refused(self) -> None:
        doc = eligible_merge_doc()
        del doc["muse"]["evidence_ref"]
        result = ig.evaluate_merge_gate(doc)
        self.assertFalse(result["eligible"])
        self.assertEqual(result["blockers"], ["muse_evidence_missing"])

    def test_skipped_rubric_status_refused(self) -> None:
        doc = eligible_merge_doc()
        doc["rubric"][2]["status"] = "skipped"
        result = ig.evaluate_merge_gate(doc)
        self.assertFalse(result["eligible"])
        self.assertEqual(result["blockers"], ["rubric_invalid_status:P3"])
        self.assertEqual(result["rubric"]["P3"], "fail")

    def test_duplicate_rubric_point_refused(self) -> None:
        doc = eligible_merge_doc()
        doc["rubric"].insert(0, {"id": "P3", "status": "fail"})
        result = ig.evaluate_merge_gate(doc)
        self.assertFalse(result["eligible"])
        self.assertEqual(result["blockers"], ["duplicate_rubric:P3"])

    def test_duplicate_required_check_refused(self) -> None:
        doc = eligible_merge_doc()
        doc["required_checks"].append(dict(doc["required_checks"][0]))
        result = ig.evaluate_merge_gate(doc)
        self.assertFalse(result["eligible"])
        self.assertEqual(result["blockers"], ["duplicate_required_check:foundation"])

    def test_muse_below_five_refused_no_override(self) -> None:
        doc = eligible_merge_doc()
        doc["muse"]["score"] = 4
        verdict = ig.evaluate_merge_gate(doc)
        self.assertFalse(verdict["eligible"])
        self.assertIn("muse_below_5", verdict["blockers"])
        doc = eligible_merge_doc()
        doc["muse"]["max_score"] = 10
        self.assertIn("muse_below_5", ig.evaluate_merge_gate(doc)["blockers"])

    def test_unarmed_muse_refused(self) -> None:
        doc = eligible_merge_doc()
        doc["muse"]["armed"] = False
        verdict = ig.evaluate_merge_gate(doc)
        self.assertIn("auto_merge_not_armed", verdict["blockers"])
        self.assertFalse(verdict["eligible"])

    def test_waived_gate_scores_below_five(self) -> None:
        doc = eligible_merge_doc()
        doc["rubric"][1]["status"] = "waived"
        verdict = ig.evaluate_merge_gate(doc)
        self.assertFalse(verdict["eligible"])
        self.assertIn("rubric_waived:P2", verdict["blockers"])
        self.assertEqual(verdict["rubric"]["P2"], "fail")

    def test_rubric_fail_missing_and_pending_misuse_refused(self) -> None:
        doc = eligible_merge_doc()
        doc["rubric"][0]["status"] = "fail"
        self.assertIn("rubric_fail:P1", ig.evaluate_merge_gate(doc)["blockers"])
        doc = eligible_merge_doc()
        doc["rubric"] = doc["rubric"][:4]
        self.assertIn("rubric_missing:P5", ig.evaluate_merge_gate(doc)["blockers"])
        doc = eligible_merge_doc()
        doc["rubric"][2]["status"] = "pending_post_merge"
        self.assertIn("rubric_pending_not_allowed:P3", ig.evaluate_merge_gate(doc)["blockers"])
        doc = eligible_merge_doc()
        doc["rubric"][4]["evidence_ref"] = ""
        self.assertIn("rubric_evidence_missing:P5", ig.evaluate_merge_gate(doc)["blockers"])

    def test_intent_watch_never_reaches_eligible(self) -> None:
        doc = eligible_merge_doc()
        doc["intent"] = "watch"
        verdict = ig.evaluate_merge_gate(doc)
        self.assertFalse(verdict["eligible"])
        self.assertIn("intent_not_land", verdict["blockers"])

    def test_flake_rerun_budget_surfaced_not_executed(self) -> None:
        doc = eligible_merge_doc()
        doc["reruns_used"] = {"foundation": 2, "Ultrathink Muse Review": 2}
        verdict = ig.evaluate_merge_gate(doc)
        self.assertTrue(verdict["eligible"])
        self.assertEqual(verdict["reruns_used"]["foundation"], 2)
        doc["reruns_used"] = {"foundation": 3}
        verdict = ig.evaluate_merge_gate(doc)
        self.assertFalse(verdict["eligible"])
        self.assertIn("rerun_budget_exceeded:foundation", verdict["blockers"])

    def test_malformed_inputs_refused_not_raised(self) -> None:
        verdict = ig.evaluate_merge_gate(["not", "a", "doc"])
        self.assertFalse(verdict["eligible"])
        self.assertEqual(verdict["blockers"], ["malformed_input"])
        doc = eligible_merge_doc()
        doc["head_sha"] = "ABC"
        verdict = ig.evaluate_merge_gate(doc)
        self.assertIn("invalid_head_sha", verdict["blockers"])
        self.assertFalse(verdict["eligible"])


class CliTest(TempRepoCase):
    def run_cli(self, *args: str, stdin_text: str | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            input=stdin_text,
            check=False,
        )

    def test_merge_gate_cli_exit_codes(self) -> None:
        good = self.write("merge-good.json", json.dumps(eligible_merge_doc()))
        proc = self.run_cli("merge-gate", str(good))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(json.loads(proc.stdout)["eligible"])

        bad_doc = eligible_merge_doc()
        bad_doc["muse"]["score"] = 3
        bad = self.write("merge-bad.json", json.dumps(bad_doc))
        proc = self.run_cli("merge-gate", str(bad))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("muse_below_5", json.loads(proc.stdout)["blockers"])

        broken = self.write("merge-broken.json", "{not json")
        proc = self.run_cli("merge-gate", str(broken))
        self.assertEqual(proc.returncode, 2, proc.stderr)

    def test_project_cli_on_temp_repo(self) -> None:
        self.write_roadmap("# Roadmap\n\n- [ ] Phase 1: Alpha\n")
        self.write_state("# State\n")
        proc = self.run_cli("project", "--repo", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["mode"], "projection")
        self.assertEqual(doc["entities"][0]["planning_key"], "phase:1")

    def test_hitl_validate_cli_answer_and_stale(self) -> None:
        self.write(".planning/evidence.txt", "evidence-bytes\n")
        record = ig.mint_hitl_record(
            question="Which tool should run?",
            options=[{"id": "ci-ship"}],
            evidence=[".planning/evidence.txt"],
            source={"kind": "runner-parked", "ref": "run-1"},
            resume_condition="re-dispatch",
            on_answer={"action": "explicit-redispatch"},
            created_at="2026-01-01T00:00:00Z",
            root=self.root,
        )
        record_path = self.write("hitl.json", json.dumps(record))
        answer = {
            "option_id": "ci-ship",
            "answered_by": "human-1",
            "answered_at": "2026-01-01T01:00:00Z",
            "note": "",
        }
        answer_path = self.write("answer.json", json.dumps(answer))
        proc = self.run_cli(
            "hitl-validate",
            str(record_path),
            "--repo",
            str(self.root),
            "--answer",
            str(answer_path),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(json.loads(proc.stdout)["valid"])

        self.write(".planning/evidence.txt", "changed\n")
        proc = self.run_cli(
            "hitl-validate",
            str(record_path),
            "--repo",
            str(self.root),
            "--answer",
            str(answer_path),
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["error_kind"], "stale_evidence")


if __name__ == "__main__":
    unittest.main()
