"""v18 composition (v19 phase 81): preflight -> verify -> HITL -> sync -> PR/merge."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from collections.abc import Iterable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "omp-plugin" / "scripts"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"v18c_{name}", SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


av = load("agentic_verify")
hq = load("hitl_queue")
isync = load("issue_sync")
pm = load("pr_merge")
pf = load("preflight")

PHASE = "79-preflight"
MILESTONE = "19"
HEAD = "a" * 40
MUSE = pm.MUSE_CHECK
LAW = "NO FIXES WITHOUT ROOT CAUSE INVESTIGATION FIRST"


def build_workspace(root: Path) -> Path:
    reg = root / "omp-plugin" / "registry"
    reg.mkdir(parents=True, exist_ok=True)
    (reg / "tools.json").write_text(json.dumps({"registry_version": 1, "tools": [{"name": "alpha"}]}), encoding="utf-8")
    (reg / "superpowers.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "enabled": True,
                "pack": "superpowers",
                "precedence": ["p"],
                "excluded": {},
                "skills": {"tdd": {"audience": "worker", "iron_law": LAW, "directives": ["d1"]}},
                "always": [],
                "attach": {},
                "flow": [{"step": "s", "tool": "alpha", "skills": ["tdd"]}],
            }
        ),
        encoding="utf-8",
    )
    skill_dir = root / "superpowers" / "skills" / "tdd"
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: tdd\ndescription: Use when tdd\n---\n" + LAW + "\n", encoding="utf-8"
    )
    playbooks = root / "plugins" / "pstack" / "skills" / "poteto-mode" / "playbooks"
    playbooks.mkdir(parents=True, exist_ok=True)
    (playbooks / "demo.md").write_text("# Demo workbook\n\n1. step\n", encoding="utf-8")
    manifest = {
        "schema_version": 1,
        "max_depth": 2,
        "entries": [
            {
                "id": "alpha",
                "subcommand": "alpha",
                "invocation_point": "post-plan",
                "purpose": "demo entry",
                "precedence": 10,
                "skills": ["superpowers:tdd"],
                "workbook": "plugins/pstack/skills/poteto-mode/playbooks/demo.md",
                "expected_output": ["name", "iron_law"],
                "failure_policy": "fail_run",
                "verification_participating": False,
                "requires": [],
                "chain": [],
            }
        ],
    }
    (reg / "skill-chains.json").write_text(json.dumps(manifest), encoding="utf-8")
    planning = root / ".planning"
    phase_dir = planning / "phases" / PHASE
    phase_dir.mkdir(parents=True, exist_ok=True)
    (planning / "ROADMAP.md").write_text("## Milestone v19\n\n- [x] Phase 79: preflight gate\n", encoding="utf-8")
    (planning / "STATE.md").write_text("# STATE - composition\n", encoding="utf-8")
    (phase_dir / "CONTEXT.md").write_text("# ctx\n", encoding="utf-8")
    (phase_dir / "PLAN.md").write_text("# plan\n", encoding="utf-8")
    return root


class FakeTracker:
    def __init__(self, name: str) -> None:
        self.name = name
        self.records: dict[str, dict[str, Any]] = {}
        self.calls: list[tuple[str, str]] = []
        self.next_id = 0

    def lookup(self, key: str) -> str | None:
        self.calls.append(("lookup", key))
        for rid, rec in self.records.items():
            if rec["key"] == key:
                return rid
        return None

    def create(self, key: str, payload: Mapping[str, Any]) -> str:
        self.calls.append(("create", key))
        self.next_id += 1
        rid = f"{self.name}-{self.next_id}"
        self.records[rid] = {"key": key, "payload": dict(payload), "human_note": "keep-me"}
        return rid

    def update(self, remote_id: str, payload: Mapping[str, Any]) -> None:
        self.calls.append(("update", remote_id))
        self.records[remote_id]["payload"].update(payload)

    def read(self, remote_id: str) -> dict[str, Any]:
        rec = self.records.get(remote_id)
        return dict(rec["payload"]) if rec else {}

    def creates(self) -> int:
        return sum(1 for call in self.calls if call[0] == "create")


class FakePrClient:
    def __init__(self, checks: list[dict[str, Any]], muse: dict[str, Any] | None, hitl: list[dict[str, Any]]) -> None:
        self.pr = {
            "number": 11,
            "head_ref": f"feat/v{MILESTONE}-{PHASE}",
            "head_sha": HEAD,
            "mergeable": True,
            "merge_state_status": "CLEAN",
        }
        self.checks = checks
        self.muse = muse
        self.hitl = hitl
        self.existing: dict[str, Any] | None = None
        self.created = 0
        self.merged_with: tuple[int, str, str] | None = None

    def find_pr(self, head_ref: str) -> dict[str, Any] | None:
        if self.existing and self.existing.get("head_ref") == head_ref:
            return self.existing
        return None

    def create_pr(self, head_ref: str, base: str, title: str, body: str) -> dict[str, Any]:
        self.created += 1
        self.existing = {
            "number": self.pr["number"],
            "head_ref": head_ref,
            "head_sha": HEAD,
            "url": "https://example.invalid/pr/11",
        }
        return self.existing

    def pr_state(self, number: int) -> dict[str, Any]:
        return dict(self.pr)

    def check_runs(self, number: int) -> list[dict[str, Any]]:
        return list(self.checks)

    def muse_review(self, number: int) -> dict[str, Any] | None:
        return self.muse

    def open_hitl(self) -> list[dict[str, Any]]:
        return list(self.hitl)

    def merge(self, number: int, head_sha: str, method: str) -> dict[str, str]:
        self.merged_with = (number, head_sha, method)
        return {"merge_commit": "b" * 40}


class FakeGuard:
    def __init__(self) -> None:
        self.required = ["foundation", MUSE]

    def snapshot(self) -> tuple[str, ...]:
        return tuple(self.required)

    def relax(self, check: str, scope: str) -> tuple[str, ...]:
        saved = tuple(self.required)
        self.required = [c for c in self.required if c != check]
        return saved

    def restore(self, saved: Iterable[str]) -> None:
        self.required = list(saved)


class CompositionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_workspace(self.root)

    def verify_to_complete(self) -> dict[str, Any]:
        claims = [
            {
                "claim_id": "V-01",
                "kind": "checks_pass",
                "statement": "tests pass",
                "verifier_ref": "python -m unittest",
                "verifier_kind": "command",
                "fatal": True,
                "expected": {},
            }
        ]
        self.assertEqual(av.init_phase(self.root, PHASE, MILESTONE, "worker-1", claims)[0], av.EXIT_OK)
        self.assertEqual(av.begin(self.root, PHASE)[0], av.EXIT_OK)
        self.assertEqual(av.enter_verification(self.root, PHASE)[0], av.EXIT_OK)
        code, rec = av.record_evidence(
            self.root, PHASE, "V-01", "fail_deterministic", "verifier-1", "command", logical_ref="logs/v01.txt"
        )
        self.assertEqual(code, av.EXIT_OK)
        self.assertTrue(rec["escalated"])
        pending: dict[str, Any] = av.load_state(self.root, PHASE)["hitl"][0]
        return pending

    def test_full_phase_flow(self) -> None:
        code, preflight = pf.check_root(self.root, skip_gh=True)
        self.assertEqual(code, pf.EXIT_OK, preflight)

        pending = self.verify_to_complete()
        self.assertEqual(pending["scope"], f"phase:{PHASE}")
        question = {
            "scope": pending["scope"],
            "statement": pending["statement"],
            "context": "verification failed deterministically",
            "recommended": "retry",
            "options": [
                {"key": "retry", "label": "Retry", "consequence": "one more attempt"},
                {"key": "accept", "label": "Accept risk", "consequence": "partial"},
            ],
        }
        code, enq = hq.enqueue(self.root, question)
        self.assertEqual(code, hq.EXIT_OK)
        self.assertEqual(hq.pause(self.root, pending["scope"], "verify gate")[0], hq.EXIT_OK)
        code, res = hq.resume(self.root, pending["scope"])
        self.assertEqual((code, res["resumable"]), (hq.EXIT_BLOCKED, False))
        self.assertEqual(hq.answer_question(self.root, enq["key"], "retry")[0], hq.EXIT_OK)
        code, res = hq.resume(self.root, pending["scope"])
        self.assertEqual((code, res["resumable"]), (hq.EXIT_OK, True))
        self.assertEqual(res["point"], "verify gate")

        self.assertEqual(av.resume(self.root, PHASE, note="human: retry", extra_attempts=1)[0], av.EXIT_OK)
        code, pass_payload = av.record_evidence(self.root, PHASE, "V-01", "pass", "verifier-1", "command")
        self.assertEqual(code, av.EXIT_OK)
        rec = pass_payload["evidence"]
        code, gate = av.gate(self.root, PHASE)
        self.assertEqual((code, gate["status"]), (av.EXIT_OK, "complete"))

        linear, notion = FakeTracker("L"), FakeTracker("N")
        items = {
            "milestone": {"key": MILESTONE, "title": "v19"},
            "phases": [{"key": PHASE, "title": "Preflight", "status": "complete"}],
        }
        code, out = isync.sync(self.root, items, linear, notion, sleep=lambda seconds: None)
        self.assertEqual(code, isync.EXIT_OK, out)
        self.assertEqual((linear.creates(), notion.creates()), (2, 2))
        code, out = isync.sync(self.root, items, linear, notion, sleep=lambda seconds: None)
        self.assertEqual((linear.creates(), notion.creates()), (2, 2))
        self.assertEqual(linear.records["L-2"]["payload"]["state"], "complete")
        self.assertEqual(notion.records["N-2"]["human_note"], "keep-me")

        open_hitl = hq.open_questions(hq.queue_state(self.root), scope=pending["scope"])
        self.assertEqual(open_hitl, [])
        checks = [
            {"context": "foundation", "state": "success", "head_sha": HEAD},
            {"context": MUSE, "state": "success", "head_sha": HEAD},
        ]
        muse = {"score": 5, "head_sha": HEAD, "comments_open": 0, "armed": True}
        client = FakePrClient(checks, muse, open_hitl)
        code, opened = pm.ensure_pr(
            self.root, PHASE, pm.load_state(self.root, PHASE), client, milestone_key=MILESTONE, title="t", body="b"
        )
        self.assertEqual(code, pm.EXIT_OK)
        self.assertTrue(opened["created"])
        code, opened = pm.ensure_pr(
            self.root, PHASE, pm.load_state(self.root, PHASE), client, milestone_key=MILESTONE, title="t", body="b"
        )
        self.assertFalse(opened["created"])
        self.assertEqual(client.created, 1)

        decision = pm.evaluate(client.pr, ["foundation", MUSE], checks, muse, None, open_hitl)
        self.assertTrue(decision["eligible"], decision)
        body = pm.render_pr_body(
            {
                "title": "Phase 79",
                "linear_issue": "SPE-1",
                "verification": [{"claim_id": "V-01", "verdict": "pass", "evidence_id": rec["evidence_id"]}],
                "hitl_answers": [{"key": enq["key"], "statement": question["statement"], "option": "retry"}],
                "muse": muse,
                "bypass": None,
            }
        )
        self.assertIn("Fixes SPE-1", body)
        self.assertIn(rec["evidence_id"], body)
        self.assertIn("retry", body)

        # Muse quota 429: required check cancelled and muse missing; a scoped
        # bypass record is required to merge, and the guard must be restored.
        client.checks = [
            {"context": "foundation", "state": "success", "head_sha": HEAD},
            {"context": MUSE, "state": "cancelled", "head_sha": HEAD},
        ]
        client.muse = None
        blocked = pm.evaluate(client.pr, ["foundation", MUSE], client.checks, None, None, open_hitl)
        self.assertFalse(blocked["eligible"])
        bypass = {
            "type": pm.BYPASS_TYPE,
            "check": MUSE,
            "scope": f"branch:{client.pr['head_ref']}",
            "authorised_by": "owner",
            "recorded_at": "2026-12-19T00:00:00+00:00",
            "reason": "Muse quota 429",
        }
        guard = FakeGuard()
        state = pm.load_state(self.root, PHASE)
        code, merged = pm.merge_pr(
            self.root, PHASE, state, client, guard, required_checks=["foundation", MUSE], bypass=bypass
        )
        self.assertEqual(code, pm.EXIT_OK, merged)
        self.assertTrue(merged["bypass_applied"])
        self.assertTrue(merged["restore_ok"])
        self.assertEqual(guard.required, ["foundation", MUSE])
        self.assertEqual(client.merged_with, (11, HEAD, "squash"))
        audit = (self.root / ".gsd" / "_pr" / "audit.jsonl").read_text(encoding="utf-8")
        self.assertIn('"bypass_applied": true', audit)

    def test_blocked_flow_stays_blocked_without_human_answer(self) -> None:
        pending = self.verify_to_complete()
        self.assertEqual(av.gate(self.root, PHASE)[0], av.EXIT_BLOCKED)
        code, res = hq.resume(self.root, pending["scope"])
        self.assertEqual(code, hq.EXIT_FINDINGS)  # no pause recorded yet
        question = {
            "scope": pending["scope"],
            "statement": pending["statement"],
            "context": "verification failed",
            "recommended": "retry",
            "options": [
                {"key": "retry", "label": "Retry", "consequence": "one more attempt"},
                {"key": "accept", "label": "Accept risk", "consequence": "partial"},
            ],
        }
        self.assertEqual(hq.enqueue(self.root, question)[0], hq.EXIT_OK)
        self.assertEqual(hq.pause(self.root, pending["scope"], "gate")[0], hq.EXIT_OK)
        code, res = hq.resume(self.root, pending["scope"])
        self.assertEqual(code, hq.EXIT_BLOCKED)
        self.assertEqual(av.load_state(self.root, PHASE)["status"], "blocked_hitl")


if __name__ == "__main__":
    unittest.main()
