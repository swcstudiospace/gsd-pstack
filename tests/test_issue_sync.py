"""Linear -> Notion issue sync engine (v18): validation, sync, adoption, CLI."""
from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "issue_sync.py"
spec = importlib.util.spec_from_file_location("issue_sync_ut", SCRIPT)
assert spec is not None and spec.loader is not None
isync = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = isync
spec.loader.exec_module(isync)

NOW = "2026-01-01T00:00:00+00:00"


class _FakeClient:
    """In-memory protocol client recording calls and preserving extra fields."""

    prefix = "REM"

    def __init__(self) -> None:
        self.ids: dict[str, str] = {}
        self.records: dict[str, dict[str, Any]] = {}
        self.calls: list[dict[str, Any]] = []
        self.fail_rules: list[dict[str, Any]] = []
        self.next_id = 1

    def script_fail(self, op: str, exc: type[Exception], *, key: str | None = None, times: int | None = 1) -> None:
        self.fail_rules.append(
            {"op": op, "exc": exc, "key": key, "times": times})

    def _check_fail(self, op: str, key: str) -> None:
        for rule in list(self.fail_rules):
            if rule["op"] != op:
                continue
            if rule["key"] is not None and rule["key"] != key:
                continue
            if rule["times"] is not None:
                rule["times"] -= 1
                if rule["times"] <= 0:
                    self.fail_rules.remove(rule)
            raise rule["exc"]("scripted failure")

    def lookup(self, key: str) -> str | None:
        self.calls.append({"op": "lookup", "key": key, "payload": None})
        self._check_fail("lookup", key)
        return self.ids.get(key)

    def create(self, key: str, payload: dict[str, Any]) -> str:
        self.calls.append(
            {"op": "create", "key": key, "payload": copy.deepcopy(payload)})
        self._check_fail("create", key)
        remote_id = f"{self.prefix}-{self.next_id}"
        self.next_id += 1
        self.ids[key] = remote_id
        self.records[remote_id] = copy.deepcopy(payload)
        return remote_id

    def update(self, remote_id: str, payload: dict[str, Any]) -> None:
        self.calls.append(
            {"op": "update", "key": remote_id,
             "payload": copy.deepcopy(payload)})
        self._check_fail("update", remote_id)
        record = self.records.setdefault(remote_id, {})
        record.update(copy.deepcopy(payload))

    def read(self, remote_id: str) -> dict[str, Any]:
        self.calls.append({"op": "read", "key": remote_id, "payload": None})
        self._check_fail("read", remote_id)
        return copy.deepcopy(self.records.get(remote_id, {}))

    def writes(self) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["op"] in ("create", "update")]

    def count(self, op: str) -> int:
        return sum(1 for c in self.calls if c["op"] == op)


class FakeLinear(_FakeClient):
    prefix = "LIN"


class FakeNotion(_FakeClient):
    prefix = "NOT"


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.linear = FakeLinear()
        self.notion = FakeNotion()
        self.sleeps: list[float] = []

    def make_items(self, **over: object) -> dict[str, Any]:
        items: dict[str, Any] = {
            "milestone": {"key": "v18", "title": "V18 milestone"},
            "phases": [
                {"key": "74-verify", "title": "Verify phase",
                 "status": "in_progress", "blocked_reason": None,
                 "pr_ref": "#111", "linear_issue": None},
                {"key": "75-blocked", "title": "Blocked phase",
                 "status": "blocked_hitl", "blocked_reason": "needs human",
                 "pr_ref": None, "linear_issue": None},
            ],
        }
        items.update(over)
        return items

    def run_sync(self, items: dict[str, Any] | None = None, *, root: Path | None = None, linear: _FakeClient | None = None, notion: _FakeClient | None = None,
                 **kw: object) -> tuple[int, dict[str, Any]]:
        result: tuple[int, dict[str, Any]] = isync.sync(
            self.root if root is None else root,
            self.make_items() if items is None else items,
            self.linear if linear is None else linear,
            self.notion if notion is None else notion,
            now=NOW, sleep=self.sleeps.append, **kw)
        return result

    def state_path(self, root: Path | None = None) -> Path:
        base = self.root if root is None else root
        return base / ".gsd" / "_issuesync" / "state.json"


