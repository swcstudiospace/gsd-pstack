"""Stdlib unittest suite for omp-plugin/scripts/fanout_dispatch.py.

Import by path via importlib (mirrors tests/test_catalogue_conformance.py);
all fixtures live in TemporaryDirectory; no network, no clock dependence
in plan/dry-run assertions, no writes outside temp dirs.

Run: python3 -m unittest tests.test_fanout_dispatch
"""

import contextlib
import importlib.util
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "fanout_dispatch.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fanout_dispatch_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import fanout_dispatch as fd
    import runner
else:
    fd = _load()
    runner = fd.runner


def fixture_registry() -> dict[str, Any]:
    def tool(name: str, playbook: str | None) -> dict[str, Any]:
        return {
            "name": name,
            "kind": "task",
            "suite_entry": None,
            "workflow": f"{name} workflow",
            "subagent": "single worker",
            "skills": [],
            "cues": [[rf"\b{name.replace('-', ' ')}\b", 5, "capability"]],
            "verification": {
                "playbooks": [playbook] if playbook else [],
                "artefacts": [],
                "done_check": f"{name} done",
                "ww_task": None,
            },
            "termination": f"{name} terminates",
            "failure": f"{name} parks",
            "coverage": "covered",
            "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md"},
            "state_dir": f".gsd/{name}",
        }

    pb = "plugins/pstack/skills/poteto-mode/playbooks/"
    return {
        "registry_version": 1,
        "tools": [
            tool("alpha-fix", pb + "bug-fix.md"),
            tool("beta-build", pb + "feature.md"),
            tool("gamma-watch", pb + "babysit.md"),
            tool("no-leg", None),
            tool("artefact-only", None),
            tool("workbook-select", "omp-plugin/docs/workbook-routing.md"),
        ],
    }


class FanoutCase(unittest.TestCase):
    def setUp(self) -> None:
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

    def assignment(self, units: list[dict[str, Any]] | None = None, goal: str = "ship the thing") -> dict[str, Any]:
        return {
            "goal": goal,
            "units": units
            if units is not None
            else [
                {"id": "u1", "task": "alpha fix the crash", "tool": None, "verify": "exit 0"},
                {"id": "u2", "task": "beta build the feature", "tool": None, "verify": "exit 0"},
                {"id": "u3", "task": "gamma watch the pr", "tool": None, "verify": "exit 0"},
            ],
        }

    def fdir(self, fanout_id: str) -> Path:
        return self.repo / ".gsd" / "fanout-dispatch" / fanout_id


class TestPlan(FanoutCase):
    def test_three_distinct_tools_bind(self) -> None:
        code, out = fd.plan(self.repo, self.registry, self.assignment())
        self.assertEqual(code, 0)
        self.assertEqual(out["bound"], 3)
        self.assertEqual(out["parked"], 0)
        self.assertEqual([u["tool"] for u in out["units"]], ["alpha-fix", "beta-build", "gamma-watch"])
        self.assertEqual(len({u["workbook"] for u in out["units"]}), 3)

    def test_plan_is_pure_and_deterministic(self) -> None:
        before = sorted(str(p) for p in self.repo.rglob("*"))
        code, first = fd.plan(self.repo, self.registry, self.assignment())
        code2, second = fd.plan(self.repo, self.registry, self.assignment())
        self.assertEqual(code, code2)
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))
        self.assertEqual(before, sorted(str(p) for p in self.repo.rglob("*")))
        self.assertFalse((self.repo / ".gsd").exists())
        self.assertFalse(first["would_persist"])

    def test_explicit_tool_binding(self) -> None:
        code, out = fd.plan(
            self.repo, self.registry, self.assignment([{"id": "e1", "task": "anything at all", "tool": "beta-build"}])
        )
        self.assertEqual(code, 0)
        self.assertEqual(out["units"][0]["tool"], "beta-build")
        self.assertEqual(out["units"][0]["selection_mode"], "explicit")

    def test_no_leg_tool_parks(self) -> None:
        code, out = fd.plan(
            self.repo, self.registry, self.assignment([{"id": "n1", "task": "no leg work", "tool": "no-leg"}])
        )
        self.assertEqual(code, 1)
        self.assertEqual(out["units"][0]["status"], "parked")
        self.assertIn("no single steps-playbook", out["units"][0]["reason"])

    def test_artefact_only_tool_parks(self) -> None:
        code, out = fd.plan(
            self.repo,
            self.registry,
            self.assignment([{"id": "a1", "task": "artefact only work", "tool": "artefact-only"}]),
        )
        self.assertEqual(code, 1)
        self.assertEqual(out["units"][0]["status"], "parked")

    def test_workbook_select_routing_doc_parks(self) -> None:
        code, out = fd.plan(
            self.repo,
            self.registry,
            self.assignment([{"id": "w1", "task": "workbook select pick", "tool": "workbook-select"}]),
        )
        self.assertEqual(code, 1)
        self.assertEqual(out["units"][0]["status"], "parked")

    def test_fallback_parks(self) -> None:
        code, out = fd.plan(
            self.repo, self.registry, self.assignment([{"id": "f1", "task": "frobnicate the widget", "tool": None}])
        )
        self.assertEqual(code, 1)
        self.assertIn("fallback", out["units"][0]["reason"])

    def test_same_tool_collision_parks_later_unit(self) -> None:
        code, out = fd.plan(
            self.repo,
            self.registry,
            self.assignment(
                [
                    {"id": "s1", "task": "alpha fix one", "tool": None},
                    {"id": "s2", "task": "alpha fix two", "tool": None},
                ]
            ),
        )
        self.assertEqual(code, 1)
        self.assertEqual(out["units"][0]["status"], "bound")
        self.assertEqual(out["units"][1]["status"], "parked")
        self.assertIn("same-tool", out["units"][1]["reason"])

    def test_missing_workbook_file_parks(self) -> None:
        (self.repo / "plugins/pstack/skills/poteto-mode/playbooks/bug-fix.md").unlink()
        code, out = fd.plan(
            self.repo, self.registry, self.assignment([{"id": "m1", "task": "alpha fix crash", "tool": None}])
        )
        self.assertEqual(code, 1)
        self.assertIn("does not resolve", out["units"][0]["reason"])


