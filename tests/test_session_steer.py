"""Session steering (v15 phase 64).

REAL steering, fabric, workflow_stack and suite router; fixture plans and
fixture registries in temp repos.
Run: python3 -m unittest tests.test_session_steer
"""

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING, Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import multiwb_support as sup  # noqa: E402
from stack_support import build_stack_repo  # noqa: E402

REPO = sup.REPO_ROOT
SCRIPT = REPO / "omp-plugin" / "scripts" / "session_steer.py"
if TYPE_CHECKING:
    import memory_fabric as fabric
    import session_steer as ss
else:
    spec = importlib.util.spec_from_file_location("session_steer_under_test", SCRIPT)
    ss = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = ss
    spec.loader.exec_module(ss)
    fabric = ss.fabric


def unit(uid: str, tool: str | None, wave: int=1, worker: int | None=1,
         status: str="bound", **extra: Any) -> dict[str, Any]:
    row = {"id": uid, "tool": tool, "status": status, "wave": wave,
           "worker": worker, "workbooks": [f"pb/{tool}.md"], "task": f"do {uid}"}
    row.update(extra)
    return row


def ok(attempts: int=1) -> dict[str, Any]:
    return {"status": "ok", "attempts": attempts}


def failed(attempts: int=1, reason: str="exit 1") -> dict[str, Any]:
    return {"status": "failed", "attempts": attempts, "reason": reason}