class ValidationTests(Fixture):
    def test_valid_items_have_no_findings(self) -> None:
        self.assertEqual(isync.validate_items(self.make_items()), [])
        items = self.make_items()
        items["phases"][1]["status"] = "verification_failed"
        items["phases"][1]["blocked_reason"] = "gate red"
        self.assertEqual(isync.validate_items(items), [])

    def test_bad_keys_and_path_escapes_name_offending_value(self) -> None:
        items = self.make_items()
        items["milestone"]["key"] = "../escape"
        findings = isync.validate_items(items)
        self.assertTrue(any("../escape" in f for f in findings), findings)

        items = self.make_items()
        items["phases"][0]["key"] = "/abs/path"
        findings = isync.validate_items(items)
        self.assertTrue(any("/abs/path" in f for f in findings), findings)

        items = self.make_items()
        items["phases"][0]["key"] = "../evil"
        findings = isync.validate_items(items)
        self.assertTrue(any("../evil" in f for f in findings), findings)

        items = self.make_items()
        items["phases"][0]["key"] = "Bad Key"
        findings = isync.validate_items(items)
        self.assertTrue(any("Bad Key" in f for f in findings), findings)

    def test_duplicate_phase_key_named(self) -> None:
        items = self.make_items()
        items["phases"].append(dict(items["phases"][0]))
        findings = isync.validate_items(items)
        self.assertTrue(
            any("74-verify" in f and "duplicate" in f for f in findings),
            findings)

    def test_unknown_status_named(self) -> None:
        items = self.make_items()
        items["phases"][0]["status"] = "mystery"
        findings = isync.validate_items(items)
        self.assertTrue(
            any("74-verify" in f and "mystery" in f for f in findings),
            findings)

    def test_blocked_and_verification_failed_require_reason(self) -> None:
        items = self.make_items()
        items["phases"][1]["blocked_reason"] = None
        findings = isync.validate_items(items)
        self.assertTrue(any("75-blocked" in f for f in findings), findings)

        items = self.make_items()
        items["phases"][0]["status"] = "verification_failed"
        items["phases"][0]["blocked_reason"] = ""
        findings = isync.validate_items(items)
        self.assertTrue(any("74-verify" in f for f in findings), findings)

        items = self.make_items()
        items["phases"][0]["status"] = "verification_failed"
        items["phases"][0]["blocked_reason"] = "   "
        findings = isync.validate_items(items)
        self.assertTrue(any("74-verify" in f for f in findings), findings)

    def test_reason_on_in_progress_is_a_finding(self) -> None:
        items = self.make_items()
        items["phases"][0]["blocked_reason"] = "not actually blocked"
        findings = isync.validate_items(items)
        self.assertTrue(
            any("74-verify" in f and "blocked_reason" in f
                for f in findings),
            findings)

    def test_bad_pr_ref_named(self) -> None:
        for bad in ("#abc", "111", "111", "#"):
            items = self.make_items()
            items["phases"][0]["pr_ref"] = bad
            findings = isync.validate_items(items)
            self.assertTrue(
                any("74-verify" in f and str(bad) in f for f in findings),
                (bad, findings))

    def test_invalid_items_write_nothing_and_call_no_client(self) -> None:
        items = self.make_items()
        items["phases"][1]["blocked_reason"] = None
        code, res = self.run_sync(items)
        self.assertEqual(code, isync.EXIT_FINDINGS)
        self.assertEqual(res["status"], "findings")
        self.assertTrue(res["findings"])
        self.assertEqual(self.linear.calls, [])
        self.assertEqual(self.notion.calls, [])
        self.assertFalse(self.state_path().exists())
        code, dry = isync.dry_run(self.root, items)
        self.assertEqual(code, isync.EXIT_FINDINGS)
        self.assertFalse(self.state_path().exists())


