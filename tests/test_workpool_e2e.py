"""Ten-subagent pool end to end (v15 phases 62-64).

REAL planner -> fan-out dispatch/join (runner records, events) -> memory
fabric -> session steering -> memory_bridge capsule, against a fixture
registry whose ten subcommands each own a different workbook (one owns two).
Covers the partial-failure and conflict cases.
Run: python3 -m unittest tests.test_workpool_e2e
"""

import importlib.util
import json
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import multiwb_support as sup  # noqa: E402

SCRIPTS = sup.REPO_ROOT / "omp-plugin" / "scripts"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"e2e_{name}", SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


wp = load("workpool_plan")
fd = wp.fanout
mf = load("memory_fabric")
ss = load("session_steer")
SCOPE = "pool-e2e"


class TenAgentPool(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        spec = {f"tool{i}": 1 for i in range(9)}
        spec["dual"] = 2
        self.repo, self.registry = sup.make_repo(self.tmp / "repo", spec)
        self.done_dir = self.tmp / "done"
        self.done_dir.mkdir()
        # Repeats of tool0/tool1 sit INSIDE the first ten so the planner, not
        # input order, has to keep each wave to one unit per subcommand.
        self.units = [self.unit("u0", "tool0"), self.unit("u1", "tool1"),
                      self.unit("u10", "tool0"), self.unit("u2", "tool2"),
                      self.unit("u11", "tool1")]
        self.units += [self.unit(f"u{i}", f"tool{i}") for i in range(3, 9)]
        self.units.append(self.unit("u9", "dual", legs=2))

    def unit(self, uid: str, tool: str, legs: int=1) -> dict[str, Any]:
        command = f"test -f {shlex.quote(str(self.done_dir / uid))}"
        return {"id": uid, "task": f"subtask {uid}", "tool": tool,
                "verify": command if legs == 1 else [command] * legs}

    def work(self, *uids: str) -> None:
        for uid in uids:
            (self.done_dir / uid).write_text("done\n", encoding="utf-8")

    def dispatch_bound(self, assignment: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        code, out = fd.dispatch(self.repo, self.registry, assignment)
        bound = [u for u in out["units"] if u["status"] == "bound"]
        return out, bound

    def join(self, out: dict[str, Any], bound: list[dict[str, Any]]) -> tuple[int, dict[str, Any]]:
        fid = out["fanout_id"]
        joined: tuple[int, dict[str, Any]] = fd.join(self.repo, self.registry, fid,
                                          sup.results_for(fid, bound, self.registry))
        return joined

    def run_state(self, run_id: str) -> str:
        record, _ = fd.runner.find_run(self.repo, run_id)
        status: str = record["status"]
        return status

    def test_pool_runs_ten_subcommands_with_a_failure_a_conflict_and_a_retry(self) -> None:
        # -- plan: ten different subcommands/workbooks side by side, two later
        _, plan = wp.plan_pool(self.repo, self.registry,
                               {"goal": "ship it", "units": self.units})
        self.assertEqual([len(w["units"]) for w in plan["waves"]], [10, 2])
        first = [u for u in plan["units"] if u["wave"] == 1]
        self.assertEqual(len({u["tool"] for u in first}), 10)
        self.assertEqual(len({tuple(u["workbooks"]) for u in first}), 10)
        self.assertEqual(len({u["worker"] for u in first}), 10)
        by_id = {u["id"]: u for u in plan["units"]}
        self.assertEqual(len(by_id["u9"]["workbooks"]), 2)
        self.assertTrue(by_id["u10"]["affinity"] and by_id["u11"]["affinity"])
        self.assertEqual(by_id["u10"]["worker"], by_id["u0"]["worker"])
        wave1, wave2 = (row["assignment"] for row in plan["assignments"])

        # -- wave 1: ten recorded runs, one per subcommand
        out1, bound1 = self.dispatch_bound(wave1)
        self.assertEqual(out1["bound"], 10)
        self.assertEqual(len({u["run_id"] for u in bound1}), 10)
        self.assertEqual(mf.sync_events(self.repo, SCOPE, out1["fanout_id"])["published"], 10)

        # -- conflict: wave 2 cannot start while its subcommands are live, and
        #    steering reaches the same verdict from the observed state
        out2, _ = self.dispatch_bound(wave2)
        self.assertEqual(out2["bound"], 0)
        reasons = [u["reason"] for u in out2["units"]]
        self.assertTrue(all("same-tool live holder" in r for r in reasons), reasons)
        running = {u["id"]: {"status": "running"} for u in first}
        early = ss.steer(plan, running, scope=SCOPE)
        held = {d["unit"]: d for d in early["decisions"] if d["action"] == "hold"}
        self.assertEqual(sorted(held), ["u10", "u11"])
        self.assertTrue(all(d["reason_codes"] == ["same-tool-predecessor"]
                            for d in held.values()))
        self.assertEqual(early["start"], [])

        # -- partial failure: u3's worker did not finish; siblings are kept
        self.work(*[f"u{i}" for i in range(12) if i != 3])
        joined = self.join(out1, bound1)
        status = {u["id"]: u["status"] for u in joined[1]["units"]}
        self.assertEqual(status["u3"], "refused")
        self.assertEqual(sum(1 for s in status.values() if s == "done"), 9)
        runs = {u["id"]: u["run_id"] for u in bound1}
        self.assertEqual(self.run_state(runs["u3"]), "selected")
        self.assertTrue(all(self.run_state(run) == "done"
                            for uid, run in runs.items() if uid != "u3"))

        # -- fabric: the failure is on record and surfaces as an open loop
        mf.sync_events(self.repo, SCOPE, out1["fanout_id"])
        info = mf.export_capsule(self.repo, SCOPE)
        self.assertEqual(info["open_loops"], 1)
        capsule = json.loads(subprocess.run(
            [sys.executable, str(SCRIPTS / "memory_bridge.py"), "--repo",
             str(self.repo), "--capsule"], capture_output=True, text=True).stdout)
        self.assertTrue(any("u3" in loop for loop in capsule["capsule"]["open_loops"]))
        brief = mf.brief(self.repo, [SCOPE], tool="tool3",
                         workbooks=by_id["u3"]["workbooks"])
        self.assertIn("tool3 failed", brief["entries"][0]["text"])

        # -- steering: retry u3 on a fresh worker, release the deferred wave
        results: dict[str, dict[str, object]] = {uid: ({"status": "ok"} if s == "done" else
                         {"status": "failed", "attempts": 1,
                          "reason": next(u["reason"] for u in joined[1]["units"]
                                         if u["id"] == uid)})
                   for uid, s in status.items()}
        steered = ss.steer(plan, results, scope=SCOPE)
        decisions = {d["unit"]: d for d in steered["decisions"]}
        self.assertEqual(decisions["u3"]["action"], "retry")
        self.assertTrue(decisions["u3"]["fresh_worker"])
        self.assertNotEqual(decisions["u3"]["worker"], by_id["u3"]["worker"])
        self.assertIn("predicate exit 1", decisions["u3"]["evidence"][0])
        self.assertEqual(decisions["u10"]["action"], "proceed")
        self.assertEqual(decisions["u11"]["action"], "proceed")
        self.assertEqual(steered["session"]["verdict"], "continue")
        ss.record(self.repo, SCOPE, steered)

        # -- retry: the fresh worker finishes, the re-join settles only u3
        self.work("u3")
        rejoined = self.join(out1, bound1)
        again = {u["id"]: u["status"] for u in rejoined[1]["units"]}
        self.assertTrue(all(s == "done" for s in again.values()), again)
        self.assertEqual(self.run_state(runs["u3"]), "done")
        events = fd._emit_module.read_log(self.repo, out1["fanout_id"])["events"]
        succeeded = [e["unit_id"] for e in events if e["type"] == "unit.succeeded"]
        self.assertEqual(sorted(succeeded), sorted(runs))
        mf.sync_events(self.repo, SCOPE, out1["fanout_id"])
        self.assertEqual(mf.export_capsule(self.repo, SCOPE)["open_loops"], 0)

        # -- wave 2 now dispatches and verifies; the pool is done
        out2b, bound2 = self.dispatch_bound(wave2)
        self.assertEqual(out2b["bound"], 2)
        self.assertTrue(all(u["status"] == "done"
                            for u in self.join(out2b, bound2)[1]["units"]))
        final = ss.steer(plan, {u["id"]: {"status": "ok"} for u in plan["units"]},
                         scope=SCOPE)
        self.assertEqual(final["session"]["verdict"], "done")
        history = ss.explain(self.repo, SCOPE)["decisions"]
        self.assertTrue(any(d["data"]["action"] == "retry" and d["unit"] == "u3"
                            for d in history))


if __name__ == "__main__":
    unittest.main()
