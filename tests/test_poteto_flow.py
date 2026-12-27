"""v20 phase 85: /gsd-poteto single-entrypoint phase flow."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager, redirect_stdout
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import TYPE_CHECKING, Any, Protocol, cast
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "omp-plugin" / "scripts"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"pf_{name}", SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import agentic_verify as av
    import core_contract as cc
    import hitl_queue as hq
    import poteto_flow as fl
    import pr_merge as pm
else:
    fl = load("poteto_flow")
    av = load("agentic_verify")
    hq = load("hitl_queue")
    isync = load("issue_sync")
    pm = load("pr_merge")
    cc = load("core_contract")

PHASE = "83-contract-spine"
MILESTONE = "20"
HEAD = "a" * 40
MUSE = pm.MUSE_CHECK
WB = "plugins/pstack/skills/poteto-mode/playbooks/x.md"

CLAIMS: list[dict[str, Any]] = [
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


def chain_entry(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "alpha",
        "subcommand": "alpha",
        "invocation_point": "post-plan",
        "purpose": "demo",
        "precedence": 10,
        "skills": ["superpowers:tdd"],
        "workbook": WB,
        "expected_output": ["name", "iron_law"],
        "failure_policy": "fail_run",
        "verification_participating": False,
        "requires": ["goal"],
        "chain": [],
    }
    base.update(over)
    return base


def build_workspace(
    root: Path,
    *,
    entries: list[dict[str, Any]] | None = None,
    roadmap: str | None = None,
    workbook_text: str = "# Workbook\n\n1. step\n",
) -> Path:
    reg = root / "omp-plugin" / "registry"
    reg.mkdir(parents=True, exist_ok=True)
    (reg / "tools.json").write_text(json.dumps({"tools": [{"name": "alpha"}, {"name": "beta"}]}), encoding="utf-8")
    (reg / "superpowers.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "enabled": True,
                "pack": "superpowers",
                "precedence": ["p"],
                "excluded": {},
                "skills": {"tdd": {"audience": "worker", "iron_law": "LAW", "directives": ["d"]}},
                "always": [],
                "attach": {},
                "flow": [{"step": "s", "tool": "alpha", "skills": ["tdd"]}],
            }
        ),
        encoding="utf-8",
    )
    skill = root / "superpowers" / "skills" / "tdd"
    skill.mkdir(parents=True, exist_ok=True)
    (skill / "SKILL.md").write_text("---\nname: tdd\ndescription: Use when testing\n---\nLAW\n", encoding="utf-8")
    pb = root / "plugins/pstack/skills/poteto-mode/playbooks"
    pb.mkdir(parents=True, exist_ok=True)
    (pb / "x.md").write_text(workbook_text, encoding="utf-8")
    manifest = {"schema_version": 1, "max_depth": 2, "entries": entries if entries is not None else []}
    (reg / "skill-chains.json").write_text(json.dumps(manifest), encoding="utf-8")
    planning = root / ".planning"
    planning.mkdir(parents=True, exist_ok=True)
    (planning / "ROADMAP.md").write_text(
        roadmap or "# Roadmap\n\n## Milestone v20\n\n- [ ] Phase 83: contract spine\n- [x] Phase 82: done\n",
        encoding="utf-8",
    )
    (planning / "STATE.md").write_text("# STATE - v20\n", encoding="utf-8")
    phase_dir = planning / "phases" / PHASE
    phase_dir.mkdir(parents=True, exist_ok=True)
    (phase_dir / "CONTEXT.md").write_text("# ctx\n", encoding="utf-8")
    (phase_dir / "PLAN.md").write_text("# plan\n", encoding="utf-8")
    return root


class FakeTracker:
    def __init__(self, name: str) -> None:
        self.name = name
        self.records: dict[str, dict[str, Any]] = {}
        self.calls: list[tuple[str, str]] = []
        self.next_id = 0
        self.fail: BaseException | None = None

    def lookup(self, key: str) -> str | None:
        self.calls.append(("lookup", key))
        if self.fail:
            raise self.fail
        for rid, rec in self.records.items():
            if rec["key"] == key:
                return rid
        return None

    def create(self, key: str, payload: dict[str, Any]) -> str:
        self.calls.append(("create", key))
        if self.fail:
            raise self.fail
        self.next_id += 1
        rid = f"{self.name}-{self.next_id}"
        self.records[rid] = {"key": key, "payload": dict(payload), "human_note": "keep-me"}
        return rid

    def update(self, remote_id: str, payload: dict[str, Any]) -> None:
        self.calls.append(("update", remote_id))
        if self.fail:
            raise self.fail
        self.records[remote_id]["payload"].update(payload)

    def read(self, remote_id: str) -> dict[str, Any]:
        rec = self.records.get(remote_id)
        return dict(rec["payload"]) if rec else {}

    def creates(self) -> int:
        return sum(1 for call in self.calls if call[0] == "create")


class FakePrClient:
    def __init__(
        self,
        checks: list[dict[str, Any]] | None = None,
        muse: dict[str, Any] | None = None,
        hitl: list[dict[str, Any]] | None = None,
    ) -> None:
        self.pr = {
            "number": 11,
            "head_ref": f"feat/{MILESTONE}-{PHASE}",
            "head_sha": HEAD,
            "mergeable": True,
            "merge_state_status": "CLEAN",
            "url": "https://example.invalid/pr/11",
        }
        self.checks = (
            checks if checks is not None else [{"context": "foundation", "state": "success", "head_sha": HEAD}]
        )
        self.muse = muse if muse is not None else {"score": 5, "head_sha": HEAD, "comments_open": 0, "armed": True}
        self.hitl = hitl if hitl is not None else []
        self.existing: dict[str, Any] | None = None
        self.created = 0
        self.merged_with: tuple[int, str, str] | None = None
        self.merge_calls = 0
        self.fail_create = False

    def find_pr(self, head_ref: str) -> dict[str, Any] | None:
        if self.existing and self.existing.get("head_ref") == head_ref:
            return self.existing
        return None

    def create_pr(self, head_ref: str, base: str, title: str, body: str) -> dict[str, Any]:
        if self.fail_create:
            raise RuntimeError("crash during create_pr")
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

    def muse_review(self, number: int) -> dict[str, Any]:
        return self.muse

    def open_hitl(self) -> list[dict[str, Any]]:
        return list(self.hitl)

    def merge(self, number: int, head_sha: str, method: str) -> dict[str, str]:
        self.merge_calls += 1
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


class Work(Protocol):
    calls: dict[str, int]

    def __call__(self, phase: dict[str, Any]) -> tuple[int, dict[str, Any]]: ...


def make_work(root: Path, *, mode: str = "pass") -> Work:
    """Work callable that drives the agentic_verify state for the phase."""
    calls = {"n": 0}

    def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        calls["n"] += 1
        key = phase["phase_key"]
        state = av.load_state(root, key)
        if state is None:
            av.init_phase(root, key, MILESTONE, "worker-1", CLAIMS)
            av.begin(root, key)
            av.enter_verification(root, key)
        if mode == "fail_once" and calls["n"] == 1:
            av.record_evidence(
                root, key, "V-01", "fail_deterministic", "verifier-1", "command", logical_ref="logs/v01.txt"
            )
        else:
            av.record_evidence(root, key, "V-01", "pass", "verifier-1", "command", logical_ref="logs/v01.txt")
        return 0, {"status": "ok"}

    typed = cast(Work, work)
    typed.calls = calls
    return typed


class FlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_workspace(self.root)

    def run_flow(self, **over: Any) -> tuple[int, dict[str, Any]]:
        kwargs: dict[str, Any] = {
            "goal": "g",
            "milestone_key": MILESTONE,
            "skip_gh": True,
            "sleep": lambda seconds: None,
        }
        kwargs.update(over)
        return fl.run(self.root, **kwargs)

    def test_happy_path_runs_every_step_and_completes(self) -> None:
        linear, notion = FakeTracker("L"), FakeTracker("N")
        client, guard = FakePrClient(), FakeGuard()
        code, report = self.run_flow(
            work=make_work(self.root),
            linear=linear,
            notion=notion,
            pr_client=client,
            guard=guard,
            required_checks=["foundation"],
        )
        self.assertEqual(code, 0, report)
        self.assertEqual(report["status"], "ok")
        phase = report["phases"][0]
        self.assertEqual(phase["status"], "complete")
        steps = [step["step"] for step in phase["steps"]]
        self.assertIn("verify", steps)
        self.assertIn("sync", steps)
        self.assertIn("pr", steps)
        self.assertIn("merge", steps)
        self.assertEqual((linear.creates(), notion.creates()), (2, 2))
        self.assertEqual(client.created, 1)
        self.assertEqual(client.merge_calls, 1)
        state = fl.load_state(self.root)
        record = state["phases"][PHASE]
        self.assertEqual(record["status"], "complete")
        self.assertEqual(record["worker"]["exit_code"], 0)
        self.assertEqual(record["points"]["pre-discuss"]["status"], "not_attached")

    def test_second_run_is_idempotent_and_skips_completed_phase(self) -> None:
        linear, notion = FakeTracker("L"), FakeTracker("N")
        client, guard = FakePrClient(), FakeGuard()
        kwargs = {
            "work": make_work(self.root),
            "linear": linear,
            "notion": notion,
            "pr_client": client,
            "guard": guard,
            "required_checks": ["foundation"],
        }
        self.assertEqual(self.run_flow(**kwargs)[0], 0)
        code, report = self.run_flow(**kwargs)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["phases"][0]["status"], "complete")
        self.assertIn({"step": "resume", "status": "already_complete"}, report["phases"][0]["steps"])
        self.assertEqual((linear.creates(), notion.creates()), (2, 2))
        self.assertEqual(client.created, 1)
        self.assertEqual(client.merge_calls, 1)

    def test_no_outstanding_phase_is_a_clean_noop(self) -> None:
        build_workspace(self.root, roadmap="# Roadmap\n\n- [x] Phase 82: done\n")
        code, report = self.run_flow(work=make_work(self.root))
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "noop")
        self.assertEqual(report["phases"], [])
        self.assertFalse((self.root / ".gsd" / "_flow" / "run.json").exists())

    def test_preflight_failure_stops_before_any_mutation(self) -> None:
        (self.root / ".planning" / "STATE.md").unlink()
        code, report = self.run_flow(work=make_work(self.root))
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "findings")
        self.assertFalse(report["preflight"]["ok"])
        self.assertEqual(report["phases"], [])
        self.assertFalse((self.root / ".gsd" / "_flow" / "run.json").exists())

    def test_unverified_phase_is_never_complete(self) -> None:
        code, report = self.run_flow(work=lambda phase: (0, {"status": "ok"}))
        self.assertEqual(code, 5)
        self.assertEqual(report["phases"][0]["status"], "verification_failed")
        self.assertIn("no verification claims", report["phases"][0]["blocked_reason"])
        self.assertEqual(fl.load_state(self.root)["phases"][PHASE]["status"], "verification_failed")

    def test_blocked_phase_pauses_then_resumes_after_answer(self) -> None:
        work = make_work(self.root, mode="fail_once")
        code, report = self.run_flow(work=work)
        self.assertEqual(code, 3, report)
        phase = report["phases"][0]
        self.assertEqual(phase["status"], "blocked_hitl")
        state_hq = hq.queue_state(self.root)
        self.assertEqual(len(state_hq["questions"]), 1)
        key = next(iter(state_hq["questions"]))
        self.assertEqual(hq.answer_question(self.root, key, "retry")[0], hq.EXIT_OK)
        code, report = self.run_flow(work=work)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["phases"][0]["status"], "complete")
        record = fl.load_state(self.root)["phases"][PHASE]
        self.assertEqual(record["status"], "complete")
        self.assertTrue(record.get("hitl_answers"))

    def test_blocked_phase_stays_blocked_without_answer(self) -> None:
        work = make_work(self.root, mode="fail_once")
        self.assertEqual(self.run_flow(work=work)[0], 3)
        code, report = self.run_flow(work=work)
        self.assertEqual(code, 3)
        self.assertEqual(report["phases"][0]["status"], "blocked_hitl")
        self.assertEqual(len(hq.queue_state(self.root)["questions"]), 1)

    def test_attachments_run_around_the_worker(self) -> None:
        build_workspace(self.root, entries=[chain_entry()])
        work = make_work(self.root)
        code, report = self.run_flow(work=work)
        self.assertEqual(code, 0, report)
        self.assertEqual(work.calls["n"], 1)
        steps = {step["step"]: step for step in report["phases"][0]["steps"]}
        self.assertEqual(steps["post-plan"]["status"], "ok")
        invocations = [step["step"] for step in report["phases"][0]["steps"]]
        self.assertLess(invocations.index("pre-discuss"), invocations.index("worker"))
        self.assertGreater(invocations.index("post-plan"), invocations.index("worker"))
        record = fl.load_state(self.root)["phases"][PHASE]
        att = record["points"]["post-plan"]["attachments"][0]
        self.assertEqual(att["status"], "invoked")
        self.assertEqual(att["skills"], ["tdd"])

    def test_verification_participating_attachment_failure_blocks_phase(self) -> None:
        build_workspace(self.root, entries=[chain_entry(verification_participating=True)], workbook_text="")
        code, report = self.run_flow(work=make_work(self.root))
        self.assertEqual(code, 5, report)
        self.assertEqual(report["phases"][0]["status"], "verification_failed")

    def test_cycle_in_manifest_is_findings_with_path(self) -> None:
        build_workspace(self.root, entries=[chain_entry(chain=["alpha"])])
        code, report = self.run_flow(work=make_work(self.root))
        self.assertEqual(code, 1, report)
        self.assertFalse(report["preflight"]["ok"])
        self.assertTrue(
            any("cycle" in finding and "alpha -> alpha" in finding for finding in report["preflight"]["findings"]),
            report["preflight"]["findings"],
        )
        self.assertEqual(report["phases"], [])

    def test_merge_refused_records_blockers(self) -> None:
        client = FakePrClient(checks=[{"context": "foundation", "state": "failure", "head_sha": HEAD}])
        guard = FakeGuard()
        code, report = self.run_flow(
            work=make_work(self.root), pr_client=client, guard=guard, required_checks=["foundation"]
        )
        self.assertEqual(code, 1, report)
        record = fl.load_state(self.root)["phases"][PHASE]
        self.assertEqual(record["merge"]["exit_code"], 1)
        self.assertTrue(report["phases"][0].get("merge_blockers"))

    def test_pending_merge_retries_on_next_run(self) -> None:
        client = FakePrClient(checks=[{"context": "foundation", "state": "failure", "head_sha": HEAD}])
        guard = FakeGuard()
        kwargs = {"work": make_work(self.root), "pr_client": client, "guard": guard, "required_checks": ["foundation"]}
        self.assertEqual(self.run_flow(**kwargs)[0], 1)
        client.checks = [{"context": "foundation", "state": "success", "head_sha": HEAD}]
        code, report = self.run_flow(**kwargs)
        self.assertEqual(code, 0, report)
        self.assertEqual(record_merge_status(self.root), 0)
        self.assertEqual(client.created, 1)

    def test_from_and_to_filters(self) -> None:
        build_workspace(
            self.root,
            roadmap=("# Roadmap\n\n- [ ] Phase 83: contract spine\n- [ ] Phase 84: phase loop\n- [ ] Phase 85: flow\n"),
        )
        code, report = self.run_flow(pr_client=None, work=None, from_phase=84, to_phase=84)
        # no worker for phase 84 -> held with a work order; only phase 84 was run
        self.assertEqual(code, 3)
        self.assertEqual([item["number"] for item in report["phases"]], [84])

    def test_from_greater_than_to_is_flow_error(self) -> None:
        with self.assertRaises(fl.FlowError):
            self.run_flow(from_phase=85, to_phase=83)

    def test_corrupt_state_is_a_flow_error(self) -> None:
        path = self.root / ".gsd" / "_flow" / "run.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(fl.FlowError):
            self.run_flow(work=make_work(self.root))


def record_merge_status(root: Path) -> int:
    code: int = fl.load_state(root)["phases"][PHASE]["merge"]["exit_code"]
    return code


class WorkerFailureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_workspace(self.root)

    def run_flow(self, work: Callable[[dict[str, Any]], tuple[int, dict[str, Any]]]) -> tuple[int, dict[str, Any]]:
        return fl.run(self.root, goal="g", milestone_key=MILESTONE, work=work, skip_gh=True, sleep=lambda seconds: None)

    def test_transient_worker_failure_is_retried_bounded(self) -> None:
        calls = {"n": 0}

        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            calls["n"] += 1
            return 3, {"failure_class": "transient", "error": "busy"}

        code, report = self.run_flow(work)
        self.assertEqual(calls["n"], 3)
        self.assertEqual(code, 1)
        self.assertEqual(report["phases"][0]["status"], "worker_failed")
        attempts = report["phases"][0]["steps"][-1]["attempts"]
        self.assertEqual(attempts, 3)

    def test_transient_recovers_on_retry(self) -> None:
        calls = {"n": 0}
        inner = make_work(self.root)

        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            calls["n"] += 1
            if calls["n"] < 2:
                return 3, {"failure_class": "transient", "error": "busy"}
            return inner(phase)

        code, report = self.run_flow(work)
        self.assertEqual(code, 0, report)
        self.assertEqual(calls["n"], 2)

    def test_deterministic_worker_failure_is_not_retried(self) -> None:
        calls = {"n": 0}

        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            calls["n"] += 1
            return 3, {"error": "broken"}

        code, report = self.run_flow(work)
        self.assertEqual(calls["n"], 1)
        self.assertEqual(code, 1)
        self.assertEqual(report["phases"][0]["status"], "worker_failed")

    def test_blocked_on_human_worker_routes_to_hitl(self) -> None:
        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            return 3, {"failure_class": "blocked_on_human", "error": "need a choice"}

        code, report = self.run_flow(work)
        self.assertEqual(code, 3, report)
        self.assertEqual(report["phases"][0]["status"], "blocked_hitl")
        state_hq = hq.queue_state(self.root)
        self.assertEqual(len(state_hq["questions"]), 1)

    def test_blocked_on_human_resumes_after_answer(self) -> None:
        calls = {"n": 0}
        inner = make_work(self.root)

        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            calls["n"] += 1
            if calls["n"] == 1:
                return 3, {"failure_class": "blocked_on_human", "error": "need a choice"}
            return inner(phase)

        self.assertEqual(self.run_flow(work)[0], 3)
        key = next(iter(hq.queue_state(self.root)["questions"]))
        self.assertEqual(hq.answer_question(self.root, key, "retry")[0], hq.EXIT_OK)
        code, report = self.run_flow(work)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["phases"][0]["status"], "complete")


class DegradationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_workspace(self.root)

    def run_flow(self, **over: Any) -> tuple[int, dict[str, Any]]:
        kwargs: dict[str, Any] = {
            "goal": "g",
            "milestone_key": MILESTONE,
            "skip_gh": True,
            "sleep": lambda seconds: None,
            "work": make_work(self.root),
        }
        kwargs.update(over)
        return fl.run(self.root, **kwargs)

    def test_linear_outage_degrades_and_records_pending(self) -> None:
        linear = FakeTracker("L")
        linear.fail = unavailable("linear down")
        notion = FakeTracker("N")
        code, report = self.run_flow(linear=linear, notion=notion)
        self.assertEqual(code, 0, report)
        self.assertTrue(report.get("degraded"))
        record = fl.load_state(self.root)["phases"][PHASE]
        self.assertEqual(record["sync"]["exit_code"], 3)
        self.assertTrue(record["sync"]["pending"])
        self.assertEqual(nd(notion).creates(), 0)

    def test_notion_outage_degrades_and_keeps_linear(self) -> None:
        linear = FakeTracker("L")
        notion = FakeTracker("N")
        notion.fail = unavailable("notion down")
        code, report = self.run_flow(linear=linear, notion=notion)
        self.assertEqual(code, 0, report)
        self.assertTrue(report.get("degraded"))
        self.assertEqual(linear.creates(), 2)
        record = fl.load_state(self.root)["phases"][PHASE]
        self.assertEqual(record["sync"]["exit_code"], 3)

    def test_degraded_attachment_continues_the_phase(self) -> None:
        build_workspace(self.root, entries=[chain_entry(failure_policy="degrade")], workbook_text="")
        code, report = self.run_flow()
        self.assertEqual(code, 0, report)
        record = fl.load_state(self.root)["phases"][PHASE]
        self.assertEqual(record["points"]["post-plan"]["status"], "partial")

    def test_missing_optional_attachment_records_skip_reason(self) -> None:
        code, report = self.run_flow()
        self.assertEqual(code, 0, report)
        record = fl.load_state(self.root)["phases"][PHASE]
        self.assertEqual(record["points"]["pre-discuss"]["status"], "not_attached")
        self.assertEqual(record["points"]["pre-discuss"]["skipped"][0]["reason"], "no_entry_at_point")


def nd(value: FakeTracker) -> FakeTracker:
    return value


def unavailable(message: str) -> Exception:
    error: Exception = fl._issue_sync().Unavailable(message)
    return error


class CrashResumeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_workspace(self.root)

    def run_flow(self, **over: Any) -> tuple[int, dict[str, Any]]:
        kwargs: dict[str, Any] = {
            "goal": "g",
            "milestone_key": MILESTONE,
            "skip_gh": True,
            "sleep": lambda seconds: None,
        }
        kwargs.update(over)
        return fl.run(self.root, **kwargs)

    def test_crash_in_worker_before_any_external_write_resumes_cleanly(self) -> None:
        state = {"crashed": False}
        inner = make_work(self.root)

        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            if not state["crashed"]:
                state["crashed"] = True
                raise RuntimeError("simulated crash in the worker")
            return inner(phase)

        linear, notion = FakeTracker("L"), FakeTracker("N")
        with self.assertRaises(RuntimeError):
            self.run_flow(work=work, linear=linear, notion=notion)
        self.assertEqual((linear.creates(), notion.creates()), (0, 0))
        code, report = self.run_flow(work=work, linear=linear, notion=notion)
        self.assertEqual(code, 0, report)
        self.assertEqual((linear.creates(), notion.creates()), (2, 2))

    def test_crash_after_issue_sync_adopts_existing_records(self) -> None:
        linear, notion = FakeTracker("L"), FakeTracker("N")
        client = FakePrClient()
        client.fail_create = True
        with self.assertRaises(RuntimeError):
            self.run_flow(work=make_work(self.root), linear=linear, notion=notion, pr_client=client)
        self.assertEqual((linear.creates(), notion.creates()), (2, 2))
        self.assertEqual(client.created, 0)
        client.fail_create = False
        code, report = self.run_flow(work=make_work(self.root), linear=linear, notion=notion, pr_client=client)
        self.assertEqual(code, 0, report)
        self.assertEqual((linear.creates(), notion.creates()), (2, 2))
        self.assertEqual(client.created, 1)

    def test_lost_sync_state_is_recovered_by_correlation_token(self) -> None:
        linear, notion = FakeTracker("L"), FakeTracker("N")
        self.run_flow(work=make_work(self.root), linear=linear, notion=notion)
        self.assertEqual((linear.creates(), notion.creates()), (2, 2))
        sync_state = self.root / ".gsd" / "_issuesync" / "state.json"
        self.assertTrue(sync_state.is_file())
        sync_state.unlink()
        code, report = self.run_flow(work=make_work(self.root), linear=linear, notion=notion)
        self.assertEqual(code, 0, report)
        self.assertEqual((linear.creates(), notion.creates()), (2, 2))


class SecretCanaryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_workspace(self.root)
        self.canary = "C4NARY-" + "Z" * 12
        self._old: str | None = None

    def tearDown(self) -> None:
        import os

        if self._old is None:
            os.environ.pop(fl.CANARY_ENV, None)
        else:
            os.environ[fl.CANARY_ENV] = self._old

    def test_canary_from_env_never_persisted(self) -> None:
        import os

        self._old = os.environ.get(fl.CANARY_ENV)
        os.environ[fl.CANARY_ENV] = self.canary

        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            return 3, {"error": f"bad token {self.canary}", "failure_class": "deterministic"}

        code, report = fl.run(
            self.root,
            goal=f"goal {self.canary}",
            milestone_key=MILESTONE,
            work=work,
            skip_gh=True,
            sleep=lambda seconds: None,
        )
        self.assertEqual(code, 1)
        state_text = (self.root / ".gsd" / "_flow" / "run.json").read_text(encoding="utf-8")
        self.assertEqual(cc.find_secrets(state_text, canary=self.canary), [])
        self.assertEqual(cc.find_secrets(json.dumps(report), canary=self.canary), [])
        self.assertNotIn(self.canary, state_text)
        self.assertNotIn(self.canary, json.dumps(report))


class ReviewFixTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_workspace(self.root)

    def run_flow(self, **over: Any) -> tuple[int, dict[str, Any]]:
        kwargs: dict[str, Any] = {
            "goal": "g",
            "milestone_key": MILESTONE,
            "skip_gh": True,
            "sleep": lambda seconds: None,
        }
        kwargs.update(over)
        return fl.run(self.root, **kwargs)

    def work_sequence(self, outcomes: list[str]) -> Callable[[dict[str, Any]], tuple[int, dict[str, Any]]]:
        calls = {"n": 0}

        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            calls["n"] += 1
            key = phase["phase_key"]
            state = av.load_state(self.root, key)
            if state is None:
                av.init_phase(self.root, key, MILESTONE, "worker-1", CLAIMS)
                av.begin(self.root, key)
                av.enter_verification(self.root, key)
            outcome = outcomes[min(calls["n"] - 1, len(outcomes) - 1)]
            av.record_evidence(self.root, key, "V-01", outcome, "verifier-1", "command", logical_ref="logs/v01.txt")
            return 0, {"status": "ok"}

        return work

    def test_reblock_uses_fresh_question_and_does_not_auto_resume(self) -> None:
        work = self.work_sequence(["fail_deterministic", "fail_deterministic", "pass"])
        code, _ = self.run_flow(work=work)
        self.assertEqual(code, 3)
        first = set(hq.queue_state(self.root)["questions"])
        self.assertEqual(len(first), 1)
        self.assertEqual(hq.answer_question(self.root, next(iter(first)), "retry")[0], hq.EXIT_OK)
        code, _ = self.run_flow(work=work)
        self.assertEqual(code, 3)
        questions = set(hq.queue_state(self.root)["questions"])
        self.assertEqual(len(questions), 2)
        self.assertEqual(len(questions - first), 1)
        code, report = self.run_flow(work=work)
        self.assertEqual(code, 3)
        self.assertEqual(report["phases"][0]["status"], "blocked_hitl")
        second = next(iter(questions - first))
        self.assertEqual(hq.answer_question(self.root, second, "retry")[0], hq.EXIT_OK)
        code, report = self.run_flow(work=work)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["phases"][0]["status"], "complete")

    def test_worker_question_scope_is_normalized(self) -> None:
        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            return 3, {
                "failure_class": "blocked_on_human",
                "error": "choose",
                "question": {
                    "scope": "worker:mine",
                    "statement": "Which way?",
                    "context": "ctx",
                    "recommended": "retry",
                    "options": [
                        {"key": "retry", "label": "Retry", "consequence": "a"},
                        {"key": "stop", "label": "Stop", "consequence": "b"},
                    ],
                },
            }

        code, _ = self.run_flow(work=work)
        self.assertEqual(code, 3)
        questions = hq.queue_state(self.root)["questions"]
        self.assertEqual(len(questions), 1)
        scopes = {rec.get("scope") for rec in questions.values()}
        self.assertIn(f"phase:{PHASE}", scopes)

    def test_malformed_worker_question_falls_back_to_default(self) -> None:
        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            return 3, {"failure_class": "blocked_on_human", "error": "x", "question": {"bogus": True}}

        code, _ = self.run_flow(work=work)
        self.assertEqual(code, 3)
        state_hq = hq.queue_state(self.root)
        self.assertEqual(len(state_hq["questions"]), 1)
        scopes = {rec.get("scope") for rec in state_hq["questions"].values()}
        self.assertIn(f"phase:{PHASE}", scopes)

    def test_merged_pr_state_is_recognised_without_remerging(self) -> None:
        client, guard = FakePrClient(), FakeGuard()
        kwargs = {"work": make_work(self.root), "pr_client": client, "guard": guard, "required_checks": ["foundation"]}
        self.assertEqual(self.run_flow(**kwargs)[0], 0)
        self.assertEqual(client.merge_calls, 1)
        state = fl.load_state(self.root)
        record = state["phases"][PHASE]
        record.pop("merge", None)
        record.pop("merge_ok", None)
        fl.save_state(self.root, state)
        code, report = self.run_flow(**kwargs)
        self.assertEqual(code, 0, report)
        self.assertEqual(client.merge_calls, 1)
        record = fl.load_state(self.root)["phases"][PHASE]
        self.assertEqual(record["merge"]["status"], "already_merged")
        self.assertTrue(record.get("merge_ok"))

    def test_complete_without_merge_is_resumed_and_merged(self) -> None:
        client, guard = FakePrClient(), FakeGuard()
        code, _ = self.run_flow(
            work=make_work(self.root), pr_client=client, guard=guard, required_checks=["foundation"]
        )
        self.assertEqual(code, 0)
        state = fl.load_state(self.root)
        record = state["phases"][PHASE]
        record.pop("merge", None)
        record.pop("merge_ok", None)
        fl.save_state(self.root, state)
        pr_state = pm.load_state(self.root, PHASE)
        pr_state["merged"] = False
        pm.save_state(self.root, PHASE, pr_state)
        client.merged_with = None
        client.merge_calls = 0
        code, report = self.run_flow(
            work=make_work(self.root), pr_client=client, guard=guard, required_checks=["foundation"]
        )
        self.assertEqual(code, 0, report)
        self.assertEqual(client.created, 1)
        self.assertEqual(client.merge_calls, 1)

    def test_degraded_sync_is_retried_on_the_next_run(self) -> None:
        linear = FakeTracker("L")
        linear.fail = unavailable("linear down")
        notion = FakeTracker("N")
        code, report = self.run_flow(work=make_work(self.root), linear=linear, notion=notion)
        self.assertEqual(code, 0, report)
        self.assertGreaterEqual(fl.load_state(self.root)["phases"][PHASE]["sync"]["pending"], 1)
        linear.fail = None
        code, report = self.run_flow(work=make_work(self.root), linear=linear, notion=notion)
        self.assertEqual(code, 0, report)
        self.assertEqual(fl.load_state(self.root)["phases"][PHASE]["sync"]["pending"], 0)
        self.assertEqual((linear.creates(), notion.creates()), (2, 2))

    def test_canary_in_worker_question_options_is_scrubbed(self) -> None:
        import os

        canary = "C4NARY-" + "W" * 12
        old = os.environ.get(fl.CANARY_ENV)
        self.addCleanup(
            lambda: os.environ.pop(fl.CANARY_ENV, None) if old is None else os.environ.__setitem__(fl.CANARY_ENV, old)
        )
        os.environ[fl.CANARY_ENV] = canary

        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            return 3, {
                "failure_class": "blocked_on_human",
                "error": f"needs {canary}",
                "question": {
                    "scope": f"phase:{PHASE}",
                    "statement": f"Pick {canary}",
                    "context": "ctx",
                    "recommended": "retry",
                    "options": [
                        {"key": "retry", "label": f"ok {canary}", "consequence": "a"},
                        {"key": "stop", "label": "Stop", "consequence": "b"},
                    ],
                },
            }

        code, report = self.run_flow(work=work)
        self.assertEqual(code, 3)
        queue_text = (self.root / ".gsd" / "_hitl" / "queue.jsonl").read_text(encoding="utf-8")
        self.assertNotIn(canary, queue_text)
        self.assertNotIn(canary, json.dumps(report))

    def test_skip_gh_is_opt_in_on_run(self) -> None:
        import inspect

        signature = inspect.signature(fl.run)
        self.assertIs(signature.parameters["skip_gh"].default, False)


class PhaseGraphFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_workspace(self.root)

    def run_flow(self, **over: Any) -> tuple[int, dict[str, Any]]:
        kwargs: dict[str, Any] = {
            "goal": "g",
            "milestone_key": MILESTONE,
            "skip_gh": True,
            "sleep": lambda seconds: None,
        }
        kwargs.update(over)
        return fl.run(self.root, **kwargs)

    def cli(self, *argv: str) -> tuple[int, dict[str, Any]]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = fl.main([*argv, "--root", str(self.root)])
        return code, json.loads(buf.getvalue())

    def answer(self, option: str) -> str:
        key: str = next(iter(hq.queue_state(self.root)["questions"]))
        self.assertEqual(hq.answer_question(self.root, key, option)[0], hq.EXIT_OK)
        return key

    def test_accepted_risk_lands_partial_without_rerunning_the_worker(self) -> None:
        work = make_work(self.root, mode="fail_once")
        self.assertEqual(self.run_flow(work=work)[0], 3)
        key = self.answer("accept")
        code, report = self.run_flow(work=work)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["phases"][0]["status"], "partial")
        self.assertEqual(work.calls["n"], 1)
        record = fl.load_state(self.root)["phases"][PHASE]
        self.assertEqual(record["status"], "partial")
        self.assertEqual(record["accepted_risk"]["key"], key)

    def test_accepted_risk_does_not_cover_changed_content(self) -> None:
        client, guard = (
            FakePrClient(checks=[{"context": "foundation", "state": "failure", "head_sha": HEAD}]),
            FakeGuard(),
        )
        kwargs = {
            "work": make_work(self.root, mode="fail_once"),
            "pr_client": client,
            "guard": guard,
            "required_checks": ["foundation"],
        }
        self.assertEqual(self.run_flow(**kwargs)[0], 3)
        self.answer("accept")
        self.assertEqual(self.run_flow(**kwargs)[0], 1)
        (self.root / ".planning" / "phases" / PHASE / "PLAN.md").write_text("# changed\n", encoding="utf-8")
        client.checks = [{"context": "foundation", "state": "success", "head_sha": HEAD}]
        code, report = self.run_flow(**kwargs)
        self.assertEqual(code, 5, report)
        self.assertEqual(client.merge_calls, 0)

    def test_cli_holds_for_a_worker_report_backed_by_evidence(self) -> None:
        code, report = self.cli("run", "--skip-gh")
        self.assertEqual(code, 3, report)
        self.assertEqual(report["phases"][0]["status"], "awaiting_worker")
        self.assertEqual(report["phases"][0]["work_order"]["phase_key"], PHASE)
        self.assertEqual(self.cli("report", "--phase", PHASE)[0], 1)
        make_work(self.root)({"phase_key": PHASE})
        self.assertEqual(self.cli("report", "--phase", PHASE)[0], 0)
        code, report = self.cli("run", "--skip-gh")
        self.assertEqual(code, 0, report)
        self.assertEqual(report["phases"][0]["status"], "complete")

    def test_retry_budget_survives_restarts(self) -> None:
        calls = []

        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            calls.append(1)
            raise RuntimeError("killed")

        for _ in range(3):
            with self.assertRaises(RuntimeError):
                self.run_flow(work=work)
        code, report = self.run_flow(work=work)
        self.assertEqual(len(calls), 3)
        self.assertEqual(report["phases"][0]["status"], "worker_failed")
        # a further operator run is a new, recorded cycle
        with self.assertRaises(RuntimeError):
            self.run_flow(work=work)
        self.assertEqual(len(calls), 4)

    def test_second_run_is_blocked_while_one_holds_the_lock(self) -> None:
        seen: dict[str, Any] = {}

        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            seen["code"], seen["report"] = self.run_flow()
            return 3, {"error": "stop here"}

        self.run_flow(work=work)
        self.assertEqual(seen["code"], 3)
        self.assertEqual(seen["report"]["phases"], [])


class AuditFixTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_workspace(self.root)

    def run_flow(self, **over: Any) -> tuple[int, dict[str, Any]]:
        kwargs: dict[str, Any] = {
            "goal": "g",
            "milestone_key": MILESTONE,
            "skip_gh": True,
            "sleep": lambda seconds: None,
        }
        kwargs.update(over)
        return fl.run(self.root, **kwargs)

    def answer(self, option: str) -> None:
        state = hq.queue_state(self.root)
        key = hq.open_questions(state)[0]
        self.assertEqual(hq.answer_question(self.root, key, option)[0], hq.EXIT_OK)

    def crash_after(self, event: str, node_prefix: str) -> AbstractContextManager[object]:
        """Patch the graph so the process "dies" right after one transition."""
        graph_type = fl._phase_graph().PhaseGraph
        send = graph_type.send

        def dying(graph: Any, node_id: str, sent: str, **kwargs: Any) -> Any:
            node = send(graph, node_id, sent, **kwargs)
            if sent == event and node_id.startswith(node_prefix):
                raise KeyboardInterrupt
            return node

        return mock.patch.object(graph_type, "send", dying)

    def test_answering_a_post_plan_halt_does_not_rerun_the_worker(self) -> None:
        real = fl._substrate_health()
        verdict = {"point": "post-plan", "status": "halt", "reasons": ["convergence: stalled"], "checked": []}
        stub = SimpleNamespace(
            check_seam=lambda point: dict(verdict) if point == "post-plan" else None, halt_question=real.halt_question
        )
        work = make_work(self.root)
        with mock.patch.object(fl, "_substrate_health", lambda: stub):
            self.assertEqual(self.run_flow(work=work)[0], 3)
            self.answer("hold")
            self.assertEqual(self.run_flow(work=work)[0], 3)
            self.answer("continue")
            code, report = self.run_flow(work=work)
        self.assertEqual(code, 0, report)
        self.assertEqual(work.calls["n"], 1)

    def test_crash_after_accept_still_lands_and_merges(self) -> None:
        for event in ("GATE_APPROVE", "LAND"):
            with self.subTest(event=event), tempfile.TemporaryDirectory() as raw:
                self.root = build_workspace(Path(raw))
                client = FakePrClient()
                kwargs = {
                    "work": make_work(self.root, mode="fail_once"),
                    "pr_client": client,
                    "guard": FakeGuard(),
                    "required_checks": ["foundation"],
                }
                self.assertEqual(self.run_flow(**kwargs)[0], 3)
                self.answer("accept")
                with self.crash_after(event, "phase/"):
                    with self.assertRaises(KeyboardInterrupt):
                        self.run_flow(**kwargs)
                code, report = self.run_flow(**kwargs)
                self.assertEqual(code, 0, report)
                self.assertEqual(report["phases"][0]["status"], "partial")
                self.assertEqual(client.merge_calls, 1)
                graph = fl._phase_graph().PhaseGraph(self.root, fl.GRAPH_NAME)
                events = [row["event"] for row in graph.node(f"phase/{PHASE}").history]
                self.assertEqual((events.count("GATE"), events.count("GATE_APPROVE")), (1, 1))

    def test_crash_during_retry_still_reruns_the_worker(self) -> None:
        for event, node_prefix in (("REPROPOSE", "worker/"), ("GATE_APPROVE", "phase/")):
            with self.subTest(event=event), tempfile.TemporaryDirectory() as tmp:
                self.root = Path(tmp)
                build_workspace(self.root)
                work = make_work(self.root, mode="fail_once")
                self.assertEqual(self.run_flow(work=work)[0], 3)
                self.answer("retry")
                with self.crash_after(event, node_prefix):
                    with self.assertRaises(KeyboardInterrupt):
                        self.run_flow(work=work)
                code, report = self.run_flow(work=work)
                self.assertEqual(code, 0, report)
                self.assertEqual(work.calls["n"], 2)

    def test_crash_after_landing_an_accepted_risk_can_be_rerun(self) -> None:
        work = make_work(self.root, mode="fail_once")
        self.assertEqual(self.run_flow(work=work)[0], 3)
        self.answer("accept")
        with self.crash_after("LAND", "phase/"):
            with self.assertRaises(KeyboardInterrupt):
                self.run_flow(work=work)
        code, report = self.run_flow(work=work)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["phases"][0]["status"], "partial")
        self.assertEqual(work.calls["n"], 1)

    def test_accept_asks_again_when_content_changed_since_the_question(self) -> None:
        work = make_work(self.root, mode="fail_once")
        self.assertEqual(self.run_flow(work=work)[0], 3)
        (self.root / ".planning" / "phases" / PHASE / "PLAN.md").write_text("# changed\n", encoding="utf-8")
        self.answer("accept")
        code, report = self.run_flow(work=work)
        self.assertEqual(code, 3, report)
        self.assertEqual(report["phases"][0]["status"], "blocked_hitl")
        self.assertEqual(len(hq.open_questions(hq.queue_state(self.root))), 1)

    def test_lost_run_state_never_approves_a_pending_gate(self) -> None:
        work = make_work(self.root, mode="fail_once")
        self.assertEqual(self.run_flow(work=work)[0], 3)
        (self.root / ".gsd" / "_flow" / "run.json").unlink()
        code, report = self.run_flow(work=work)
        self.assertEqual(code, 3, report)
        graph = fl._phase_graph().PhaseGraph(self.root, fl.GRAPH_NAME)
        events = [row["event"] for row in graph.node(f"phase/{PHASE}").history]
        self.assertNotIn("GATE_APPROVE", events)
        self.answer("retry")
        self.assertEqual(self.run_flow(work=work)[0], 0)

    def test_a_gate_whose_question_was_lost_is_asked_again(self) -> None:
        work = make_work(self.root, mode="fail_once")
        self.assertEqual(self.run_flow(work=work)[0], 3)
        (self.root / ".gsd" / "_flow" / "run.json").unlink()
        (self.root / ".gsd" / "_hitl" / "queue.jsonl").unlink()
        self.assertEqual(self.run_flow(work=work)[0], 3)
        self.answer("retry")
        self.assertEqual(self.run_flow(work=work)[0], 0)

    def die_before_gate(self) -> AbstractContextManager[object]:
        """Patch the graph so the process "dies" just before a phase is gated."""
        graph_type = fl._phase_graph().PhaseGraph
        send = graph_type.send

        def dying(graph: Any, node_id: str, sent: str, **kwargs: Any) -> Any:
            if sent == "GATE" and node_id.startswith("phase/"):
                raise KeyboardInterrupt
            return send(graph, node_id, sent, **kwargs)

        return mock.patch.object(graph_type, "send", dying)

    def test_crash_while_blocking_leaves_one_question_to_answer(self) -> None:
        crashes: dict[str, Callable[[], AbstractContextManager[object]]] = {
            "before the record was saved": lambda: mock.patch.object(
                fl._hitl_queue(), "pause", side_effect=KeyboardInterrupt
            ),
            "before the gate": self.die_before_gate,
        }
        for label, crash in crashes.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as raw:
                self.root = build_workspace(Path(raw))
                work = make_work(self.root, mode="fail_once")
                with crash(), self.assertRaises(KeyboardInterrupt):
                    self.run_flow(work=work)
                self.assertEqual(self.run_flow(work=work)[0], 3)
                self.assertEqual(len(hq.open_questions(hq.queue_state(self.root))), 1)
                self.answer("retry")
                self.assertEqual(self.run_flow(work=work)[0], 0)

    def test_an_unqueued_re_ask_never_reuses_the_old_accept(self) -> None:
        work = make_work(self.root, mode="fail_once")
        self.assertEqual(self.run_flow(work=work)[0], 3)
        (self.root / ".planning" / "phases" / PHASE / "PLAN.md").write_text("# changed\n", encoding="utf-8")
        self.answer("accept")
        with mock.patch.object(fl._hitl_queue(), "enqueue", return_value=(1, {"findings": ["refused"]})):
            self.assertEqual(self.run_flow(work=work)[0], 3)
        for _ in range(2):
            code, report = self.run_flow(work=work)
            self.assertEqual(code, 3, report)
            self.assertEqual(report["phases"][0]["status"], "blocked_hitl")
        self.assertEqual(len(hq.open_questions(hq.queue_state(self.root))), 1)
        graph = fl._phase_graph().PhaseGraph(self.root, fl.GRAPH_NAME)
        events = [row["event"] for row in graph.node(f"phase/{PHASE}").history]
        self.assertNotIn("GATE_APPROVE", events)

    def test_an_unqueued_re_ask_survives_a_lost_run_state(self) -> None:
        work = make_work(self.root, mode="fail_once")
        self.assertEqual(self.run_flow(work=work)[0], 3)
        (self.root / ".planning" / "phases" / PHASE / "PLAN.md").write_text("# changed\n", encoding="utf-8")
        self.answer("accept")
        with mock.patch.object(fl._hitl_queue(), "enqueue", return_value=(1, {"findings": ["refused"]})):
            self.assertEqual(self.run_flow(work=work)[0], 3)
        # Verification would now pass by itself; the question is still owed.
        av.resume(self.root, PHASE)
        av.record_evidence(self.root, PHASE, "V-01", "pass", "verifier-1", "command")
        (self.root / ".gsd" / "_flow" / "run.json").unlink()
        code, report = self.run_flow(work=work)
        self.assertEqual(code, 3, report)
        queue = hq.queue_state(self.root)
        [key] = hq.open_questions(queue)
        self.assertNotIn("accept", [o["key"] for o in queue["questions"][key]["options"]])
        graph = fl._phase_graph().PhaseGraph(self.root, fl.GRAPH_NAME)
        node = graph.node(f"phase/{PHASE}")
        self.assertEqual(node.state, "gated")
        self.assertNotIn("LAND", [row["event"] for row in node.history])

    def test_accept_is_kept_while_the_content_digest_is_unavailable(self) -> None:
        work = make_work(self.root, mode="fail_once")
        self.assertEqual(self.run_flow(work=work)[0], 3)
        self.answer("accept")
        vpath = self.root / ".gsd" / "_verify" / f"{PHASE}.json"
        saved = vpath.read_bytes()
        vpath.write_text("{not json", encoding="utf-8")
        code, report = self.run_flow(work=work)
        self.assertEqual(code, 3, report)
        self.assertIn("cannot be checked", report["phases"][0]["blocked_reason"])
        self.assertEqual(len(hq.queue_state(self.root)["questions"]), 1)
        vpath.write_bytes(saved)
        code, report = self.run_flow(work=work)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["phases"][0]["status"], "partial")

    def test_replaying_an_accept_waits_for_the_content_digest(self) -> None:
        work = make_work(self.root, mode="fail_once")
        self.assertEqual(self.run_flow(work=work)[0], 3)
        self.answer("accept")
        with self.crash_after("GATE_APPROVE", "phase/"):
            with self.assertRaises(KeyboardInterrupt):
                self.run_flow(work=work)
        with mock.patch.object(fl._agentic_verify(), "compute_digest", side_effect=PermissionError("denied")):
            code, report = self.run_flow(work=work)
        self.assertEqual(code, 5, report)
        self.assertIn("cannot be checked", report["phases"][0]["blocked_reason"])
        self.assertEqual(len(hq.queue_state(self.root)["questions"]), 1)
        code, report = self.run_flow(work=work)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["phases"][0]["status"], "partial")

    def test_replaying_an_accept_without_a_digest_never_lands(self) -> None:
        work = make_work(self.root, mode="fail_once")
        self.assertEqual(self.run_flow(work=work)[0], 3)
        self.answer("accept")
        with self.crash_after("GATE_APPROVE", "phase/"):
            with self.assertRaises(KeyboardInterrupt):
                self.run_flow(work=work)
        run_path = self.root / ".gsd" / "_flow" / "run.json"
        state = json.loads(run_path.read_text(encoding="utf-8"))
        del state["phases"][PHASE]["accepted_risk"]["phase_digest"]
        run_path.write_text(json.dumps(state), encoding="utf-8")
        (self.root / ".gsd" / "_verify" / f"{PHASE}.json").write_text("{not json", encoding="utf-8")
        self.assertNotEqual(self.run_flow(work=work)[0], 0)
        graph = fl._phase_graph().PhaseGraph(self.root, fl.GRAPH_NAME)
        self.assertNotEqual(graph.node(f"phase/{PHASE}").state, "landed")

    def test_a_secret_cut_by_truncation_is_still_scrubbed(self) -> None:
        canary = "zqxv" * 6

        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            return 3, {"failure_class": "blocked_on_human", "error": "." * 1995 + canary}

        with mock.patch.dict("os.environ", {fl.CANARY_ENV: canary}):
            self.assertEqual(self.run_flow(work=work)[0], 3)
        [question] = hq.queue_state(self.root)["questions"].values()
        self.assertNotIn(canary[:5], question["context"])

    def test_a_corrupt_queue_fails_the_run_without_moving_the_gate(self) -> None:
        def work(phase: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            queue = self.root / ".gsd" / "_hitl" / "queue.jsonl"
            queue.parent.mkdir(parents=True, exist_ok=True)
            queue.write_text("{not json\n", encoding="utf-8")
            return 3, {"failure_class": "blocked_on_human", "error": "choose"}

        with self.assertRaises(fl._hitl_queue().HitlError):
            self.run_flow(work=work)
        graph = fl._phase_graph().PhaseGraph(self.root, fl.GRAPH_NAME)
        self.assertEqual(graph.node(f"phase/{PHASE}").state, "active")

    def test_recovery_takes_the_last_question_of_the_newest_pause(self) -> None:
        scope = f"phase:{PHASE}"
        keys = []
        for reason, point in (("first", "worker"), ("second", fl.GATE_POINT)):
            question = fl._retry_question(PHASE, reason, None)
            question["statement"] = reason
            keys.append(hq.enqueue(self.root, question)[1]["key"])
            hq.pause(self.root, scope, point)
        record: dict[str, Any] = {}
        fl._recover_block(self.root, PHASE, record)
        self.assertEqual((record["hitl_key"], record["hitl_point"]), (keys[1], fl.GATE_POINT))

    def test_cli_does_not_report_an_operational_error_as_usage(self) -> None:
        with mock.patch.object(fl, "run", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                fl.main(["run", "--root", str(self.root)])

    def test_an_earlier_continue_does_not_pass_a_later_halt(self) -> None:
        real = fl._substrate_health()
        stub = SimpleNamespace(
            check_seam=lambda point: (
                {"point": point, "status": "halt", "reasons": ["convergence: stalled"], "checked": []}
                if point in ("post-plan", "post-execute")
                else None
            ),
            halt_question=real.halt_question,
        )
        work = make_work(self.root)
        with mock.patch.object(fl, "_substrate_health", lambda: stub):
            self.assertEqual(self.run_flow(work=work)[0], 3)
            self.answer("continue")
            with self.die_before_gate(), self.assertRaises(KeyboardInterrupt):
                self.run_flow(work=work)
            code, report = self.run_flow(work=work)
        self.assertEqual(code, 3, report)
        self.assertEqual(report["phases"][0]["status"], "blocked_hitl")

    def test_a_run_that_died_before_syncing_syncs_on_rerun(self) -> None:
        linear, notion = FakeTracker("L"), FakeTracker("N")
        work = make_work(self.root)
        linear.fail = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.run_flow(work=work, linear=linear, notion=notion)
        linear.fail = None
        code, report = self.run_flow(work=work, linear=linear, notion=notion)
        self.assertEqual(code, 0, report)
        self.assertEqual((len(linear.records), len(notion.records)), (2, 2))

    def test_a_single_tracker_leaves_a_landed_phase_complete(self) -> None:
        work = make_work(self.root)
        linear = FakeTracker("L")
        self.assertEqual(self.run_flow(work=work, linear=linear)[0], 0)
        code, report = self.run_flow(work=work, linear=linear)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["phases"][0]["steps"], [{"step": "resume", "status": "already_complete"}])

    def test_attachments_requiring_a_goal_run_without_one(self) -> None:
        build_workspace(self.root, entries=[chain_entry()])
        code, report = self.run_flow(work=make_work(self.root), goal=None)
        self.assertEqual(code, 0, report)

    def test_cli_reports_bad_input_as_usage_error(self) -> None:
        for argv in (
            ["run", "--root", str(self.root), "--require-env", "1bad"],
            ["run", "--root", str(self.root / "missing")],
        ):
            with self.subTest(argv=argv), redirect_stdout(io.StringIO()):
                self.assertEqual(fl.main(argv), 2)


class CliTests(unittest.TestCase):
    def test_cli_status_and_self_test(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = build_workspace(Path(raw))
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = fl.main(["status", "--root", str(root)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(buf.getvalue())["phases"], [])
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = fl.main(["--self-test"])
        self.assertEqual(code, 0)

    def test_no_action_is_usage(self) -> None:
        self.assertEqual(fl.main([]), 2)


if __name__ == "__main__":
    unittest.main()