class SyncTests(Fixture):
    def test_first_sync_creates_and_maps_all_statuses(self) -> None:
        phases = []
        for index, (raw, mapped) in enumerate(isync.PHASE_STATUS_MAP.items()):
            key = f"p{index:02d}-" + raw.replace("_", "-")
            phases.append({
                "key": key,
                "title": f"Phase {raw}",
                "status": raw,
                "blocked_reason": ("reason" if mapped in
                                   ("blocked", "verification-failed")
                                   else None),
                "pr_ref": "#123" if index == 0 else None,
                "linear_issue": None,
            })
        items = {"milestone": {"key": "v18", "title": "V18 milestone"},
                 "phases": phases}
        code, res = self.run_sync(items)
        self.assertEqual(code, isync.EXIT_OK, res)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["phases"], len(phases))
        self.assertEqual(res["creates"],
                         {"linear": 1 + len(phases),
                          "notion": 1 + len(phases)})
        self.assertEqual(res["updates"], {"linear": 0, "notion": 0})
        self.assertEqual(res["pending"], [])
        self.assertTrue(self.state_path().is_file())

        state = isync.load_state(self.root)
        self.assertEqual(state["schema_version"], isync.SCHEMA_VERSION)
        self.assertEqual(state["milestone"]["correlation_token"],
                         "gsd-poteto:v18")
        self.assertIsNotNone(state["milestone"]["linear_id"])
        self.assertIsNotNone(state["milestone"]["notion_page"])
        self.assertEqual(state["milestone"]["status"], "in-progress")
        for phase in phases:
            record = state["phases"][phase["key"]]
            mapped = isync.PHASE_STATUS_MAP[phase["status"]]
            self.assertEqual(record["correlation_token"],
                             isync.correlation_token("v18", phase["key"]))
            self.assertIsNotNone(record["linear_issue"])
            self.assertIsNotNone(record["notion_page"])
            self.assertEqual(record["status"], mapped)
            self.assertIn(mapped, isync.SYNC_STATUSES)

        for call in self.linear.writes():
            self.assertTrue(
                set(call["payload"]).issubset(isync.LINEAR_MANAGED_FIELDS),
                call)
        for call in self.notion.writes():
            self.assertTrue(
                set(call["payload"]).issubset(isync.NOTION_MANAGED_FIELDS),
                call)

        linear_by_token = {
            c["payload"]["correlation_token"]: c["payload"]
            for c in self.linear.writes() if c["op"] == "create"}
        notion_by_token = {
            c["payload"]["Correlation Token"]: c["payload"]
            for c in self.notion.writes() if c["op"] == "create"}
        milestone_linear = linear_by_token["gsd-poteto:v18"]
        self.assertNotIn("phase_key", milestone_linear)
        self.assertEqual(milestone_linear["state"], "in-progress")
        self.assertEqual(milestone_linear["description"], "V18 milestone")
        milestone_notion = notion_by_token["gsd-poteto:v18"]
        self.assertEqual(milestone_notion["Linear ID"],
                         state["milestone"]["linear_id"])
        for phase in phases:
            token = isync.correlation_token("v18", phase["key"])
            mapped = isync.PHASE_STATUS_MAP[phase["status"]]
            self.assertEqual(linear_by_token[token]["state"], mapped)
            self.assertEqual(linear_by_token[token]["phase_key"],
                             phase["key"])
            self.assertEqual(notion_by_token[token]["Status"], mapped)
            self.assertEqual(
                notion_by_token[token]["Linear ID"],
                self.linear.ids[token])

        entity_order = [e["entity"] for e in res["entities"]]
        self.assertEqual(entity_order[0], "milestone")
        self.assertEqual(entity_order[1:], sorted(p["key"] for p in phases))

    def test_second_sync_zero_creates_and_ids_unchanged(self) -> None:
        code, first = self.run_sync()
        self.assertEqual(code, isync.EXIT_OK, first)
        state1 = isync.load_state(self.root)
        milestone_ids = (state1["milestone"]["linear_id"],
                         state1["milestone"]["notion_page"])
        phase_ids = {
            k: (v["linear_issue"], v["notion_page"])
            for k, v in state1["phases"].items()}
        self.linear.calls.clear()
        self.notion.calls.clear()

        code, res = self.run_sync()
        self.assertEqual(code, isync.EXIT_OK, res)
        self.assertEqual(res["creates"], {"linear": 0, "notion": 0})
        self.assertEqual(res["pending"], [])
        self.assertEqual(res["status"], "ok")
        self.assertEqual(self.linear.count("create"), 0)
        self.assertEqual(self.notion.count("create"), 0)
        self.assertGreater(self.linear.count("update"), 0)
        self.assertGreater(self.notion.count("update"), 0)

        state2 = isync.load_state(self.root)
        self.assertEqual(
            (state2["milestone"]["linear_id"],
             state2["milestone"]["notion_page"]),
            milestone_ids)
        self.assertEqual(
            {k: (v["linear_issue"], v["notion_page"])
             for k, v in state2["phases"].items()},
            phase_ids)

    def test_adoption_after_state_loss_uses_lookups_not_creates(self) -> None:
        code, _ = self.run_sync()
        self.assertEqual(code, isync.EXIT_OK)
        state1 = isync.load_state(self.root)
        milestone_ids = (state1["milestone"]["linear_id"],
                         state1["milestone"]["notion_page"])
        phase_ids = {
            k: (v["linear_issue"], v["notion_page"])
            for k, v in state1["phases"].items()}
        self.linear.calls.clear()
        self.notion.calls.clear()
        self.assertEqual(self.state_path().exists(), True)
        self.state_path().unlink()

        code, res = self.run_sync()
        self.assertEqual(code, isync.EXIT_OK, res)
        self.assertEqual(res["creates"], {"linear": 0, "notion": 0})
        self.assertGreater(self.linear.count("lookup"), 0)
        self.assertGreater(self.notion.count("lookup"), 0)
        state2 = isync.load_state(self.root)
        self.assertEqual(
            (state2["milestone"]["linear_id"],
             state2["milestone"]["notion_page"]),
            milestone_ids)
        self.assertEqual(
            {k: (v["linear_issue"], v["notion_page"])
             for k, v in state2["phases"].items()},
            phase_ids)

    def test_transient_rate_limit_retries_with_increasing_backoff(self) -> None:
        self.linear.script_fail(
            "create", isync.RateLimited, key="gsd-poteto:v18", times=2)
        code, res = self.run_sync()
        self.assertEqual(code, isync.EXIT_OK, res)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["pending"], [])
        self.assertEqual(res["creates"], {"linear": 3, "notion": 3})
        self.assertEqual(self.sleeps, [0.5, 1.0])
        state = isync.load_state(self.root)
        self.assertIsNotNone(state["milestone"]["linear_id"])

    def test_exhausted_rate_limit_queues_pending_and_syncs_rest(self) -> None:
        self.linear.script_fail(
            "create", isync.RateLimited,
            key="gsd-poteto:v18:74-verify", times=None)
        code, res = self.run_sync()
        self.assertEqual(code, isync.EXIT_DEGRADED, res)
        self.assertEqual(res["status"], "degraded")
        self.assertEqual(len(res["pending"]), 1)
        entry = res["pending"][0]
        self.assertEqual(entry["target"], "linear")
        self.assertEqual(entry["entity"], "74-verify")
        self.assertEqual(entry["op"], "create")
        self.assertEqual(entry["key"], "gsd-poteto:v18:74-verify")
        self.assertEqual(entry["reason"], "rate_limited")
        self.assertEqual(entry["recorded_at"], NOW)
        self.assertTrue(
            set(entry["payload"]).issubset(isync.LINEAR_MANAGED_FIELDS))
        self.assertEqual(self.sleeps, [0.5, 1.0])

        state = isync.load_state(self.root)
        self.assertIsNotNone(state["milestone"]["linear_id"])
        self.assertIsNotNone(state["phases"]["75-blocked"]["linear_issue"])
        self.assertIsNone(state["phases"]["74-verify"]["linear_issue"])
        self.assertIsNone(state["phases"]["74-verify"]["notion_page"])
        self.assertEqual(res["creates"], {"linear": 2, "notion": 2})
        self.assertEqual(self.notion.count("create"), 2)

    def test_unavailable_notion_queues_pending_and_mirror_divergence(self) -> None:
        self.notion.script_fail(
            "create", isync.Unavailable, key="LIN-1", times=None)
        code, res = self.run_sync()
        self.assertEqual(code, isync.EXIT_DEGRADED, res)
        self.assertEqual(res["status"], "degraded")
        self.assertEqual(len(res["pending"]), 1)
        entry = res["pending"][0]
        self.assertEqual(entry["target"], "notion")
        self.assertEqual(entry["entity"], "milestone")
        self.assertEqual(entry["op"], "create")
        self.assertEqual(entry["key"], "LIN-1")
        self.assertEqual(entry["reason"], "unavailable")
        self.assertTrue(
            set(entry["payload"]).issubset(isync.NOTION_MANAGED_FIELDS))

        found = [d for d in res["divergences"]
                 if d["entity"] == "milestone" and d["field"] == "mirror"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["notion"], "unavailable")
        self.assertEqual(found[0]["linear"], "in-progress")
        self.assertEqual(found[0]["resolved_at"], NOW)

        state = isync.load_state(self.root)
        self.assertEqual(state["milestone"]["linear_id"], "LIN-1")
        self.assertIsNone(state["milestone"]["notion_page"])
        self.assertIsNotNone(state["phases"]["74-verify"]["notion_page"])
        self.assertEqual(res["creates"], {"linear": 3, "notion": 2})

    def test_human_authored_fields_preserved_and_never_sent(self) -> None:
        code, _ = self.run_sync()
        self.assertEqual(code, isync.EXIT_OK)
        state = isync.load_state(self.root)
        lid = state["phases"]["74-verify"]["linear_issue"]
        pid = state["phases"]["74-verify"]["notion_page"]
        linear_human = {"body": "keep me", "human_note": "do not touch",
                        "comments": ["c1", {"t": "c2"}]}
        notion_human = {"body": "n-body", "human_note": "n-note",
                        "comments": [{"id": 1, "text": "hi"}]}
        self.linear.records[lid].update(copy.deepcopy(linear_human))
        self.notion.records[pid].update(copy.deepcopy(notion_human))
        self.linear.calls.clear()
        self.notion.calls.clear()

        code, res = self.run_sync()
        self.assertEqual(code, isync.EXIT_OK, res)
        for field, value in linear_human.items():
            self.assertEqual(self.linear.records[lid][field], value)
        for field, value in notion_human.items():
            self.assertEqual(self.notion.records[pid][field], value)

        for call in self.linear.writes():
            self.assertTrue(
                set(call["payload"]).issubset(isync.LINEAR_MANAGED_FIELDS))
            self.assertNotIn("human_note", call["payload"])
        for call in self.notion.writes():
            self.assertTrue(
                set(call["payload"]).issubset(isync.NOTION_MANAGED_FIELDS))
            self.assertNotIn("human_note", call["payload"])

    def test_notion_status_conflict_is_logged_and_overwritten(self) -> None:
        code, _ = self.run_sync()
        self.assertEqual(code, isync.EXIT_OK)
        state = isync.load_state(self.root)
        pid = state["phases"]["74-verify"]["notion_page"]
        self.notion.records[pid]["Status"] = "complete"
        self.notion.calls.clear()

        code, res = self.run_sync()
        self.assertEqual(code, isync.EXIT_OK, res)
        found = [d for d in res["divergences"]
                 if d["entity"] == "74-verify" and d["field"] == "Status"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["notion"], "complete")
        self.assertEqual(found[0]["linear"], "in-progress")
        self.assertEqual(found[0]["resolved_at"], NOW)
        self.assertEqual(self.notion.records[pid]["Status"], "in-progress")
        update_calls = [
            c for c in self.notion.calls
            if c["op"] == "update" and c["key"] == pid]
        self.assertEqual(len(update_calls), 1)
        self.assertEqual(update_calls[0]["payload"]["Status"], "in-progress")
        state = isync.load_state(self.root)
        self.assertTrue(any(d["field"] == "Status"
                            for d in state["divergences"]))

    def test_blocked_and_verification_failed_carry_blocked_reason(self) -> None:
        items = self.make_items()
        items["phases"][0]["status"] = "verification_failed"
        items["phases"][0]["blocked_reason"] = "gate red"
        code, res = self.run_sync(items)
        self.assertEqual(code, isync.EXIT_OK, res)
        linear_payloads = {
            c["payload"]["correlation_token"]: c["payload"]
            for c in self.linear.writes() if c["op"] == "create"}
        notion_payloads = {
            c["payload"]["Correlation Token"]: c["payload"]
            for c in self.notion.writes() if c["op"] == "create"}
        expected = {"74-verify": ("verification-failed", "gate red"),
                    "75-blocked": ("blocked", "needs human")}
        state = isync.load_state(self.root)
        for key, (mapped, reason) in expected.items():
            token = isync.correlation_token("v18", key)
            self.assertEqual(linear_payloads[token]["state"], mapped)
            self.assertEqual(linear_payloads[token]["blocked_reason"], reason)
            self.assertEqual(notion_payloads[token]["Status"], mapped)
            self.assertEqual(notion_payloads[token]["Blocked Reason"], reason)
            self.assertEqual(state["phases"][key]["status"], mapped)
            self.assertEqual(state["phases"][key]["blocked_reason"], reason)

    def test_pr_ref_projects_to_linear_and_notion(self) -> None:
        code, res = self.run_sync()
        self.assertEqual(code, isync.EXIT_OK, res)
        linear_payloads = {
            c["payload"]["correlation_token"]: c["payload"]
            for c in self.linear.writes() if c["op"] == "create"}
        notion_payloads = {
            c["payload"]["Correlation Token"]: c["payload"]
            for c in self.notion.writes() if c["op"] == "create"}
        token = isync.correlation_token("v18", "74-verify")
        self.assertEqual(linear_payloads[token]["pr_ref"], "#111")
        self.assertEqual(notion_payloads[token]["PR URL"], "#111")
        other = isync.correlation_token("v18", "75-blocked")
        self.assertNotIn("pr_ref", linear_payloads[other])
        self.assertEqual(notion_payloads[other]["PR URL"], "")
        state = isync.load_state(self.root)
        self.assertEqual(state["phases"]["74-verify"]["pr_ref"], "#111")

    def test_pending_cleared_once_retry_succeeds(self) -> None:
        self.linear.script_fail(
            "create", isync.RateLimited,
            key="gsd-poteto:v18:74-verify", times=1)
        code, res = self.run_sync(max_tries=1)
        self.assertEqual(code, isync.EXIT_DEGRADED, res)
        self.assertEqual(self.sleeps, [])
        code, res = self.run_sync()
        self.assertEqual(code, isync.EXIT_OK, res)
        self.assertEqual(res["pending"], [])
        self.assertEqual(res["status"], "ok")


    def test_no_notion_mirror_when_linear_update_fails(self) -> None:
        items: dict[str, Any] = {"milestone": {"key": "v18", "title": "V18 milestone"},
                 "phases": [{"key": "74-verify", "title": "Verify phase",
                             "status": "in_progress", "blocked_reason": None,
                             "pr_ref": None, "linear_issue": None}]}
        code, _ = self.run_sync(items)
        self.assertEqual(code, isync.EXIT_OK)
        writes_before = len(self.notion.writes())
        items["phases"][0]["status"] = "complete"
        self.linear.script_fail("update", isync.RateLimited, times=None)
        code, res = self.run_sync(items)
        self.assertEqual(code, isync.EXIT_DEGRADED)
        self.assertEqual(len(self.notion.writes()), writes_before)
        self.assertTrue(any(p["target"] == "linear" for p in res["pending"]))

    def test_state_is_saved_per_entity_on_a_mid_run_crash(self) -> None:
        class BoomOnKey(FakeLinear):
            def create(self, key: str, payload: dict[str, Any]) -> str:
                if "75-boom" in key:
                    raise RuntimeError("boom")
                return super().create(key, payload)

        items = {"milestone": {"key": "v18", "title": "V18 milestone"},
                 "phases": [
                     {"key": "74-verify", "title": "Verify phase",
                      "status": "in_progress", "blocked_reason": None,
                      "pr_ref": None, "linear_issue": None},
                     {"key": "75-boom", "title": "Boom phase",
                      "status": "in_progress", "blocked_reason": None,
                      "pr_ref": None, "linear_issue": None}]}
        with self.assertRaises(RuntimeError):
            self.run_sync(items, linear=BoomOnKey())
        state = isync.load_state(self.root)
        self.assertIsNotNone(state["phases"]["74-verify"]["linear_issue"])
        self.assertNotIn("75-boom", state["phases"])