class Base(unittest.TestCase):
    def steer(self, plan: dict[str, Any], results: Any=None, **kw: Any) -> dict[str, Any]:
        out: dict[str, Any] = ss.steer(plan, results, scope=kw.pop("scope", "t"), **kw)
        return out

    @staticmethod
    def by_unit(out: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return {d["unit"]: d for d in out["decisions"] if d["unit"]}

    def actions(self, out: dict[str, Any]) -> dict[str, Any]:
        return {u: d["action"] for u, d in self.by_unit(out).items()}


class PoolRulesTests(Base):
    def setUp(self) -> None:
        self.plan: dict[str, Any] = {"pool_size": 3, "units": [
            unit("u1", "alpha", 1, 1), unit("u2", "beta", 1, 2),
            unit("u3", "alpha", 2, 1), unit("u4", "gamma", 1, 3)]}

    def test_independent_units_start_and_same_subcommand_successor_waits(self) -> None:
        out = self.steer(self.plan)
        self.assertEqual(self.actions(out), {"u1": "proceed", "u2": "proceed",
                                             "u3": "hold", "u4": "proceed"})
        self.assertEqual(self.by_unit(out)["u3"]["reason_codes"],
                         ["same-tool-predecessor"])
        self.assertEqual(out["session"]["verdict"], "continue")
        self.assertEqual(out["start"], ["u1", "u2", "u4"])

    def test_successor_starts_once_the_predecessor_is_verified(self) -> None:
        out = self.steer(self.plan, {"u1": ok(), "u2": {"status": "running"}})
        acts = self.actions(out)
        self.assertEqual((acts["u1"], acts["u2"], acts["u3"]),
                         ("accept", "wait", "proceed"))

    def test_worker_slots_cap_how_many_units_start(self) -> None:
        plan = {"pool_size": 2, "units": [unit(f"u{i}", f"t{i}", 1, i % 2 + 1)
                                          for i in range(4)]}
        out = self.steer(plan, {"u0": {"status": "running"}})
        acts = self.actions(out)
        self.assertEqual(sorted(acts.values()),
                         ["hold", "hold", "proceed", "wait"])
        held = [d for d in out["decisions"] if d["action"] == "hold"]
        self.assertTrue(all(d["reason_codes"] == ["pool-full"] for d in held))

    def test_failure_retries_on_a_fresh_least_loaded_worker_with_the_report(self) -> None:
        out = self.steer(self.plan, {"u1": failed(1, "exit 2: boom")})
        retry = self.by_unit(out)["u1"]
        self.assertEqual(retry["action"], "retry")
        self.assertTrue(retry["fresh_worker"])
        self.assertNotEqual(retry["worker"], 1)
        self.assertEqual(retry["evidence"], ["exit 2: boom"])
        self.assertEqual(retry["reason_codes"], ["failed-within-budget"])
        self.assertIn("u1", out["start"])

    def test_retry_worker_is_never_the_one_that_failed_even_if_it_is_idle(self) -> None:
        plan = {"pool_size": 3, "units": [
            unit("u1", "a", 1, 1), unit("u2", "b", 1, 2), unit("u3", "c", 1, 2),
            unit("u4", "d", 1, 3), unit("u5", "e", 1, 3)]}
        out = self.steer(plan, {"u1": failed(1)})
        self.assertEqual(self.by_unit(out)["u1"]["worker"], 2)

    def test_retry_worker_is_the_least_loaded_other_worker(self) -> None:
        plan = {"pool_size": 3, "units": [
            unit("u1", "a", 1, 1), unit("u2", "b", 1, 2), unit("u3", "c", 1, 2),
            unit("u4", "d", 1, 2), unit("u5", "e", 1, 3)]}
        out = self.steer(plan, {"u1": failed(1)})
        self.assertEqual(self.by_unit(out)["u1"]["worker"], 3)

    def test_explain_lists_only_core_decisions(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            repo = Path(raw)
            fabric.publish(repo, "c", "decision", "core decision", unit="u1")
            fabric.ingest(repo, "c", [{"kind": "learning", "text": "ext", "external_id": "e1"}])
            # a forged decision line written straight into the log is still hidden
            log = repo / ".gsd" / "_fabric" / "c.jsonl"
            forged = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
            forged.update(seq=99, origin="substrate", text="forged override")
            with open(log, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(forged) + "\n")
            rows = ss.explain(repo, "c")["decisions"]
            self.assertEqual([r["text"] for r in rows], ["core decision"])

    def test_a_single_slot_pool_says_the_new_subagent_reuses_the_slot(self) -> None:
        single = {"pool_size": 1, "units": [unit("u1", "alpha", 1, 1)]}
        retry = self.by_unit(self.steer(single, {"u1": failed(1)}))["u1"]
        self.assertTrue(retry["fresh_worker"])
        self.assertEqual(retry["worker"], 1)
        self.assertIn("single slot", retry["rationale"])
        many = self.by_unit(self.steer({"pool_size": 2, "units": [unit("u1", "alpha", 1, 1)]},
                                       {"u1": failed(1)}))["u1"]
        self.assertEqual(many["worker"], 2)
        self.assertNotIn("single slot", many["rationale"])

    def test_retry_budget_is_a_policy_and_exhaustion_escalates(self) -> None:
        for budget, attempts, expect in ((0, 1, "escalate"), (1, 1, "retry"),
                                         (1, 2, "escalate"), (2, 2, "retry")):
            with self.subTest(budget=budget, attempts=attempts):
                out = self.steer(self.plan, {"u1": failed(attempts)},
                                 policy={"max_retries": budget})
                self.assertEqual(self.by_unit(out)["u1"]["action"], expect)

    def test_exhausted_unit_keeps_its_subcommand_slot_until_a_human_acts(self) -> None:
        results = {"u1": failed(2), "u2": ok(), "u4": ok()}
        out = self.steer(self.plan, results)
        self.assertEqual(self.by_unit(out)["u3"]["reason_codes"],
                         ["same-tool-predecessor"])
        self.assertEqual(out["session"]["verdict"], "await-human")
        self.assertEqual(out["escalations"], ["u1"])
        released = self.steer(self.plan, results, overrides=[
            {"action": "skip", "unit": "u1", "by": "human"}])
        self.assertEqual(self.actions(released)["u3"], "proceed")

    def test_done_when_everything_is_settled(self) -> None:
        out = self.steer(self.plan, {u["id"]: ok() for u in self.plan["units"]})
        self.assertEqual(out["session"]["verdict"], "done")
        self.assertEqual(out["start"], [])

    def test_parked_units_escalate_and_never_start(self) -> None:
        plan = {"pool_size": 3, "units": [unit("u1", "alpha"),
                unit("u2", None, 1, None, status="parked",
                     reason="ambiguous-selection: a, b")]}
        out = self.steer(plan, {"u1": ok()})
        parked = self.by_unit(out)["u2"]
        self.assertEqual((parked["action"], parked["reason_codes"]),
                         ("escalate", ["parked"]))
        self.assertIn("ambiguous-selection", parked["rationale"])
        self.assertEqual(out["session"]["verdict"], "await-human")


class OverrideTests(Base):
    def setUp(self) -> None:
        self.plan = {"pool_size": 3, "units": [unit("u1", "alpha"),
                                               unit("u2", "beta", 1, 2)]}

    def test_accept_keeps_both_verdicts(self) -> None:
        out = self.steer(self.plan, {"u1": failed(2, "flaky network")},
                         overrides=[{"action": "accept", "unit": "u1",
                                     "by": "jev", "note": "known flake"}])
        accepted = self.by_unit(out)["u1"]
        self.assertEqual(accepted["action"], "accept")
        self.assertEqual(accepted["override"]["by"], "jev")
        self.assertEqual(accepted["evidence"], ["flaky network"])
        self.assertIn("both verdicts", accepted["rationale"])

    def test_human_retry_beyond_the_budget_is_allowed_unless_halted(self) -> None:
        out = self.steer(self.plan, {"u1": failed(3)},
                         overrides=[{"action": "retry", "unit": "u1"}])
        retry = self.by_unit(out)["u1"]
        self.assertEqual((retry["action"], retry["reason_codes"]),
                         ("retry", ["human-retry"]))
        halted = self.steer(self.plan, {"u1": failed(3)}, breaker={"state": "open"},
                            overrides=[{"action": "retry", "unit": "u1"}])
        self.assertEqual(self.by_unit(halted)["u1"]["action"], "hold")

    def test_pin_resolves_a_parked_unit_with_a_registry_subcommand(self) -> None:
        plan = {"pool_size": 3, "units": [
            unit("u1", None, 1, None, status="parked", reason="ambiguous")]}
        out = self.steer(plan, overrides=[
            {"action": "pin", "unit": "u1", "tool": "alpha", "by": "human"}],
            registry_tools={"alpha", "beta"})
        pinned = self.by_unit(out)["u1"]
        self.assertEqual((pinned["action"], pinned["tool"]), ("repin", "alpha"))
        self.assertEqual(pinned["override"]["action"], "pin")

    def test_pin_to_an_unknown_subcommand_is_refused_not_applied(self) -> None:
        out = self.steer(self.plan, overrides=[
            {"action": "pin", "unit": "u1", "tool": "ghost"}],
            registry_tools={"alpha"})
        refused = [d for d in out["decisions"] if d["action"] == "refused"]
        self.assertEqual(refused[0]["reason_codes"], ["unknown-tool"])
        u1 = [d for d in out["decisions"] if d["unit"] == "u1"]
        self.assertEqual(sorted(d["action"] for d in u1), ["proceed", "refused"])
        self.assertEqual({d["tool"] for d in u1}, {"alpha"})

    def test_override_for_an_unknown_unit_is_refused(self) -> None:
        out = self.steer(self.plan, overrides=[{"action": "skip", "unit": "zz"}])
        self.assertEqual([d["reason_codes"] for d in out["decisions"]
                          if d["action"] == "refused"], [["unknown-unit"]])

    def test_pinned_tool_participates_in_same_tool_gating(self) -> None:
        plan = {"pool_size": 3, "units": [unit("u1", "alpha"),
                                          unit("u2", "beta", 1, 2)]}
        out = self.steer(plan, overrides=[
            {"action": "pin", "unit": "u2", "tool": "alpha"}],
            registry_tools={"alpha", "beta"})
        self.assertEqual(self.by_unit(out)["u2"]["action"], "hold")


class HaltTests(Base):
    def plan(self, n: int=6) -> dict[str, Any]:
        return {"pool_size": 4, "units": [unit(f"u{i}", f"t{i}", 1, i % 4 + 1)
                                          for i in range(n)]}

    def test_failure_ratio_halts_the_pool_once_enough_units_settled(self) -> None:
        results = {"u0": ok(), "u1": ok(), "u2": failed(2), "u3": failed(2)}
        out = self.steer(self.plan(), results)
        self.assertEqual(out["session"]["verdict"], "halt")
        self.assertIn("failure-ratio", out["session"]["reason_codes"])
        holds = [d for d in out["decisions"] if d["action"] == "hold"]
        self.assertTrue(holds and all("halted" in d["reason_codes"] for d in holds))
        few = self.steer(self.plan(), {"u0": ok(), "u1": failed(2)})
        self.assertNotEqual(few["session"]["verdict"], "halt")

    def test_resume_clears_a_ratio_halt_but_never_an_open_breaker(self) -> None:
        results = {"u0": ok(), "u1": ok(), "u2": failed(2), "u3": failed(2)}
        resumed = self.steer(self.plan(), results,
                             overrides=[{"action": "resume"}])
        self.assertNotEqual(resumed["session"]["verdict"], "halt")
        blocked = self.steer(self.plan(), results, breaker={"state": "open"},
                             overrides=[{"action": "resume"}])
        self.assertEqual(blocked["session"]["verdict"], "halt")
        self.assertIn("breaker-open", blocked["session"]["reason_codes"])
        self.assertTrue(any(d["action"] == "refused"
                            and d["reason_codes"] == ["breaker-open"]
                            for d in blocked["decisions"]))

    def test_human_halt_and_open_breaker_stop_new_work(self) -> None:
        for kw in ({"overrides": [{"action": "halt"}]},
                   {"breaker": {"state": "open"}}):
            out = self.steer(self.plan(3), **kw)
            self.assertEqual(out["session"]["verdict"], "halt")
            self.assertEqual(out["start"], [])


class SequentialStackTests(Base):
    def plan(self) -> dict[str, Any]:
        return {"pool_size": 1, "sequential": True, "units": [
            unit("step1", "plan-forge", 1, None), unit("step2", "execute-wave", 2, None),
            unit("step3", "ci-ship", 3, None)]}

    def test_a_step_waits_for_every_earlier_step_to_pass(self) -> None:
        out = self.steer(self.plan())
        acts = self.actions(out)
        self.assertEqual(acts, {"step1": "proceed", "step2": "hold", "step3": "hold"})
        self.assertEqual(self.by_unit(out)["step2"]["reason_codes"], ["gate-pending"])
        nxt = self.steer(self.plan(), {"step1": ok()})
        self.assertEqual(self.actions(nxt)["step2"], "proceed")
        self.assertEqual(self.actions(nxt)["step3"], "hold")

    def test_a_failing_gate_stops_the_chain_and_asks_for_a_human(self) -> None:
        out = self.steer(self.plan(), {"step1": ok(), "step2": failed(2)})
        self.assertEqual(self.by_unit(out)["step2"]["action"], "escalate")
        self.assertEqual(self.by_unit(out)["step3"]["reason_codes"], ["gate-failed"])
        self.assertEqual(out["session"]["verdict"], "await-human")

    def test_a_failed_step_retries_with_no_pool_worker(self) -> None:
        out = self.steer(self.plan(), {"step1": failed(1, "plan drifted")})
        retry = self.by_unit(out)["step1"]
        self.assertEqual((retry["action"], retry["fresh_worker"]), ("retry", True))
        self.assertEqual(retry["evidence"], ["plan drifted"])


class PurityAndValidationTests(Base):
    def test_steering_is_pure_and_deterministic(self) -> None:
        plan = {"pool_size": 3, "units": [unit("u1", "alpha"), unit("u2", "beta")]}
        results = {"u1": failed(1)}
        snapshot = copy.deepcopy((plan, results))
        first = self.steer(plan, results)
        second = self.steer(copy.deepcopy(plan), copy.deepcopy(results))
        self.assertEqual(json.dumps(first, sort_keys=True),
                         json.dumps(second, sort_keys=True))
        self.assertEqual((plan, results), snapshot)

    def test_breaker_must_be_an_object_with_a_known_state(self) -> None:
        plan = {"pool_size": 2, "units": [unit("u1", "alpha")]}
        bad: object
        for bad in (True, [], "open", {}, {"state": "weird"}, {"state": None}, 5):
            with self.subTest(breaker=bad), self.assertRaises(ss.SteerError):
                self.steer(plan, breaker=bad)
        for good in (None, {"state": "closed"}, {"state": "half_open"}):
            self.steer(plan, breaker=good)

    def test_invalid_input_is_refused(self) -> None:
        plan = {"pool_size": 2, "units": [unit("u1", "alpha")]}
        cases: list[tuple[Any, Any, Any, Any]] = [
            ({"units": "x"}, None, None, None),
            ({"pool_size": 0, "units": []}, None, None, None),
            ({"pool_size": 10 ** 12, "units": []}, None, None, None),
            ({"pool_size": 2, "units": [unit("U 1", "a")]}, None, None, None),
            ({"pool_size": 2, "units": [unit("u1", "a"), unit("u1", "b")]},
             None, None, None),
            ({"pool_size": 2, "units": [unit("u1", "a", status="weird")]},
             None, None, None),
            (plan, {"zz": ok()}, None, None),
            (plan, {"u1": {"status": "weird"}}, None, None),
            (plan, {"u1": {"status": "failed", "attempts": 0}}, None, None),
            (plan, {"u1": {"status": "ok", "attempts": True}}, None, None),
            (plan, None, [{"action": "explode"}], None),
            (plan, None, [{"action": "pin", "unit": "u1"}], None),
            (plan, None, [{"action": "skip", "unit": "u1", "by": ""}], None),
            (plan, None, None, {"max_retries": 9}),
            (plan, None, None, {"halt_failure_ratio": 0}),
            (plan, None, None, {"min_settled": True}),
            (plan, None, None, {"surprise": 1}),
        ]
        for case_plan, results, overrides, policy in cases:
            with self.subTest(results=results, overrides=overrides, policy=policy), \
                    self.assertRaises(ss.SteerError):
                self.steer(case_plan, results, overrides=overrides, policy=policy)


class RecordTests(Base):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.plan = {"pool_size": 3, "units": [unit("u1", "alpha"),
                                               unit("u2", "beta", 1, 2)]}

    def test_decisions_land_in_the_fabric_once_and_explain_reads_them_back(self) -> None:
        out = self.steer(self.plan, {"u1": failed(1, "exit 1"),
                                     "u2": {"status": "running"}}, scope="run1")
        first = ss.record(self.repo, "run1", out)
        second = ss.record(self.repo, "run1", out)
        self.assertEqual((first["published"], first["duplicates"]), (1, 0))
        self.assertEqual((second["published"], second["duplicates"]), (0, 1))
        history = ss.explain(self.repo, "run1")
        self.assertEqual(history["total"], 1)
        row = history["decisions"][0]
        self.assertEqual((row["unit"], row["data"]["action"]), ("u1", "retry"))
        self.assertTrue(row["data"]["fresh_worker"])
        pending = fabric.pending(self.repo, "run1")["pending"]
        self.assertEqual([e["kind"] for e in pending], ["decision"])

    def test_the_same_decision_at_a_new_progress_point_is_a_new_entry(self) -> None:
        plan = {"pool_size": 3, "units": [unit("u1", "alpha"), unit("u2", "beta", 1, 2),
                                          unit("u3", "alpha", 2, 1)]}
        ss.record(self.repo, "run2", self.steer(plan, {}, scope="run2"))
        later = self.steer(plan, {"u2": ok()}, scope="run2")
        out = ss.record(self.repo, "run2", later)
        held = [e for e in fabric.query(self.repo, "run2")["entries"]
                if e["unit"] == "u3"]
        self.assertEqual(len(held), 2)
        self.assertGreaterEqual(out["published"], 1)

    def test_long_override_text_does_not_abort_recording(self) -> None:
        out = self.steer(self.plan, scope="r4", overrides=[
            {"action": "skip", "unit": "u1", "by": "\u00e9" * 900,
             "note": "\u00e9" * 3000}])
        self.assertEqual(ss.record(self.repo, "r4", out)["published"], 2)

    def test_every_free_text_field_at_its_largest_still_records(self) -> None:
        long = "\u00e9" * 3000
        names = [c * 41 for c in "abc"]
        retry = self.steer(self.plan, {"u1": failed(1, long)}, scope="r5",
                           overrides=[{"action": "retry", "unit": "u1",
                                       "by": long, "note": long}])
        spent = self.steer(
            self.plan, {"u1": failed(2, long)}, scope="r6",
            alternatives_for=lambda unit, current: [
                {"tool": name, "score": 0.123456789} for name in names])
        for scope, out in (("r5", retry), ("r6", spent)):
            self.assertGreaterEqual(
                ss.record(self.repo, scope, out)["published"], 1)

    def test_explain_filters_by_unit(self) -> None:
        out = self.steer(self.plan, {"u1": failed(1), "u2": failed(1)}, scope="r3")
        ss.record(self.repo, "r3", out)
        self.assertEqual({r["unit"] for r in ss.explain(self.repo, "r3",
                                                        unit="u2")["decisions"]},
                         {"u2"})


class AlternativesTests(Base):
    def test_alternatives_are_ranked_bindable_and_exclude_the_failed_tool(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo, registry = sup.make_repo(Path(tmp.name), {"perf-issue": 1,
                                                        "refactor": 1})
        registry["tools"].append(sup.fixture_tool("trace-forensics", []))
        alts = ss.make_alternatives(repo, registry)
        row = {"id": "u1", "task": "perf issue slow refactor of the hot path",
               "tool": "perf-issue"}
        got = alts(row, "perf-issue")
        names = [a["tool"] for a in got]
        self.assertNotIn("perf-issue", names)
        self.assertNotIn("trace-forensics", names)
        self.assertEqual(names, [n for n in names if n == "refactor"])
        self.assertTrue(all(a["score"] >= 2 for a in got))
        self.assertEqual(alts({"id": "u2", "task": "", "tool": None}, None), [])

    def test_escalation_carries_alternatives_from_the_supplied_ranker(self) -> None:
        plan = {"pool_size": 2, "units": [unit("u1", "alpha")]}
        out = self.steer(plan, {"u1": failed(2)}, alternatives_for=lambda u, t: [
            {"tool": "beta", "score": 7}, {"tool": "g1", "score": 5},
            {"tool": "g2", "score": 4}, {"tool": "g3", "score": 3}])
        self.assertEqual(len(self.by_unit(out)["u1"]["alternatives"]),
                         ss.MAX_ALTERNATIVES)


class LaneTests(Base):
    """A stack step with lanes: its units share a wave and run side by side."""

    def plan(self) -> dict[str, Any]:
        return {"pool_size": 3, "sequential": True, "units": [
            unit("step1", "investigate", 1, 1),
            unit("step1-l1", "trace-forensics", 1, 2),
            unit("step1-l2", "runtime-forensics", 1, 3),
            unit("step2", "ralph-debug", 2, None)]}

    def test_lanes_start_together_and_the_next_step_waits_for_all_of_them(self) -> None:
        out = self.steer(self.plan())
        acts = self.actions(out)
        self.assertEqual((acts["step1"], acts["step1-l1"], acts["step1-l2"]),
                         ("proceed", "proceed", "proceed"))
        self.assertEqual(acts["step2"], "hold")
        part = self.steer(self.plan(), {"step1": ok(), "step1-l1": ok(),
                                        "step1-l2": {"status": "running"}})
        self.assertEqual(self.actions(part)["step2"], "hold")
        done = self.steer(self.plan(), {"step1": ok(), "step1-l1": ok(), "step1-l2": ok()})
        self.assertEqual(self.actions(done)["step2"], "proceed")

    def test_a_failed_lane_retries_while_its_siblings_keep_their_results(self) -> None:
        out = self.steer(self.plan(), {"step1": ok(), "step1-l1": failed(1, "no trace"),
                                       "step1-l2": ok()})
        decisions = self.by_unit(out)
        self.assertEqual(decisions["step1-l1"]["action"], "retry")
        self.assertNotEqual(decisions["step1-l1"]["worker"], 2)
        self.assertEqual(decisions["step1-l2"]["action"], "accept")
        self.assertEqual(decisions["step2"]["action"], "hold")

    def test_an_exhausted_lane_stops_the_chain(self) -> None:
        out = self.steer(self.plan(), {"step1": ok(), "step1-l1": failed(2),
                                       "step1-l2": ok()})
        self.assertEqual(self.by_unit(out)["step1-l1"]["action"], "escalate")
        self.assertEqual(self.by_unit(out)["step2"]["reason_codes"], ["gate-failed"])
        self.assertEqual(out["session"]["verdict"], "await-human")

    def test_the_real_stack_expands_into_lane_units_on_distinct_workers(self) -> None:
        stack_mod = ss._load_sibling("workflow_stack")
        plan, _ = ss.plan_from_stack(REPO, "parallel-diagnosis", "2026-12-17T00:00:00Z")
        ids = [u["id"] for u in plan["units"]]
        self.assertEqual(ids, ["step1", "step1-l1", "step1-l2", "step2", "step3", "step4"])
        wave1 = [u for u in plan["units"] if u["wave"] == 1]
        self.assertEqual([u["tool"] for u in wave1],
                         ["investigate", "trace-forensics", "runtime-forensics"])
        self.assertEqual(sorted(u["worker"] for u in wave1), [1, 2, 3])
        self.assertEqual(len({u["workbooks"][0] for u in wave1}), 3)
        self.assertEqual(plan["pool_size"], 3)
        self.assertIsNotNone(stack_mod)
        out = ss.steer(plan, {}, scope="stk")
        self.assertEqual(out["start"], ["step1", "step1-l1", "step1-l2"])

    def test_single_lane_stacks_are_unchanged(self) -> None:
        plan, _ = ss.plan_from_stack(REPO, "plan-build-ship", "2026-12-17T00:00:00Z")
        self.assertEqual((plan["pool_size"], [u["worker"] for u in plan["units"]]),
                         (1, [None, None, None, None]))


class StackIntegrationTests(unittest.TestCase):
    def make_repo(self, breaker: dict[str, Any] | None=None) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name)
        build_stack_repo(repo)
        if breaker:
            stack_mod = ss._load_sibling("workflow_stack")
            state = stack_mod.initial_state("plan-build-ship")
            state.update(breaker)
            stack_mod.save_breaker(repo / stack_mod.STATE_REL, "plan-build-ship",
                                   state)
        return repo

    def test_real_stack_becomes_a_sequential_plan_with_the_breaker_view(self) -> None:
        repo = self.make_repo()
        plan, breaker = ss.plan_from_stack(repo, "plan-build-ship",
                                           "2026-12-17T00:00:00Z")
        self.assertTrue(plan["sequential"])
        self.assertEqual([u["tool"] for u in plan["units"]],
                         ["plan-forge", "execute-wave", "verify-uat", "ci-ship"])
        self.assertEqual(breaker["state"], "closed")
        out = ss.steer(plan, {"step1": ok()}, scope="stk", breaker=breaker)
        acts = {d["unit"]: d["action"] for d in out["decisions"]}
        self.assertEqual(acts["step2"], "proceed")
        self.assertEqual(acts["step3"], "hold")

    def test_an_open_stack_breaker_halts_until_the_cooldown_passes(self) -> None:
        repo = self.make_repo({"state": "open", "opened_at": "2026-12-17T00:00:00Z",
                               "consecutive_failures": 2, "trips": 1})
        _, breaker = ss.plan_from_stack(repo, "plan-build-ship",
                                        "2026-12-17T00:10:00Z")
        self.assertEqual(breaker["state"], "open")
        plan, _ = ss.plan_from_stack(repo, "plan-build-ship",
                                     "2026-12-17T00:10:00Z")
        self.assertEqual(ss.steer(plan, {}, scope="stk",
                                  breaker=breaker)["session"]["verdict"], "halt")
        _, later = ss.plan_from_stack(repo, "plan-build-ship",
                                      "2026-12-17T03:00:00Z")
        self.assertEqual(later["state"], "closed")

    def test_unknown_stack_is_a_steer_error(self) -> None:
        with self.assertRaises(ss.SteerError):
            ss.plan_from_stack(self.make_repo(), "no-such-stack",
                               "2026-12-17T00:00:00Z")


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def write(self, name: str, payload: object) -> str:
        path = self.tmp / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        return str(path)

    def run_cli(self, *argv: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPT), *argv], cwd=REPO,
                              capture_output=True, text=True)

    def test_exit_codes_follow_the_session_verdict(self) -> None:
        plan = self.write("plan.json", {"pool_size": 3, "units": [
            unit("u1", "perf-issue"), unit("u2", "refactor", 1, 2)]})
        cont = self.run_cli("steer", "--plan", plan, "--scope", "c")
        self.assertEqual(cont.returncode, 0, cont.stderr)
        res = self.write("res.json", {"u1": failed(2), "u2": ok()})
        wait = self.run_cli("steer", "--plan", plan, "--scope", "c",
                            "--results", res)
        self.assertEqual(wait.returncode, 1, wait.stderr)
        self.assertEqual(json.loads(wait.stdout)["escalations"], ["u1"])
        brk = self.write("brk.json", {"state": "open"})
        halt = self.run_cli("steer", "--plan", plan, "--scope", "c",
                            "--breaker", brk)
        self.assertEqual(halt.returncode, 3)
        for argv in (("steer", "--plan", "/no/such", "--scope", "c"),
                     ("steer", "--plan", plan, "--scope", "../x"),
                     ("steer", "--plan", plan, "--scope", "c", "--policy",
                      '{"max_retries": 99}'), ()):
            self.assertEqual(self.run_cli(*argv).returncode, 2, argv)

    def test_unreadable_or_invalid_registry_exits_2_not_a_traceback(self) -> None:
        plan = self.write("plan.json", {"pool_size": 2, "units": [unit("u1", "perf-issue")]})
        bad = self.tmp / "bad-registry.json"
        bad.write_text("{not json", encoding="utf-8")
        for registry in ("/no/such/registry.json", str(bad)):
            proc = self.run_cli("steer", "--plan", plan, "--scope", "c",
                                "--registry", registry)
            self.assertEqual(proc.returncode, 2, (registry, proc.stderr))
            self.assertNotIn("Traceback", proc.stderr)
            self.assertIn("registry unreadable", proc.stderr)

    def test_a_non_object_breaker_file_exits_2_not_a_traceback(self) -> None:
        plan = self.write("plan.json", {"pool_size": 2, "units": [unit("u1", "perf-issue")]})
        body: object
        for body in (True, [], {"state": "weird"}):
            brk = self.write("brk.json", body)
            proc = self.run_cli("steer", "--plan", plan, "--scope", "c",
                                "--breaker", brk)
            self.assertEqual(proc.returncode, 2, (body, proc.stderr))
            self.assertNotIn("Traceback", proc.stderr)

    def test_worker_slots_are_bounded_like_the_fabric_workers(self) -> None:
        for worker in (0, -5, ss.MAX_POOL_SIZE + 1, 10 ** 12):
            with self.subTest(worker=worker), \
                    self.assertRaisesRegex(ss.SteerError, "worker must be"):
                ss.steer({"units": [unit("u1", "a", worker=worker)]},
                         scope="t")
        top = ss.MAX_POOL_SIZE
        ss.steer({"pool_size": top, "units": [unit("u1", "a", worker=top)]},
                 scope="t")

    def test_recording_wrong_typed_leftovers_never_tracebacks(self) -> None:
        # A parked reason of any type is only text; a tool name the fabric
        # rejects is a FabricError, which the CLI reports with exit 2.
        parked = unit("u1", "perf-issue", status="parked", reason=["x" * 5000])
        for name, row, code in (("p.json", parked, 1),
                                ("t.json", unit("u1", "Not A Tool"), 2)):
            with self.subTest(plan=name):
                plan = self.write(name, {"units": [row]})
                proc = self.run_cli("steer", "--plan", plan, "--scope", name,
                                    "--record", "--repo", str(self.tmp))
                self.assertEqual(proc.returncode, code, proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)

    def test_the_pool_bound_admits_every_planner_width(self) -> None:
        self.assertLessEqual(ss._load_sibling("workpool_plan").POOL_MAX,
                             ss.MAX_POOL_SIZE)
        self.assertLessEqual(1 + ss._load_sibling("workflow_stack").MAX_LANES,
                             ss.MAX_POOL_SIZE)

    def test_wrong_typed_input_is_a_steer_error_and_exits_2(self) -> None:
        good = unit("u1", "perf-issue")
        bad_units: list[dict[str, Any]] = [{"wave": "2"}, {"worker": "1"}, {"wave": True}, {"tool": 5},
                     {"task": 5}, {"workbooks": True}, {"workbooks": [1]}]
        for extra in bad_units:
            with self.subTest(extra=extra), self.assertRaises(ss.SteerError):
                ss.steer({"units": [dict(good, **extra),
                                    unit("u2", "refactor")]}, scope="t")
        for extra in ({"unit": []}, {"unit": "u1", "note": ["x"]},
                      {"unit": "u1", "tool": 5}):
            with self.subTest(override=extra), self.assertRaises(ss.SteerError):
                ss.steer({"units": [good]}, scope="t",
                         overrides=[{"action": "skip", **extra}])
        plan = self.write("plan.json", {"units": [dict(good, wave="2"),
                                                  unit("u2", "refactor")]})
        proc = self.run_cli("steer", "--plan", plan, "--scope", "c")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("wave", json.loads(proc.stderr)["error"])

    def test_from_stack_plans_against_the_given_registry(self) -> None:
        repo = self.tmp / "stackrepo"
        repo.mkdir()
        build_stack_repo(repo)
        registry = json.loads((repo / "omp-plugin" / "registry" / "tools.json")
                              .read_text(encoding="utf-8"))
        registry["tools"] = [t for t in registry["tools"]
                             if t["name"] != "ci-ship"]
        trimmed = self.write("trimmed.json", registry)
        proc = self.run_cli("from-stack", "--stack", "plan-build-ship",
                            "--scope", "c", "--now", "2026-12-17T00:00:00Z",
                            "--registry", trimmed, "--repo", str(repo))
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("ci-ship", proc.stderr)

    def test_from_stack_validates_pins_against_the_registry(self) -> None:
        repo = self.tmp / "stackrepo"
        repo.mkdir()
        build_stack_repo(repo)
        overrides = self.write("ov.json", [
            {"action": "pin", "unit": "step1", "tool": "no-such-tool"}])
        proc = self.run_cli("from-stack", "--stack", "plan-build-ship", "--scope", "c",
                            "--now", "2026-12-17T00:00:00Z", "--overrides", overrides,
                            "--repo", str(repo))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        refused = [d for d in out["decisions"] if d["action"] == "refused"]
        self.assertEqual([d["reason_codes"] for d in refused], [["unknown-tool"]])
        step1 = [d for d in out["decisions"] if d["unit"] == "step1"
                 and d["action"] != "refused"]
        self.assertEqual({d["tool"] for d in step1}, {"plan-forge"})

    def test_record_then_explain_through_the_cli(self) -> None:
        plan = self.write("plan.json", {"pool_size": 2, "units": [
            unit("u1", "perf-issue")]})
        res = self.write("res.json", {"u1": failed(1, "exit 1")})
        repo = self.tmp / "repo"
        repo.mkdir()
        rec = self.run_cli("steer", "--plan", plan, "--scope", "c2", "--results",
                           res, "--repo", str(repo), "--record")
        self.assertEqual(rec.returncode, 0, rec.stderr)
        self.assertEqual(json.loads(rec.stdout)["recorded"]["published"], 1)
        exp = self.run_cli("explain", "--scope", "c2", "--repo", str(repo))
        self.assertEqual(json.loads(exp.stdout)["total"], 1)

    def test_self_test_passes(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