class TestDispatch(FanoutCase):
    def test_real_dispatch_records_runs_and_writes_briefs(self) -> None:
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

    def test_single_leg_unit_keeps_singular_keys_and_adds_lists(self) -> None:
        code, out = fd.dispatch(self.repo, self.registry, self.assignment())
        self.assertEqual(code, 0)
        fid = out["fanout_id"]
        manifest = json.loads((self.fdir(fid) / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["units"]), 3)
        for source in (out["units"], manifest["units"]):
            for u in source:
                with self.subTest(unit=u["id"]):
                    self.assertIsInstance(u["workbook"], str)
                    self.assertIsInstance(u["assignment"], str)
                    self.assertEqual(u["workbooks"], [u["workbook"]])
                    self.assertEqual(u["assignments"], [u["assignment"]])
                    base = f".gsd/fanout-dispatch/{fid}/unit-{u['id']}"
                    self.assertEqual(u["assignment"], f"{base}.assignment.md")
                    self.assertEqual(u["kickoff"], f"{base}.kickoff.txt")
        self.assertEqual(
            sorted(p.name for p in self.fdir(fid).iterdir()),
            sorted(
                ["manifest.json"]
                + [f"unit-{i}.{ext}" for i in ("u1", "u2", "u3") for ext in ("assignment.md", "kickoff.txt")]
            ),
        )

    def test_plan_units_carry_workbooks_list(self) -> None:
        _, out = fd.plan(self.repo, self.registry, self.assignment())
        for u in out["units"]:
            self.assertEqual(u["workbooks"], [u["workbook"]])

    def test_parked_units_gain_no_new_keys(self) -> None:
        legacy = {"id", "status", "tool", "run_id", "workbook", "selection_mode", "reason", "kickoff", "assignment"}
        units = [{"id": "p1", "task": "no leg work", "tool": "no-leg"}]
        _, planned = fd.plan(self.repo, self.registry, self.assignment(units))
        self.assertEqual(set(planned["units"][0]), legacy)
        code, out = fd.dispatch(self.repo, self.registry, self.assignment(units))
        self.assertEqual(code, 1)
        self.assertEqual(out["units"][0]["status"], "parked")
        self.assertEqual(set(out["units"][0]), legacy)
        manifest = json.loads((self.fdir(out["fanout_id"]) / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(set(manifest["units"][0]), legacy)

    def test_dry_run_zero_writes_and_byte_identical(self) -> None:
        code, first = fd.dispatch(self.repo, self.registry, self.assignment(), dry_run=True)
        self.assertEqual(code, 0)
        self.assertFalse((self.repo / ".gsd").exists())
        self.assertIsNone(first["fanout_id"])
        self.assertTrue(first["would_persist"])
        _, second = fd.dispatch(self.repo, self.registry, self.assignment(), dry_run=True)
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))

    def test_parked_units_create_no_record(self) -> None:
        code, out = fd.dispatch(
            self.repo,
            self.registry,
            self.assignment(
                [
                    {"id": "p1", "task": "no leg work", "tool": "no-leg"},
                    {"id": "p2", "task": "alpha fix ok", "tool": None},
                ]
            ),
        )
        self.assertEqual(code, 1)
        self.assertEqual(out["parked"], 1)
        records = list((self.repo / ".gsd").glob("*/runs/*.json"))
        self.assertEqual(len(records), 1)
        self.assertIsNone(out["units"][0]["run_id"])

    def test_fanout_dir_never_overwritten(self) -> None:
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

    def test_unknown_later_tool_is_atomic_usage_error(self) -> None:
        # Regression (Muse F-1, PR #72): an unknown explicit tool in a later
        # unit must be a usage error BEFORE any side effect — no fanout dir,
        # no run records from the earlier valid units.
        before = sorted(str(p) for p in self.repo.rglob("*"))
        with self.assertRaises(fd.FanoutError):
            fd.dispatch(
                self.repo,
                self.registry,
                {
                    "goal": "g",
                    "units": [
                        {"id": "ok1", "task": "alpha fix ok", "tool": None},
                        {"id": "bad1", "task": "anything", "tool": "no-such-tool"},
                    ],
                },
            )
        self.assertEqual(sorted(str(p) for p in self.repo.rglob("*")), before)
        self.assertFalse((self.repo / ".gsd").exists())


