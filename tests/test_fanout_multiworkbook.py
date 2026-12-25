"""Multi-workbook fan-out units (phase 44): binding, briefs, verify shape, join.

Uses the REAL runner/fanout_dispatch against fixture registries in temp repos.
Run: python3 -m unittest tests.test_fanout_multiworkbook
"""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING, Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import multiwb_support as sup  # noqa: E402

if TYPE_CHECKING:
    import fanout_dispatch as fd
    import runner
else:
    fd = sup.load_fanout()
    runner = fd.runner
ASSIGN_HEADER = "Assignments (run in order, one workbook each):"


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.log = self.tmp / "log.txt"

    def repo_for(self, spec: dict[str, int]) -> Path:
        repo = self.tmp / f"repo{len(list(self.tmp.glob('repo*')))}"
        repo.mkdir()
        self.repo, self.registry = sup.make_repo(repo, spec)
        return self.repo

    def unit(self, uid: str, tool: str, verify: str | list[str] | None) -> dict[str, Any]:
        return {"id": uid, "task": f"do {uid}", "tool": tool, "verify": verify}

    def dispatch(self, units: list[dict[str, Any]]) -> tuple[int, dict[str, Any]]:
        return fd.dispatch(self.repo, self.registry, {"goal": "g", "units": units})

    def records(self) -> list[Path]:
        return list(self.repo.glob(".gsd/*/runs/*.json"))

    def ran(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").split() if self.log.exists() else []

    def manifest_path(self, fid: str) -> Path:
        return self.repo / ".gsd" / "fanout-dispatch" / fid / "manifest.json"

    def join(
        self, out: dict[str, Any], results: dict[str, Any] | None = None
    ) -> tuple[int, dict[str, Any]]:
        results = results or sup.results_for(out["fanout_id"], out["units"], self.registry)
        return fd.join(self.repo, self.registry, out["fanout_id"], results)

    def status(self, unit: dict[str, Any]) -> object:
        return runner.find_run(self.repo, unit["run_id"])[0]["status"]


class TestBinding(Case):
    def test_three_workbook_tool_binds_with_isolated_briefs(self) -> None:
        self.repo_for({"tool-a": 3})
        code, out = self.dispatch([self.unit("u1", "tool-a", None)])
        self.assertEqual(code, 0)
        u = out["units"][0]
        wbs = self.registry["tools"][0]["verification"]["playbooks"]
        manifest = json.loads(self.manifest_path(out["fanout_id"]).read_text("utf-8"))
        for src in (u, manifest["units"][0]):
            self.assertEqual(src["workbooks"], wbs)
            self.assertIsNone(src["workbook"])
            self.assertIsNone(src["assignment"])
            self.assertEqual(len(src["assignments"]), 3)
        base = f".gsd/fanout-dispatch/{out['fanout_id']}/unit-u1"
        self.assertEqual(u["assignments"],
                         [f"{base}.workbook-{i}.assignment.md" for i in (1, 2, 3)])
        for i, rel in enumerate(u["assignments"], 1):
            text = (self.repo / rel).read_text("utf-8")
            self.assertIn(sup.marker("tool-a", i), text)
            self.assertIn(f"Workbook: {wbs[i - 1]} ({i} of 3)", text)
            for j in (1, 2, 3):
                if j != i:
                    self.assertNotIn(sup.marker("tool-a", j), text)
        kickoff = (self.repo / u["kickoff"]).read_text("utf-8")
        self.assertEqual(kickoff.splitlines()[0], fd.KICKOFF_LINE1)
        tail = kickoff.split(ASSIGN_HEADER + "\n", 1)[1]
        self.assertEqual(tail.splitlines(),
                         [f"  {i}. {rel}" for i, rel in enumerate(u["assignments"], 1)])

    def test_verify_shape_must_match_workbook_count(self) -> None:
        reason = "tool tool-a has 3 workbooks: verify must be a list of 3 predicates"
        for verify in ("exit 0", ["exit 0", "exit 0"], ["exit 0"] * 4):
            with self.subTest(verify=verify):
                self.repo_for({"tool-a": 3})
                _, out = self.dispatch([self.unit("u1", "tool-a", verify)])
                self.assertEqual(out["units"][0]["status"], "parked")
                self.assertEqual(out["units"][0]["reason"], reason)
                self.assertEqual(self.records(), [])
        self.repo_for({"tool-a": 3})
        _, out = self.dispatch([self.unit("u1", "tool-a", ["exit 0"] * 3)])
        self.assertEqual(out["units"][0]["status"], "bound")

    def test_non_steps_leg_and_missing_file_park(self) -> None:
        self.repo_for({"tool-a": 1})
        routing = self.repo / "omp-plugin/docs/workbook-routing.md"
        routing.parent.mkdir(parents=True)
        routing.write_text("routing\n", encoding="utf-8")
        legs = self.registry["tools"][0]["verification"]["playbooks"]
        legs.append("omp-plugin/docs/workbook-routing.md")
        _, out = self.dispatch([self.unit("u1", "tool-a", None)])
        self.assertEqual(out["units"][0]["status"], "parked")
        self.assertIn("declares a non-steps playbook leg", out["units"][0]["reason"])
        self.assertEqual(self.records(), [])
        self.repo_for({"tool-b": 2})
        missing = self.registry["tools"][0]["verification"]["playbooks"][1]
        (self.repo / missing).unlink()
        _, out = self.dispatch([self.unit("u1", "tool-b", None)])
        self.assertEqual(out["units"][0]["status"], "parked")
        self.assertIn(f"workbook leg {missing} does not resolve",
                      out["units"][0]["reason"])
        self.assertEqual(self.records(), [])


class TestJoin(Case):
    def bound(
        self, verify_for: str | list[str] | None, k: int = 3, tool: str = "tool-a"
    ) -> dict[str, Any]:
        self.repo_for({tool: k})
        _, out = self.dispatch([self.unit("u1", tool, verify_for)])
        self.assertEqual(out["units"][0]["status"], "bound")
        return out

    def test_all_pass_runs_predicates_in_order(self) -> None:
        out = self.bound(sup.predicates(self.log, "p", 3))
        code, jout = self.join(out)
        self.assertEqual(code, 0)
        self.assertEqual(self.ran(), ["p.1", "p.2", "p.3"])
        res = jout["units"][0]
        self.assertEqual(res["status"], "done")
        self.assertEqual([(s["workbook"], s["ok"]) for s in res["steps"]],
                         [(wb, True) for wb in out["units"][0]["workbooks"]])
        self.assertEqual(self.status(out["units"][0]), "done")

    def test_failing_middle_predicate_refuses_without_short_circuit(self) -> None:
        out = self.bound(sup.predicates(self.log, "p", 3, failing={2}))
        u = out["units"][0]
        before = runner.find_run(self.repo, u["run_id"])[0]
        code, jout = self.join(out)
        self.assertEqual(code, 1)
        res = jout["units"][0]
        self.assertEqual(res["status"], "refused")
        self.assertEqual(self.ran(), ["p.1", "p.2", "p.3"])
        self.assertEqual([s["ok"] for s in res["steps"]], [True, False, True])
        self.assertEqual([s["workbook"] for s in res["steps"]], u["workbooks"])
        self.assertRegex(res["reason"], "^" + re.escape(f"workbook 2/3 {u['workbooks'][1]}:"))
        after = runner.find_run(self.repo, u["run_id"])[0]
        self.assertEqual(after, before)
        self.assertNotIn(after["status"], runner.TERMINAL)
        # predicates swapped after dispatch are refused without running
        mpath = self.manifest_path(out["fanout_id"])
        manifest = json.loads(mpath.read_text("utf-8"))
        manifest["units"][0]["verify"] = sup.predicates(self.log, "q", 3)
        mpath.write_text(json.dumps(manifest), encoding="utf-8")
        code, jout = self.join(out)
        self.assertEqual((code, jout["units"][0]["status"]), (1, "refused"))
        self.assertIn("recorded at dispatch", jout["units"][0]["reason"])
        self.assertEqual(self.ran(), ["p.1", "p.2", "p.3"])
        self.assertEqual(runner.find_run(self.repo, u["run_id"])[0], before)

    def test_rejoin_of_done_unit_runs_no_predicate(self) -> None:
        out = self.bound(sup.predicates(self.log, "p", 3))
        self.assertEqual(self.join(out)[0], 0)
        self.assertEqual(len(self.ran()), 3)
        code, jout = self.join(out)
        self.assertEqual(code, 0)
        self.assertEqual(jout["units"][0]["status"], "done")
        self.assertEqual(len(self.ran()), 3)

    def test_hostile_verdict_command_never_executed(self) -> None:
        out = self.bound(sup.predicates(self.log, "p", 3))
        pwned = self.tmp / "pwned"
        results = sup.results_for(out["fanout_id"], out["units"], self.registry)
        results["results"][0]["verdict"]["checks"][0]["evidence"] = {
            "command": f"touch {pwned}", "exit_code": 0}
        code, _ = self.join(out, results)
        self.assertEqual(code, 0)
        self.assertFalse(pwned.exists())


class TestFiveByFive(Case):
    def run_proof(self, counts: list[int]) -> None:
        spec = {f"tool-{n}": k for n, k in enumerate(counts, 1)}
        self.repo_for(spec)
        units = [self.unit(f"u{n}", f"tool-{n}",
                           sup.predicates(self.log, f"t{n}", k,
                                          failing={k} if n == 3 else ()))
                 for n, k in enumerate(counts, 1)]
        assignment = {"goal": "g", "units": units}
        pcode, plan = fd.plan(self.repo, self.registry, assignment)
        self.assertEqual(pcode, 0)
        code, out = fd.dispatch(self.repo, self.registry, assignment)
        self.assertEqual(code, 0)
        for payload in (plan, out):
            self.assertEqual([u["status"] for u in payload["units"]], ["bound"] * 5)
            self.assertEqual({u["tool"] for u in payload["units"]}, set(spec))
            self.assertEqual([len(u["workbooks"]) for u in payload["units"]], counts)
        all_wbs = [w for u in out["units"] for w in u["workbooks"]]
        self.assertEqual(len(all_wbs), sum(counts))
        self.assertEqual(len(set(all_wbs)), sum(counts))
        self.assertEqual(len(self.records()), 5)
        for u, k in zip(out["units"], counts):
            self.assertEqual(len(u["assignments"]), k)
            self.assertEqual(len(set(u["assignments"])), k)
        code, jout = self.join(out)
        self.assertEqual(code, 1)
        by_id = {r["id"]: r for r in jout["units"]}
        for n, u in enumerate(out["units"], 1):
            self.assertEqual(by_id[u["id"]]["status"], "refused" if n == 3 else "done")
            self.assertEqual(self.status(u), "selected" if n == 3 else "done")
        k3 = counts[2]
        self.assertEqual([s["ok"] for s in by_id["u3"]["steps"]], [True] * (k3 - 1) + [False])
        self.assertEqual([e for e in self.ran() if e.startswith("t3.")],
                         [f"t3.{i}" for i in range(1, k3 + 1)])
        self.assertEqual((jout["done"], jout["refused"]), (4, 1))

    def test_five_tools_one_to_five_workbooks(self) -> None:
        self.run_proof([1, 2, 3, 4, 5])

    def test_five_tools_five_workbooks_each(self) -> None:
        self.run_proof([5, 5, 5, 5, 5])


if __name__ == "__main__":
    unittest.main()