CLIENT_SOURCE = '''\
class Linear:
    def __init__(self):
        self.ids = {}
        self.next_id = 1
    def lookup(self, key):
        return self.ids.get(key)
    def create(self, key, payload):
        remote_id = f"LIN-{self.next_id}"
        self.next_id += 1
        self.ids[key] = remote_id
        return remote_id
    def update(self, remote_id, payload):
        return None
    def read(self, remote_id):
        return {}

class Notion:
    def __init__(self):
        self.ids = {}
        self.next_id = 1
    def lookup(self, key):
        return self.ids.get(key)
    def create(self, key, payload):
        remote_id = f"NOT-{self.next_id}"
        self.next_id += 1
        self.ids[key] = remote_id
        return remote_id
    def update(self, remote_id, payload):
        return None
    def read(self, remote_id):
        return {}

def make_clients(root):
    return Linear(), Notion()
'''


class CliTests(Fixture):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True)

    def write_items(self, items: object) -> Path:
        path = self.root / "items.json"
        path.write_text(json.dumps(items), encoding="utf-8")
        return path

    def write_client(self) -> Path:
        path = self.root / "clients.py"
        path.write_text(CLIENT_SOURCE, encoding="utf-8")
        return path

    def test_sync_dry_run_json_exit_zero_and_no_writes(self) -> None:
        items_file = self.write_items(self.make_items())
        proc = self.run_cli(
            "sync", "--items", str(items_file), "--root", str(self.root),
            "--dry-run", "--client", str(self.root / "missing.py"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(len(out["entities"]), 3)
        self.assertEqual(out["entities"][0]["entity"], "milestone")
        self.assertEqual(out["entities"][0]["correlation_token"],
                         "gsd-poteto:v18")
        self.assertTrue(
            set(out["entities"][0]["payload_linear"])
            .issubset(isync.LINEAR_MANAGED_FIELDS))
        self.assertFalse(self.state_path().exists())

        bad = self.make_items()
        bad["phases"][1]["blocked_reason"] = None
        bad_file = self.write_items(bad)
        proc = self.run_cli(
            "sync", "--items", str(bad_file), "--root", str(self.root),
            "--dry-run")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["status"], "findings")

    def test_live_sync_with_client_then_status(self) -> None:
        items_file = self.write_items(self.make_items())
        client_file = self.write_client()
        proc = self.run_cli(
            "sync", "--items", str(items_file), "--root", str(self.root),
            "--client", str(client_file), "--now", NOW)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["creates"], {"linear": 3, "notion": 3})
        self.assertTrue(self.state_path().is_file())

        proc = self.run_cli("status", "--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        summary = json.loads(proc.stdout)
        self.assertEqual(summary["status"], "ok")
        self.assertEqual(summary["milestone"]["linear_id"], "LIN-1")
        self.assertEqual(
            set(summary["phases"].keys()),
            {"74-verify", "75-blocked"})
        for record in summary["phases"].values():
            self.assertIsNotNone(record["linear_issue"])
            self.assertIsNotNone(record["notion_page"])
        self.assertEqual(summary["pending"], 0)
        self.assertEqual(summary["divergences"], 0)

    def test_status_on_missing_state_is_ok(self) -> None:
        proc = self.run_cli("status", "--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        summary = json.loads(proc.stdout)
        self.assertEqual(summary["status"], "ok")
        self.assertIsNone(summary["milestone"]["linear_id"])
        self.assertEqual(summary["phases"], {})
        self.assertEqual(summary["pending"], 0)
        self.assertEqual(summary["divergences"], 0)

    def test_self_test_exits_zero(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("ok", proc.stdout)

    def test_usage_errors_exit_two(self) -> None:
        proc = self.run_cli("sync", "--root", str(self.root))
        self.assertEqual(proc.returncode, 2)
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 2)


class AllowlistTests(unittest.TestCase):
    def test_unknown_managed_field_is_rejected_with_its_name(self) -> None:
        with self.assertRaises(isync.SyncError) as ctx:
            isync.validate_managed({"title": "x", "human_note": "keep"},
                                   isync.LINEAR_MANAGED_FIELDS, entity="phase 74")
        self.assertIn("human_note", str(ctx.exception))
        self.assertIn("phase 74", str(ctx.exception))
        with self.assertRaises(isync.SyncError):
            isync.validate_managed({"title": "x", "comments": "keep"},
                                   isync.NOTION_MANAGED_FIELDS)
        isync.validate_managed({"title": "x"}, isync.LINEAR_MANAGED_FIELDS)


if __name__ == "__main__":
    unittest.main()