class TestJoin(FanoutCase):
    def _dispatch_three(self) -> dict[str, Any]:
        code, out = fd.dispatch(self.repo, self.registry, self.assignment())
        self.assertEqual(code, 0)
        return out

    def _pass_results(self, out: dict[str, Any]) -> dict[str, Any]:
        # Evidence is a command join RE-EXECUTES to exit 0 (prove-it-works),
        # not a self-attested artefact (pre-existing or dispatcher-created).
        return {
            "fanout_id": out["fanout_id"],
            "results": [
                {
                    "id": u["id"],
                    "verdict": {
                        "leg": u["workbook"],
                        "result": "pass",
                        "checks": [{"name": "verify", "evidence": {"command": "exit 0", "exit_code": 0}}],
                    },
                }
                for u in out["units"]
            ],
        }

    def test_evidenced_pass_completes_all(self) -> None:
        out = self._dispatch_three()
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], self._pass_results(out))
        self.assertEqual(code, 0)
        self.assertEqual(jout["done"], 3)
        for u in out["units"]:
            rec, _ = runner.find_run(self.repo, u["run_id"])
            self.assertEqual(rec["status"], "done")
            self.assertIsNotNone(rec["verdict"])

    def test_failing_verdict_refused_record_untouched(self) -> None:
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

    def test_evidence_free_verdict_refused(self) -> None:
        out = self._dispatch_three()
        results = self._pass_results(out)
        results["results"][0]["verdict"]["checks"] = [{"name": "x", "evidence": {}}]
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 1)
        self.assertEqual(jout["refused"], 1)

    def test_wrong_leg_refused(self) -> None:
        out = self._dispatch_three()
        results = self._pass_results(out)
        results["results"][0]["verdict"]["leg"] = "not-a-declared-leg"
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 1)
        self.assertEqual(jout["refused"], 1)

    def test_no_orchestrator_predicate_refused(self) -> None:
        # Regression (Muse F-1): a unit without an orchestrator-supplied
        # verification predicate cannot be verified; join refuses it and
        # leaves the record untouched (the verdict author's command is not
        # a trusted execution source).
        code, out = fd.dispatch(
            self.repo, self.registry, {"goal": "g", "units": [{"id": "a1", "task": "alpha fix one", "tool": None}]}
        )
        self.assertEqual(code, 0)
        u0 = out["units"][0]
        results = {
            "fanout_id": out["fanout_id"],
            "results": [
                {
                    "id": "a1",
                    "verdict": {
                        "leg": u0["workbook"],
                        "result": "pass",
                        "checks": [{"name": "v", "evidence": {"command": "exit 0", "exit_code": 0}}],
                    },
                }
            ],
        }
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 1)
        self.assertEqual(jout["refused"], 1)
        self.assertIn("no orchestrator verification predicate", jout["units"][0]["reason"])
        rec, _ = runner.find_run(self.repo, u0["run_id"])
        self.assertEqual(rec["status"], "selected")
        self.assertIsNone(rec["verdict"])

    def test_failing_orchestrator_predicate_refused(self) -> None:
        # Regression (Muse F-1): a failing orchestrator predicate refuses
        # the unit; record untouched.
        code, out = fd.dispatch(
            self.repo,
            self.registry,
            {"goal": "g", "units": [{"id": "a1", "task": "alpha fix one", "tool": None, "verify": "exit 1"}]},
        )
        self.assertEqual(code, 0)
        u0 = out["units"][0]
        results = {
            "fanout_id": out["fanout_id"],
            "results": [
                {
                    "id": "a1",
                    "verdict": {
                        "leg": u0["workbook"],
                        "result": "pass",
                        "checks": [{"name": "v", "evidence": {"command": "exit 0", "exit_code": 0}}],
                    },
                }
            ],
        }
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 1)
        self.assertEqual(jout["refused"], 1)
        self.assertIn("predicate exit 1", jout["units"][0]["reason"])
        rec, _ = runner.find_run(self.repo, u0["run_id"])
        self.assertEqual(rec["status"], "selected")
        self.assertIsNone(rec["verdict"])

    def test_verdict_author_command_never_executed(self) -> None:
        # Regression (Muse F-1): join executes ONLY the orchestrator
        # predicate, never the verdict author's command. A verdict whose
        # command would fail still completes when the orchestrator
        # predicate passes — proving the author's input is not executed.
        code, out = fd.dispatch(
            self.repo,
            self.registry,
            {"goal": "g", "units": [{"id": "a1", "task": "alpha fix one", "tool": None, "verify": "exit 0"}]},
        )
        self.assertEqual(code, 0)
        u0 = out["units"][0]
        results = {
            "fanout_id": out["fanout_id"],
            "results": [
                {
                    "id": "a1",
                    "verdict": {
                        "leg": u0["workbook"],
                        "result": "pass",
                        "checks": [{"name": "v", "evidence": {"command": "exit 1", "exit_code": 0}}],
                    },
                }
            ],
        }
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 0)
        self.assertEqual(jout["done"], 1)
        rec, _ = runner.find_run(self.repo, u0["run_id"])
        self.assertEqual(rec["status"], "done")

    def test_orchestrator_predicate_completes_all(self) -> None:
        # The orchestrator predicate (manifest verify) is the work proof.
        out = self._dispatch_three()
        results = self._pass_results(out)
        results["results"][0]["verdict"]["checks"] = [{"name": "ran", "evidence": {"command": "true", "exit_code": 0}}]
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 0)
        self.assertEqual(jout["done"], 3)

    def test_missing_result_is_no_result(self) -> None:
        out = self._dispatch_three()
        results = self._pass_results(out)
        results["results"] = results["results"][:2]
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 1)
        self.assertEqual(jout["no_result"], 1)
        self.assertEqual(jout["done"], 2)

    def test_unknown_fanout_id_is_usage_error(self) -> None:
        with self.assertRaises(fd.FanoutError):
            fd.join(
                self.repo,
                self.registry,
                "fanout-19700101T000000Z-00000000",
                {"fanout_id": "fanout-19700101T000000Z-00000000", "results": []},
            )

    def test_rejoin_is_idempotent_and_does_not_reexecute_predicate(self) -> None:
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

    def test_forged_done_record_without_verdict_is_refused(self) -> None:
        out = self._dispatch_three()
        run_id = out["units"][0]["run_id"]
        _, path = runner.find_run(self.repo, run_id)
        forged = json.loads(path.read_text(encoding="utf-8"))
        forged["status"] = "done"
        forged["verdict"] = None
        path.write_text(json.dumps(forged), encoding="utf-8")
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], self._pass_results(out))
        self.assertEqual(code, 1)
        self.assertEqual(jout["units"][0]["status"], "refused")
        self.assertIn("without a valid recorded verdict", jout["units"][0]["reason"])
        self.assertEqual(jout["done"], 2)

    def test_done_record_for_unregistered_tool_raises(self) -> None:
        out = self._dispatch_three()
        _, path = runner.find_run(self.repo, out["units"][0]["run_id"])
        rec = json.loads(path.read_text(encoding="utf-8"))
        rec["status"], rec["tool"] = "done", "not-in-registry"
        path.write_text(json.dumps(rec), encoding="utf-8")
        with self.assertRaises(runner.RunnerError):
            fd.join(self.repo, self.registry, out["fanout_id"], self._pass_results(out))

    def test_failed_terminal_run_is_refused_without_predicate(self) -> None:
        out = self._dispatch_three()
        victim = out["units"][0]["run_id"]
        runner.transition(self.repo, self.registry, victim, "failed")
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], self._pass_results(out))
        self.assertEqual(code, 1)
        self.assertEqual(jout["refused"], 1)
        self.assertEqual(jout["done"], 2)
        self.assertIn("terminal", jout["units"][0]["reason"])

    def _strip_multi_keys(self, fanout_id: str) -> None:
        # Historical manifests carry only the singular keys.
        mpath = self.fdir(fanout_id) / "manifest.json"
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        for unit in manifest["units"]:
            unit.pop("workbooks", None)
            unit.pop("assignments", None)
        mpath.write_text(json.dumps(manifest), encoding="utf-8")

    def test_single_workbook_join_result_has_no_steps(self) -> None:
        out = self._dispatch_three()
        results = self._pass_results(out)
        results["results"][0]["verdict"]["result"] = "fail"
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 1)
        self.assertEqual([u["status"] for u in jout["units"]], ["refused", "done", "done"])
        for u in jout["units"]:
            self.assertNotIn("steps", u)

    def test_legacy_manifest_without_multi_keys_joins_as_single(self) -> None:
        out = self._dispatch_three()
        self._strip_multi_keys(out["fanout_id"])
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], self._pass_results(out))
        self.assertEqual(code, 0)
        self.assertEqual(jout["done"], 3)
        for u in jout["units"]:
            self.assertNotIn("steps", u)

    def test_legacy_manifest_failing_predicate_refused_record_untouched(self) -> None:
        code, out = fd.dispatch(
            self.repo,
            self.registry,
            self.assignment(
                [
                    {"id": "u1", "task": "alpha fix one", "tool": None, "verify": "exit 1"},
                    {"id": "u2", "task": "beta build two", "tool": None, "verify": "exit 0"},
                ]
            ),
        )
        self.assertEqual(code, 0)
        self._strip_multi_keys(out["fanout_id"])
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], self._pass_results(out))
        self.assertEqual(code, 1)
        self.assertEqual(jout["refused"], 1)
        self.assertEqual(jout["done"], 1)
        self.assertIn("predicate exit 1", jout["units"][0]["reason"])
        rec, _ = runner.find_run(self.repo, out["units"][0]["run_id"])
        self.assertEqual(rec["status"], "selected")
        self.assertIsNone(rec["verdict"])

    def test_one_element_verify_list_is_the_predicate(self) -> None:
        for verify, want_code, want_status in ((["exit 0"], 0, "done"), (["exit 1"], 1, "refused")):
            with self.subTest(verify=verify):
                code, out = fd.dispatch(
                    self.repo,
                    self.registry,
                    {"goal": "g", "units": [{"id": "a1", "task": "alpha fix one", "tool": None, "verify": verify}]},
                )
                self.assertEqual(code, 0)
                u0 = out["units"][0]
                results = {
                    "fanout_id": out["fanout_id"],
                    "results": [
                        {
                            "id": "a1",
                            "verdict": {
                                "leg": u0["workbook"],
                                "result": "pass",
                                "checks": [{"name": "v", "evidence": {"command": "exit 0", "exit_code": 0}}],
                            },
                        }
                    ],
                }
                code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
                self.assertEqual(code, want_code)
                self.assertEqual(jout["units"][0]["status"], want_status)
                rec, _ = runner.find_run(self.repo, u0["run_id"])
                if want_status == "refused":
                    self.assertIn("predicate exit 1", jout["units"][0]["reason"])
                    self.assertEqual(rec["status"], "selected")
                    # free the tool lock for the next subTest dispatch
                    runner.transition(self.repo, self.registry, u0["run_id"], "failed")
                else:
                    self.assertEqual(rec["status"], "done")

    def test_verifying_run_joins_without_regressing_state(self) -> None:
        out = self._dispatch_three()
        run_id = out["units"][0]["run_id"]
        runner.transition(self.repo, self.registry, run_id, "running")
        runner.transition(self.repo, self.registry, run_id, "verifying")
        code, _ = fd.join(self.repo, self.registry, out["fanout_id"], self._pass_results(out))
        self.assertEqual(code, 0)
        rec, _ = runner.find_run(self.repo, run_id)
        self.assertEqual([t["to"] for t in rec["transitions"]], ["selected", "running", "verifying", "done"])


