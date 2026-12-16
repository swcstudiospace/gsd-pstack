"""Stdlib unittest suite for omp-plugin/scripts/fanout_dispatch.py.

Import by path via importlib (mirrors tests/test_catalogue_conformance.py);
all fixtures live in TemporaryDirectory; no network, no clock dependence
in plan/dry-run assertions, no writes outside temp dirs.

Run: python3 -m unittest tests.test_fanout_dispatch
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "fanout_dispatch.py"


def _load():
    spec = importlib.util.spec_from_file_location("fanout_dispatch_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


fd = _load()
runner = fd.runner


def fixture_registry():
    def tool(name, playbook):
        return {
            "name": name, "kind": "task", "suite_entry": None,
            "workflow": f"{name} workflow", "subagent": "single worker",
            "skills": [], "cues": [[rf"\b{name.replace('-', ' ')}\b", 5]],
            "verification": {
                "playbooks": [playbook] if playbook else [],
                "artefacts": [], "done_check": f"{name} done", "ww_task": None},
            "termination": f"{name} terminates", "failure": f"{name} parks",
            "coverage": "covered",
            "entry_point": {"type": "contract",
                            "ref": "omp-plugin/docs/command-suite.md"},
            "state_dir": f".gsd/{name}",
        }
    pb = "plugins/pstack/skills/poteto-mode/playbooks/"
    return {"registry_version": 1, "tools": [
        tool("alpha-fix", pb + "bug-fix.md"),
        tool("beta-build", pb + "feature.md"),
        tool("gamma-watch", pb + "babysit.md"),
        tool("no-leg", None),
        tool("artefact-only", None),
        tool("workbook-select", "omp-plugin/docs/workbook-routing.md"),
    ]}


class FanoutCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
        for wb in ("bug-fix", "feature", "babysit"):
            p = self.repo / "plugins/pstack/skills/poteto-mode/playbooks" / f"{wb}.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"### {wb}\n\n1. Do the {wb} step.\n", encoding="utf-8")
        self.registry = fixture_registry()
        # artefact-only tool: no playbook, one artefact leg
        for t in self.registry["tools"]:
            if t["name"] == "artefact-only":
                t["verification"]["artefacts"] = ["omp-plugin/scripts/x.py"]

    def assignment(self, units=None, goal="ship the thing"):
        return {"goal": goal, "units": units if units is not None else [
            {"id": "u1", "task": "alpha fix the crash", "tool": None, "verify": "exit 0"},
            {"id": "u2", "task": "beta build the feature", "tool": None, "verify": "exit 0"},
            {"id": "u3", "task": "gamma watch the pr", "tool": None, "verify": "exit 0"},
        ]}

    def fdir(self, fanout_id):
        return self.repo / ".gsd" / "fanout-dispatch" / fanout_id


class TestPlan(FanoutCase):
    def test_three_distinct_tools_bind(self):
        code, out = fd.plan(self.repo, self.registry, self.assignment())
        self.assertEqual(code, 0)
        self.assertEqual(out["bound"], 3)
        self.assertEqual(out["parked"], 0)
        self.assertEqual([u["tool"] for u in out["units"]],
                         ["alpha-fix", "beta-build", "gamma-watch"])
        self.assertEqual(len({u["workbook"] for u in out["units"]}), 3)

    def test_plan_is_pure_and_deterministic(self):
        before = sorted(str(p) for p in self.repo.rglob("*"))
        code, first = fd.plan(self.repo, self.registry, self.assignment())
        code2, second = fd.plan(self.repo, self.registry, self.assignment())
        self.assertEqual(code, code2)
        self.assertEqual(json.dumps(first, sort_keys=True),
                         json.dumps(second, sort_keys=True))
        self.assertEqual(before, sorted(str(p) for p in self.repo.rglob("*")))
        self.assertFalse((self.repo / ".gsd").exists())
        self.assertFalse(first["would_persist"])

    def test_explicit_tool_binding(self):
        code, out = fd.plan(self.repo, self.registry, self.assignment(
            [{"id": "e1", "task": "anything at all", "tool": "beta-build"}]))
        self.assertEqual(code, 0)
        self.assertEqual(out["units"][0]["tool"], "beta-build")
        self.assertEqual(out["units"][0]["selection_mode"], "explicit")

    def test_no_leg_tool_parks(self):
        code, out = fd.plan(self.repo, self.registry, self.assignment(
            [{"id": "n1", "task": "no leg work", "tool": "no-leg"}]))
        self.assertEqual(code, 1)
        self.assertEqual(out["units"][0]["status"], "parked")
        self.assertIn("no single steps-playbook", out["units"][0]["reason"])

    def test_artefact_only_tool_parks(self):
        code, out = fd.plan(self.repo, self.registry, self.assignment(
            [{"id": "a1", "task": "artefact only work", "tool": "artefact-only"}]))
        self.assertEqual(code, 1)
        self.assertEqual(out["units"][0]["status"], "parked")

    def test_workbook_select_routing_doc_parks(self):
        code, out = fd.plan(self.repo, self.registry, self.assignment(
            [{"id": "w1", "task": "workbook select pick", "tool": "workbook-select"}]))
        self.assertEqual(code, 1)
        self.assertEqual(out["units"][0]["status"], "parked")

    def test_fallback_parks(self):
        code, out = fd.plan(self.repo, self.registry, self.assignment(
            [{"id": "f1", "task": "frobnicate the widget", "tool": None}]))
        self.assertEqual(code, 1)
        self.assertIn("fallback", out["units"][0]["reason"])

    def test_same_tool_collision_parks_later_unit(self):
        code, out = fd.plan(self.repo, self.registry, self.assignment([
            {"id": "s1", "task": "alpha fix one", "tool": None},
            {"id": "s2", "task": "alpha fix two", "tool": None},
        ]))
        self.assertEqual(code, 1)
        self.assertEqual(out["units"][0]["status"], "bound")
        self.assertEqual(out["units"][1]["status"], "parked")
        self.assertIn("same-tool", out["units"][1]["reason"])

    def test_missing_workbook_file_parks(self):
        (self.repo / "plugins/pstack/skills/poteto-mode/playbooks/bug-fix.md").unlink()
        code, out = fd.plan(self.repo, self.registry, self.assignment(
            [{"id": "m1", "task": "alpha fix crash", "tool": None}]))
        self.assertEqual(code, 1)
        self.assertIn("does not resolve", out["units"][0]["reason"])


class TestDispatch(FanoutCase):
    def test_real_dispatch_records_runs_and_writes_briefs(self):
        code, out = fd.dispatch(self.repo, self.registry, self.assignment())
        self.assertEqual(code, 0)
        self.assertEqual(out["bound"], 3)
        fid = out["fanout_id"]
        self.assertTrue(fd.FANOUT_ID_RE.match(fid))
        self.assertTrue((self.fdir(fid) / "manifest.json").is_file())
        records = list((self.repo / ".gsd").glob("*/runs/*.json"))
        self.assertEqual(len(records), 3)
        tools = {u["tool"] for u in out["units"]}
        self.assertEqual(tools, {"alpha-fix", "beta-build", "gamma-watch"})
        for u in out["units"]:
            self.assertIsNotNone(u["run_id"])
            kickoff = (self.repo / u["kickoff"]).read_text(encoding="utf-8")
            self.assertEqual(kickoff.splitlines()[0], fd.KICKOFF_LINE1)
            assign = (self.repo / u["assignment"]).read_text(encoding="utf-8")
            self.assertIn("verbatim source:", assign)
            self.assertIn("1. Do the", assign)
            self.assertIn(u["run_id"], assign)

    def test_dry_run_zero_writes_and_byte_identical(self):
        code, first = fd.dispatch(self.repo, self.registry, self.assignment(),
                                  dry_run=True)
        self.assertEqual(code, 0)
        self.assertFalse((self.repo / ".gsd").exists())
        self.assertIsNone(first["fanout_id"])
        self.assertTrue(first["would_persist"])
        _, second = fd.dispatch(self.repo, self.registry, self.assignment(),
                                dry_run=True)
        self.assertEqual(json.dumps(first, sort_keys=True),
                         json.dumps(second, sort_keys=True))

    def test_parked_units_create_no_record(self):
        code, out = fd.dispatch(self.repo, self.registry, self.assignment([
            {"id": "p1", "task": "no leg work", "tool": "no-leg"},
            {"id": "p2", "task": "alpha fix ok", "tool": None},
        ]))
        self.assertEqual(code, 1)
        self.assertEqual(out["parked"], 1)
        records = list((self.repo / ".gsd").glob("*/runs/*.json"))
        self.assertEqual(len(records), 1)
        self.assertIsNone(out["units"][0]["run_id"])

    def test_fanout_dir_never_overwritten(self):
        code, out = fd.dispatch(self.repo, self.registry, self.assignment())
        fid = out["fanout_id"]
        # Force a collision by re-using the id through the internal helper.
        existing = self.fdir(fid)
        self.assertTrue(existing.is_dir())
        # A second dispatch mints a new id (no collision); verify the
        # original manifest is untouched.
        before = (existing / "manifest.json").read_bytes()
        fd.dispatch(self.repo, self.registry, self.assignment())
        self.assertEqual((existing / "manifest.json").read_bytes(), before)

    def test_unknown_later_tool_is_atomic_usage_error(self):
        # Regression (Muse F-1, PR #72): an unknown explicit tool in a later
        # unit must be a usage error BEFORE any side effect — no fanout dir,
        # no run records from the earlier valid units.
        before = sorted(str(p) for p in self.repo.rglob("*"))
        with self.assertRaises(fd.FanoutError):
            fd.dispatch(self.repo, self.registry, {"goal": "g", "units": [
                {"id": "ok1", "task": "alpha fix ok", "tool": None},
                {"id": "bad1", "task": "anything", "tool": "no-such-tool"}]})
        self.assertEqual(sorted(str(p) for p in self.repo.rglob("*")), before)
        self.assertFalse((self.repo / ".gsd").exists())


class TestJoin(FanoutCase):
    def _dispatch_three(self):
        code, out = fd.dispatch(self.repo, self.registry, self.assignment())
        self.assertEqual(code, 0)
        return out

    def _pass_results(self, out):
        # Evidence is a command join RE-EXECUTES to exit 0 (prove-it-works),
        # not a self-attested artefact (pre-existing or dispatcher-created).
        return {"fanout_id": out["fanout_id"], "results": [
            {"id": u["id"], "verdict": {
                "leg": u["workbook"], "result": "pass",
                "checks": [{"name": "verify",
                            "evidence": {"command": "exit 0", "exit_code": 0}}]}}
            for u in out["units"]]}

    def test_evidenced_pass_completes_all(self):
        out = self._dispatch_three()
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"],
                             self._pass_results(out))
        self.assertEqual(code, 0)
        self.assertEqual(jout["done"], 3)
        for u in out["units"]:
            rec, _ = runner.find_run(self.repo, u["run_id"])
            self.assertEqual(rec["status"], "done")
            self.assertIsNotNone(rec["verdict"])

    def test_failing_verdict_refused_record_untouched(self):
        out = self._dispatch_three()
        results = self._pass_results(out)
        results["results"][0]["verdict"]["result"] = "fail"
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 1)
        self.assertEqual(jout["refused"], 1)
        self.assertEqual(jout["done"], 2)
        rec, _ = runner.find_run(self.repo, out["units"][0]["run_id"])
        self.assertEqual(rec["status"], "selected")
        self.assertIsNone(rec["verdict"])

    def test_evidence_free_verdict_refused(self):
        out = self._dispatch_three()
        results = self._pass_results(out)
        results["results"][0]["verdict"]["checks"] = [
            {"name": "x", "evidence": {}}]
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 1)
        self.assertEqual(jout["refused"], 1)

    def test_wrong_leg_refused(self):
        out = self._dispatch_three()
        results = self._pass_results(out)
        results["results"][0]["verdict"]["leg"] = "not-a-declared-leg"
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 1)
        self.assertEqual(jout["refused"], 1)

    def test_no_orchestrator_predicate_refused(self):
        # Regression (Muse F-1): a unit without an orchestrator-supplied
        # verification predicate cannot be verified; join refuses it and
        # leaves the record untouched (the verdict author's command is not
        # a trusted execution source).
        code, out = fd.dispatch(self.repo, self.registry, {"goal": "g",
            "units": [{"id": "a1", "task": "alpha fix one", "tool": None}]})
        self.assertEqual(code, 0)
        u0 = out["units"][0]
        results = {"fanout_id": out["fanout_id"], "results": [
            {"id": "a1", "verdict": {
                "leg": u0["workbook"], "result": "pass",
                "checks": [{"name": "v", "evidence": {"command": "exit 0", "exit_code": 0}}]}}]}
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 1)
        self.assertEqual(jout["refused"], 1)
        self.assertIn("no orchestrator verification predicate",
                      jout["units"][0]["reason"])
        rec, _ = runner.find_run(self.repo, u0["run_id"])
        self.assertEqual(rec["status"], "selected")
        self.assertIsNone(rec["verdict"])

    def test_failing_orchestrator_predicate_refused(self):
        # Regression (Muse F-1): a failing orchestrator predicate refuses
        # the unit; record untouched.
        code, out = fd.dispatch(self.repo, self.registry, {"goal": "g",
            "units": [{"id": "a1", "task": "alpha fix one", "tool": None,
                       "verify": "exit 1"}]})
        self.assertEqual(code, 0)
        u0 = out["units"][0]
        results = {"fanout_id": out["fanout_id"], "results": [
            {"id": "a1", "verdict": {
                "leg": u0["workbook"], "result": "pass",
                "checks": [{"name": "v", "evidence": {"command": "exit 0", "exit_code": 0}}]}}]}
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 1)
        self.assertEqual(jout["refused"], 1)
        self.assertIn("predicate exit 1", jout["units"][0]["reason"])
        rec, _ = runner.find_run(self.repo, u0["run_id"])
        self.assertEqual(rec["status"], "selected")
        self.assertIsNone(rec["verdict"])

    def test_verdict_author_command_never_executed(self):
        # Regression (Muse F-1): join executes ONLY the orchestrator
        # predicate, never the verdict author's command. A verdict whose
        # command would fail still completes when the orchestrator
        # predicate passes — proving the author's input is not executed.
        code, out = fd.dispatch(self.repo, self.registry, {"goal": "g",
            "units": [{"id": "a1", "task": "alpha fix one", "tool": None,
                       "verify": "exit 0"}]})
        self.assertEqual(code, 0)
        u0 = out["units"][0]
        results = {"fanout_id": out["fanout_id"], "results": [
            {"id": "a1", "verdict": {
                "leg": u0["workbook"], "result": "pass",
                "checks": [{"name": "v", "evidence": {"command": "exit 1", "exit_code": 0}}]}}]}
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 0)
        self.assertEqual(jout["done"], 1)
        rec, _ = runner.find_run(self.repo, u0["run_id"])
        self.assertEqual(rec["status"], "done")

    def test_orchestrator_predicate_completes_all(self):
        # The orchestrator predicate (manifest verify) is the work proof.
        out = self._dispatch_three()
        results = self._pass_results(out)
        results["results"][0]["verdict"]["checks"] = [
            {"name": "ran", "evidence": {"command": "true", "exit_code": 0}}]
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 0)
        self.assertEqual(jout["done"], 3)

    def test_missing_result_is_no_result(self):
        out = self._dispatch_three()
        results = self._pass_results(out)
        results["results"] = results["results"][:2]
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 1)
        self.assertEqual(jout["no_result"], 1)
        self.assertEqual(jout["done"], 2)

    def test_unknown_fanout_id_is_usage_error(self):
        with self.assertRaises(fd.FanoutError):
            fd.join(self.repo, self.registry, "fanout-19700101T000000Z-00000000",
                    {"fanout_id": "fanout-19700101T000000Z-00000000", "results": []})


    def test_rejoin_is_idempotent_and_does_not_reexecute_predicate(self):
        out = self._dispatch_three()
        results = self._pass_results(out)
        code, _ = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 0)
        # Poison every predicate: a re-execution would now refuse.
        mpath = self.fdir(out["fanout_id"]) / "manifest.json"
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        for unit in manifest["units"]:
            unit["verify"] = "exit 1"
        mpath.write_text(json.dumps(manifest), encoding="utf-8")
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 0)
        self.assertEqual(jout["done"], 3)
        self.assertEqual(jout["refused"], 0)
        rec, _ = runner.find_run(self.repo, out["units"][0]["run_id"])
        self.assertEqual(len(rec["transitions"]), 4)

    def test_forged_done_record_without_verdict_is_refused(self):
        out = self._dispatch_three()
        run_id = out["units"][0]["run_id"]
        _, path = runner.find_run(self.repo, run_id)
        forged = json.loads(path.read_text(encoding="utf-8"))
        forged["status"] = "done"
        forged["verdict"] = None
        path.write_text(json.dumps(forged), encoding="utf-8")
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"],
                             self._pass_results(out))
        self.assertEqual(code, 1)
        self.assertEqual(jout["units"][0]["status"], "refused")
        self.assertIn("without a valid recorded verdict", jout["units"][0]["reason"])
        self.assertEqual(jout["done"], 2)

    def test_done_record_for_unregistered_tool_raises(self):
        out = self._dispatch_three()
        _, path = runner.find_run(self.repo, out["units"][0]["run_id"])
        rec = json.loads(path.read_text(encoding="utf-8"))
        rec["status"], rec["tool"] = "done", "not-in-registry"
        path.write_text(json.dumps(rec), encoding="utf-8")
        with self.assertRaises(runner.RunnerError):
            fd.join(self.repo, self.registry, out["fanout_id"],
                    self._pass_results(out))

    def test_failed_terminal_run_is_refused_without_predicate(self):
        out = self._dispatch_three()
        victim = out["units"][0]["run_id"]
        runner.transition(self.repo, self.registry, victim, "failed")
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"],
                             self._pass_results(out))
        self.assertEqual(code, 1)
        self.assertEqual(jout["refused"], 1)
        self.assertEqual(jout["done"], 2)
        self.assertIn("terminal", jout["units"][0]["reason"])

    def test_verifying_run_joins_without_regressing_state(self):
        out = self._dispatch_three()
        run_id = out["units"][0]["run_id"]
        runner.transition(self.repo, self.registry, run_id, "running")
        runner.transition(self.repo, self.registry, run_id, "verifying")
        code, _ = fd.join(self.repo, self.registry, out["fanout_id"],
                          self._pass_results(out))
        self.assertEqual(code, 0)
        rec, _ = runner.find_run(self.repo, run_id)
        self.assertEqual([t["to"] for t in rec["transitions"]],
                         ["selected", "running", "verifying", "done"])


class TestValidation(FanoutCase):
    def test_bad_assignments_refused(self):
        bad = [
            {"goal": "", "units": []},
            {"goal": "g", "units": []},
            {"goal": "g", "units": [{"id": "BAD", "task": "t"}]},
            {"goal": "g", "units": [{"id": "a", "task": ""}]},
            {"goal": "g", "units": [{"id": "a", "task": "t"},
                                     {"id": "a", "task": "t"}]},
            {"goal": "g", "units": [{"id": "a", "task": "t", "tool": "no-such"}]},
            {"goal": "g", "units": [{"id": "a", "task": "t", "verify": 7}]},
            {"goal": "g", "units": [{"id": "a", "task": "t", "verify": "  "}]},
        ]
        for assignment in bad:
            with self.subTest(assignment=assignment):
                with self.assertRaises(fd.FanoutError):
                    fd.plan(self.repo, self.registry, assignment)

    def test_self_test_passes(self):
        self.assertEqual(fd.self_test(), 0)


if __name__ == "__main__":
    unittest.main()