def _load_events() -> ModuleType:
    path = REPO_ROOT / "omp-plugin" / "scripts" / "dispatch_events.py"
    spec = importlib.util.spec_from_file_location("dispatch_events_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import dispatch_events as events
else:
    events = _load_events()


class _RaisingEmitter:
    @staticmethod
    def emit(*args: object, **kwargs: object) -> None:
        raise RuntimeError("emitter exploded")


class TestEventEmission(FanoutCase):
    def _log_bytes(self, fid: str) -> bytes:
        path = events.log_path(self.repo, fid)
        assert path is not None
        return path.read_bytes()

    def _types(self, fid: str) -> list[str]:
        return [e["type"] for e in events.read_log(self.repo, fid)["events"]]

    def _pass_results(self, out: dict[str, Any]) -> dict[str, Any]:
        return {
            "fanout_id": out["fanout_id"],
            "results": [
                {
                    "id": u["id"],
                    "verdict": {
                        "leg": u["workbook"],
                        "result": "pass",
                        "checks": [
                            {"name": "verify", "evidence": {"command": "echo evidence-marker-xyz", "exit_code": 0}}
                        ],
                    },
                }
                for u in out["units"]
            ],
        }

    def _dispatch_three(self) -> dict[str, Any]:
        code, out = fd.dispatch(self.repo, self.registry, self.assignment())
        self.assertEqual(code, 0)
        return out

    def test_dispatch_emits_run_tree(self) -> None:
        out = self._dispatch_three()
        model = events.load_model(self.repo, out["fanout_id"])
        self.assertEqual(model["state"], "live")
        self.assertTrue(model["started"])
        self.assertFalse(model["finished"])
        self.assertEqual(len(model["units"]), 3)
        self.assertEqual({u["status"] for u in model["units"]}, {"pending"})
        self.assertEqual({u["subcommand"] for u in model["units"]}, {"alpha-fix", "beta-build", "gamma-watch"})
        manifest = json.loads((self.fdir(out["fanout_id"]) / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual({u["workbook"] for u in model["units"]}, {u["workbook"] for u in manifest["units"]})
        self.assertEqual(len({u["workbook"] for u in model["units"]}), 3)
        self.assertEqual({u["record_id"] for u in model["units"]}, {u["run_id"] for u in manifest["units"]})

    def test_parked_unit_is_logged_with_reason(self) -> None:
        code, out = fd.dispatch(
            self.repo,
            self.registry,
            self.assignment(
                [
                    {"id": "s1", "task": "alpha fix one", "tool": None},
                    {"id": "s2", "task": "alpha fix two", "tool": None},
                ]
            ),
        )
        self.assertEqual(code, 1)
        model = events.load_model(self.repo, out["fanout_id"])
        by_id = {u["unit_id"]: u for u in model["units"]}
        self.assertEqual(by_id["s1"]["status"], "pending")
        self.assertEqual(by_id["s2"]["status"], "parked")
        self.assertIn("same-tool", by_id["s2"]["error"]["summary"])
        self.assertEqual(by_id["s2"]["error"]["code"], "parked")

    def test_join_pass_completes_model(self) -> None:
        out = self._dispatch_three()
        fid = out["fanout_id"]
        code, jout = fd.join(self.repo, self.registry, fid, self._pass_results(out))
        self.assertEqual(code, 0)
        model = events.load_model(self.repo, fid)
        self.assertEqual(model["state"], "complete")
        self.assertTrue(model["finished"])
        self.assertEqual({u["status"] for u in model["units"]}, {"succeeded"})
        self.assertEqual(
            self._types(fid),
            ["run.started"] + ["unit.bound"] * 3 + ["unit.started", "unit.succeeded"] * 3 + ["run.finished"],
        )

    def test_join_failing_verdict_marks_unit_failed_collect_all(self) -> None:
        out = self._dispatch_three()
        fid = out["fanout_id"]
        results = self._pass_results(out)
        results["results"][0]["verdict"]["result"] = "fail"
        code, jout = fd.join(self.repo, self.registry, fid, results)
        self.assertEqual(code, 1)
        self.assertEqual(jout["refused"], 1)
        self.assertEqual(jout["done"], 2)
        model = events.load_model(self.repo, fid)
        by_id = {u["unit_id"]: u for u in model["units"]}
        self.assertEqual(by_id["u1"]["status"], "failed")
        self.assertEqual(by_id["u1"]["error"]["code"], "refused")
        self.assertEqual(by_id["u2"]["status"], "succeeded")
        self.assertEqual(by_id["u3"]["status"], "succeeded")
        self.assertEqual(self._types(fid).count("run.finished"), 1)

    def test_failing_predicate_marks_unit_failed(self) -> None:
        code, out = fd.dispatch(
            self.repo,
            self.registry,
            {"goal": "g", "units": [{"id": "a1", "task": "alpha fix one", "tool": None, "verify": "exit 1"}]},
        )
        self.assertEqual(code, 0)
        fid = out["fanout_id"]
        code, jout = fd.join(self.repo, self.registry, fid, self._pass_results(out))
        self.assertEqual(code, 1)
        model = events.load_model(self.repo, fid)
        self.assertEqual(model["units"][0]["status"], "failed")
        self.assertIn("predicate exit 1", model["units"][0]["error"]["summary"])

    def test_no_result_join_emits_no_finish(self) -> None:
        out = self._dispatch_three()
        fid = out["fanout_id"]
        results = self._pass_results(out)
        results["results"] = results["results"][:2]
        code, jout = fd.join(self.repo, self.registry, fid, results)
        self.assertEqual(code, 1)
        self.assertEqual(jout["no_result"], 1)
        self.assertNotIn("run.finished", self._types(fid))
        code, jout = fd.join(self.repo, self.registry, fid, self._pass_results(out))
        self.assertEqual(code, 0)
        self.assertEqual(self._types(fid).count("run.finished"), 1)
        self.assertEqual(self._types(fid).count("unit.succeeded"), 3)

    def test_idempotent_rejoin_appends_nothing(self) -> None:
        out = self._dispatch_three()
        fid = out["fanout_id"]
        results = self._pass_results(out)
        code, _ = fd.join(self.repo, self.registry, fid, results)
        self.assertEqual(code, 0)
        before = self._log_bytes(fid)
        code, jout = fd.join(self.repo, self.registry, fid, results)
        self.assertEqual(code, 0)
        self.assertEqual(jout["done"], 3)
        self.assertEqual(self._log_bytes(fid), before)

    def test_dry_run_and_plan_create_no_event_dir(self) -> None:
        fd.dispatch(self.repo, self.registry, self.assignment(), dry_run=True)
        fd.plan(self.repo, self.registry, self.assignment())
        self.assertFalse((self.repo / ".gsd" / "_events").exists())

    def _norm(self, payload: object, ids: list[str]) -> str:
        text = json.dumps(payload, sort_keys=True)
        for idx, value in enumerate(ids):
            text = text.replace(value, f"<id{idx}>")
        return text

    def _run_flow(self, repo: Path) -> tuple[int, str, int, str]:
        code, out = fd.dispatch(repo, self.registry, self.assignment())
        results = self._pass_results(out)
        jcode, jout = fd.join(repo, self.registry, out["fanout_id"], results)
        ids = [out["fanout_id"]] + [u["run_id"] for u in out["units"]]
        return (code, self._norm(out, ids), jcode, self._norm(jout, ids))

    def test_raising_emitter_cannot_change_results(self) -> None:
        clean = self._run_flow(self.repo)
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        repo2 = Path(other.name)
        for wb in ("bug-fix", "feature", "babysit"):
            p = repo2 / "plugins/pstack/skills/poteto-mode/playbooks" / f"{wb}.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"### {wb}\n\n1. Do the {wb} step.\n", encoding="utf-8")
        saved = fd._emit_module
        fd._emit_module = _RaisingEmitter  # type: ignore[assignment]
        self.addCleanup(setattr, fd, "_emit_module", saved)
        broken = self._run_flow(repo2)
        self.assertEqual(clean, broken)
        self.assertFalse((repo2 / ".gsd" / "_events").exists())

    def test_manifest_unit_missing_workbook_cannot_change_join(self) -> None:
        clean = self._run_flow(self.repo)
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        repo2 = Path(other.name)
        for wb in ("bug-fix", "feature", "babysit"):
            p = repo2 / "plugins/pstack/skills/poteto-mode/playbooks" / f"{wb}.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"### {wb}\n\n1. Do the {wb} step.\n", encoding="utf-8")
        code, out = fd.dispatch(repo2, self.registry, self.assignment())
        self.assertEqual(code, 0)
        fid = out["fanout_id"]
        results = self._pass_results(out)
        mpath = repo2 / ".gsd" / "fanout-dispatch" / fid / "manifest.json"
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        broken_id = manifest["units"][0]["id"]
        del manifest["units"][0]["workbook"]
        mpath.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        jcode, jout = fd.join(repo2, self.registry, fid, results)
        ids = [fid] + [u["run_id"] for u in out["units"]]
        self.assertEqual(jcode, clean[2])
        self.assertEqual(self._norm(jout, ids), clean[3])
        self.assertEqual(jout["done"], 3)
        self.assertEqual(jout["refused"], 0)
        model = events.load_model(repo2, fid)
        by_id = {u["unit_id"]: u for u in model["units"]}
        for uid, unit in by_id.items():
            if uid != broken_id:
                self.assertEqual(unit["status"], "succeeded")

    def test_unwritable_event_dir_cannot_change_results(self) -> None:
        (self.repo / ".gsd").mkdir()
        (self.repo / ".gsd" / "_events").write_text("not a dir", encoding="utf-8")
        code, out = fd.dispatch(self.repo, self.registry, self.assignment())
        self.assertEqual(code, 0)
        self.assertEqual(out["bound"], 3)
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], self._pass_results(out))
        self.assertEqual(code, 0)
        self.assertEqual(jout["done"], 3)

    def test_log_holds_no_evidence_text_or_absolute_paths(self) -> None:
        out = self._dispatch_three()
        fid = out["fanout_id"]
        fd.join(self.repo, self.registry, fid, self._pass_results(out))
        data = self._log_bytes(fid)
        self.assertNotIn(b"evidence-marker-xyz", data)
        self.assertNotIn(str(self.repo).encode("utf-8"), data)


class TestValidation(FanoutCase):
    def test_bad_assignments_refused(self) -> None:
        bad: list[dict[str, Any]] = [
            {"goal": "", "units": []},
            {"goal": "g", "units": []},
            {"goal": "g", "units": [{"id": "BAD", "task": "t"}]},
            {"goal": "g", "units": [{"id": "a", "task": ""}]},
            {"goal": "g", "units": [{"id": "a", "task": "t"}, {"id": "a", "task": "t"}]},
            {"goal": "g", "units": [{"id": "a", "task": "t", "tool": "no-such"}]},
            {"goal": "g", "units": [{"id": "a", "task": "t", "verify": 7}]},
            {"goal": "g", "units": [{"id": "a", "task": "t", "verify": "  "}]},
        ]
        for assignment in bad:
            with self.subTest(assignment=assignment):
                with self.assertRaises(fd.FanoutError):
                    fd.plan(self.repo, self.registry, assignment)

    def test_ids_with_trailing_newline_are_refused(self) -> None:
        with self.assertRaises(fd.FanoutError):
            fd.plan(self.repo, self.registry, self.assignment([{"id": "u1\n", "task": "alpha fix one", "tool": None}]))
        fid = "fanout-20260101T000000Z-abcdef12\n"
        with self.assertRaisesRegex(fd.FanoutError, "invalid fanout id"):
            fd.join(self.repo, self.registry, fid, {"fanout_id": fid, "results": []})

    def _one_unit(self, verify: str | list[str] | None) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        code, out = fd.dispatch(
            self.repo,
            self.registry,
            self.assignment([{"id": "u1", "task": "alpha fix one", "tool": None, "verify": verify}]),
        )
        self.assertEqual(code, 0)
        unit = out["units"][0]
        results = {
            "fanout_id": out["fanout_id"],
            "results": [
                {
                    "id": "u1",
                    "verdict": {
                        "leg": unit["workbook"],
                        "result": "pass",
                        "checks": [{"name": "v", "evidence": {"command": "exit 0", "exit_code": 0}}],
                    },
                }
            ],
        }
        return out, unit, results

    def test_aborted_dispatch_leaves_no_live_runs(self) -> None:
        feature = self.repo / "plugins/pstack/skills/poteto-mode/playbooks" / "feature.md"
        feature.write_bytes(b"\xff\xfe not utf-8")
        with self.assertRaises(UnicodeDecodeError):
            fd.dispatch(self.repo, self.registry, self.assignment())
        records = [json.loads(p.read_text(encoding="utf-8")) for p in (self.repo / ".gsd").glob("*/runs/*.json")]
        self.assertEqual([r["status"] for r in records], ["failed", "failed"])
        (manifest,) = (self.repo / ".gsd" / "fanout-dispatch").glob("*/manifest.json")
        units = json.loads(manifest.read_text(encoding="utf-8"))["units"]
        self.assertEqual({u["run_id"] for u in units}, {r["run_id"] for r in records})
        aborted = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertTrue(aborted["aborted"])
        fanout_id = aborted["fanout_id"]
        with self.assertRaisesRegex(fd.FanoutError, "aborted"):
            fd.join(self.repo, self.registry, fanout_id, {"fanout_id": fanout_id, "results": []})

    def test_record_without_predicate_digest_is_refused_untouched(self) -> None:
        marker = self.repo / "ran"
        out, unit, results = self._one_unit(f"touch '{marker}'")
        record, path = runner.find_run(self.repo, unit["run_id"])
        del record[fd.VERIFY_DIGEST_KEY]
        path.write_text(json.dumps(record), encoding="utf-8")
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual((code, jout["refused"]), (1, 1))
        self.assertIn("dispatch again", jout["units"][0]["reason"])
        self.assertFalse(marker.exists())
        self.assertEqual(runner.find_run(self.repo, unit["run_id"])[0], record)

    def test_done_record_without_unit_binding_is_refused(self) -> None:
        out, unit, results = self._one_unit("exit 0")
        self.assertEqual(fd.join(self.repo, self.registry, out["fanout_id"], results)[0], 0)
        record, path = runner.find_run(self.repo, unit["run_id"])
        del record[fd.FANOUT_UNIT_KEY]
        path.write_text(json.dumps(record), encoding="utf-8")
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual((code, jout["done"], jout["refused"]), (1, 0, 1))
        self.assertIn("dispatch the unit again", jout["units"][0]["reason"])

    def _strip(self, run_id: str, *keys: str) -> None:
        record, path = runner.find_run(self.repo, run_id)
        for key in keys:
            del record[key]
        path.write_text(json.dumps(record), encoding="utf-8")

    def _join_unverified(self, out: dict[str, Any], results: dict[str, Any]) -> tuple[int, dict[str, Any], str]:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results, accept_unverified=True)
        return code, jout, stderr.getvalue()

    def test_accept_unverified_joins_an_unbound_record_and_warns(self) -> None:
        out, unit, results = self._one_unit("exit 0")
        self._strip(unit["run_id"], fd.VERIFY_DIGEST_KEY, fd.FANOUT_UNIT_KEY)
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual((code, jout["refused"]), (1, 1))
        self.assertIn("--accept-unverified", jout["units"][0]["reason"])
        # First the live run, then the idempotent re-join of the done one.
        for _ in range(2):
            code, jout, err = self._join_unverified(out, results)
            self.assertEqual((code, jout["done"]), (0, 1))
            self.assertIn(f"--accept-unverified: unit u1 (run {unit['run_id']})", err)
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual((code, jout["refused"]), (1, 1))
        self.assertIn("--accept-unverified", jout["units"][0]["reason"])

    def test_accept_unverified_still_refuses_a_digest_mismatch(self) -> None:
        out, unit, results = self._one_unit("exit 0")
        mpath = self.fdir(out["fanout_id"]) / "manifest.json"
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        marker = self.repo / "tampered"
        manifest["units"][0]["verify"] = f"touch '{marker}'"
        mpath.write_text(json.dumps(manifest), encoding="utf-8")
        code, jout, err = self._join_unverified(out, results)
        self.assertEqual((code, jout["refused"]), (1, 1))
        self.assertIn("recorded at dispatch", jout["units"][0]["reason"])
        self.assertFalse(marker.exists())
        self.assertNotIn("--accept-unverified", err)

    def test_accept_unverified_still_refuses_a_partly_stripped_record(self) -> None:
        out, unit, results = self._one_unit("exit 0")
        self._strip(unit["run_id"], fd.VERIFY_DIGEST_KEY)
        code, jout, _ = self._join_unverified(out, results)
        self.assertEqual((code, jout["refused"]), (1, 1))

    def test_reaped_leader_group_is_never_signalled(self) -> None:
        out, _, results = self._one_unit("exit 0")
        with mock.patch.dict(os.__dict__), mock.patch.object(os, "killpg") as killpg:
            os.__dict__.pop("waitid", None)
            code, _ = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 0)
        killpg.assert_not_called()

    def test_failed_group_kill_still_kills_the_leader(self) -> None:
        out, _, results = self._one_unit("exec sleep 30")
        started = time.monotonic()
        with (
            mock.patch.object(fd, "COMMAND_TIMEOUT_S", 0.2),
            mock.patch.object(os, "killpg", side_effect=PermissionError),
        ):
            code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(code, 1)
        self.assertIn("timed out", jout["units"][0]["reason"])

    def test_unkillable_predicate_cannot_block_join(self) -> None:
        out, _, results = self._one_unit("exec sleep 30")
        pids: list[int] = []

        def deny(pid: int, _sig: int) -> None:
            pids.append(pid)
            raise PermissionError

        started = time.monotonic()
        with (
            mock.patch.object(fd, "COMMAND_TIMEOUT_S", 0.2),
            mock.patch.object(fd, "KILL_WAIT_S", 0.2),
            mock.patch.object(os, "killpg", side_effect=deny),
            mock.patch.object(subprocess.Popen, "kill", side_effect=PermissionError),
        ):
            code, _ = fd.join(self.repo, self.registry, out["fanout_id"], results)
        elapsed = time.monotonic() - started
        os.kill(pids[0], signal.SIGKILL)
        os.waitpid(pids[0], 0)
        self.assertEqual(code, 1)
        self.assertLess(elapsed, 10)

    @unittest.skipUnless(hasattr(os, "waitid"), "needs os.waitid")
    def test_lost_exit_status_refuses_the_unit(self) -> None:
        out, _, results = self._one_unit("exit 1")
        # An inherited SIG_IGN makes the kernel reap the predicate itself.
        previous = signal.signal(signal.SIGCHLD, signal.SIG_IGN)
        try:
            code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        finally:
            signal.signal(signal.SIGCHLD, previous)
        self.assertEqual(code, 1)
        self.assertIn("could not be reaped", jout["units"][0]["reason"])

    @unittest.skipUnless(hasattr(os, "waitid"), "needs os.waitid")
    def test_group_is_killed_while_the_leader_still_holds_its_pid(self) -> None:
        out, _, results = self._one_unit("exit 0")
        real_killpg = os.killpg
        unreaped: list[int] = []

        def spy(pgid: int, sig: int) -> None:
            # Raises ChildProcessError if the leader was already reaped.
            os.waitid(os.P_PID, pgid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            unreaped.append(pgid)
            real_killpg(pgid, sig)

        with mock.patch.object(os, "killpg", side_effect=spy):
            code, _ = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual((code, len(unreaped)), (0, 1))

    def test_tampered_predicate_is_refused_and_never_runs(self) -> None:
        out, unit, results = self._one_unit("exit 0")
        mpath = self.repo / ".gsd" / "fanout-dispatch" / out["fanout_id"] / "manifest.json"
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        marker = self.repo / "tampered"
        manifest["units"][0]["verify"] = f"touch '{marker}'"
        mpath.write_text(json.dumps(manifest), encoding="utf-8")
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual((code, jout["refused"]), (1, 1))
        self.assertIn("recorded at dispatch", jout["units"][0]["reason"])
        self.assertFalse(marker.exists())
        record, _ = runner.find_run(self.repo, unit["run_id"])
        self.assertEqual(record["status"], "selected")

    def test_predicate_timeout_kills_grandchild(self) -> None:
        marker = self.repo / "late"
        out, _, results = self._one_unit(f"(sleep 1; touch '{marker}') & wait")
        with mock.patch.object(fd, "COMMAND_TIMEOUT_S", 0.2):
            code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 1)
        self.assertIn("timed out", jout["units"][0]["reason"])
        # Outlive the grandchild's sleep: a survivor would write by now.
        time.sleep(1.3)
        self.assertFalse(marker.exists())

    @unittest.skipUnless(hasattr(os, "waitid"), "needs os.waitid")
    def test_backgrounded_child_dies_with_a_passing_predicate(self) -> None:
        marker = self.repo / "late"
        out, _, results = self._one_unit(f"(sleep 1; touch '{marker}') & exit 0")
        code, _ = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual(code, 0)
        time.sleep(1.3)
        self.assertFalse(marker.exists())

    def test_done_run_replayed_into_another_fanout_is_refused(self) -> None:
        first, done_unit, results = self._one_unit("exit 0")
        self.assertEqual(fd.join(self.repo, self.registry, first["fanout_id"], results)[0], 0)
        out, _, results = self._one_unit("exit 1")
        mpath = self.repo / ".gsd" / "fanout-dispatch" / out["fanout_id"] / "manifest.json"
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        manifest["units"][0]["run_id"] = done_unit["run_id"]
        mpath.write_text(json.dumps(manifest), encoding="utf-8")
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual((code, jout["done"], jout["refused"]), (1, 0, 1))

    def test_predicate_with_non_utf8_output_joins(self) -> None:
        out, _, results = self._one_unit("printf '\\377'; exit 0")
        code, jout = fd.join(self.repo, self.registry, out["fanout_id"], results)
        self.assertEqual((code, jout["done"]), (0, 1))

    def test_verify_shapes_accepted(self) -> None:
        for verify in (None, "exit 0", ["exit 0"]):
            with self.subTest(verify=verify):
                _, units = fd.validate_assignment({"goal": "g", "units": [{"id": "a", "task": "t", "verify": verify}]})
                self.assertEqual(units[0]["verify"], verify)

    def test_verify_shapes_rejected_naming_verify(self) -> None:
        for verify in ({"cmd": "exit 0"}, [], [7], ["exit 0", 7], [""], ["  "], [None], [["exit 0"]]):
            with self.subTest(verify=verify):
                with self.assertRaises(fd.FanoutError) as ctx:
                    fd.validate_assignment({"goal": "g", "units": [{"id": "a", "task": "t", "verify": verify}]})
                self.assertIn("verify", str(ctx.exception))

    def test_self_test_passes(self) -> None:
        self.assertEqual(fd.self_test(), 0)


if __name__ == "__main__":
    unittest.main()
