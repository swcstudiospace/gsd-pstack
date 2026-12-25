"""Workflow stack resources + workflow_stack.py validate/list/plan (phase 47).

Exercises the REAL stacks under omp-plugin/stacks against the REAL registry
and repo, plus fixture repos for every negative path.
Run: python3 -m unittest tests.test_workflow_stack
"""

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"

PLAYBOOK = "plugins/pstack/skills/poteto-mode/playbooks/feature.md"
GSD_WORKFLOW = "gsd-core/gsd-core/workflows/plan-phase.md"
CURSOR_SKILL = "plugins/cursor-team-kit/skills/review-and-ship/SKILL.md"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"test_ws_{name}", SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import workflow_stack as ws
else:
    ws = _load("workflow_stack")


def setUpModule() -> None:
    """Run with the superpowers overlay on, whatever the caller's shell says."""
    env = mock.patch.dict(os.environ)
    env.start()
    unittest.addModuleCleanup(env.stop)
    os.environ.pop("GSD_POTETO_SUPERPOWERS", None)


def _tool(name: str, playbook: str=PLAYBOOK, *, leg: bool=True) -> dict[str, Any]:
    verification = {
        "playbooks": [playbook] if leg else [],
        "artefacts": [] if leg else [],
        "done_check": "done when the probe passes",
        "ww_task": None if leg else None,
    }
    return {
        "name": name,
        "kind": "task",
        "suite_entry": None,
        "workflow": f"{name} workflow",
        "subagent": "single worker",
        "skills": [],
        "cues": [],
        "verification": verification,
        "termination": "terminates on a pass verdict",
        "failure": "parks on a failing probe",
        "coverage": "covered" if leg else "ww-task",
        "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md#alpha"},
        "state_dir": f".gsd/{name}",
    }


def _stack(stack_id: str="alpha-stack", **overrides: Any) -> dict[str, Any]:
    stack: dict[str, Any] = {
        "schema_version": 1,
        "id": stack_id,
        "title": "Alpha stack",
        "goal": "exercise the stack validator",
        "when": "a fixture run",
        "steps": [
            {"tool": "alpha-tool", "role": "first"},
            {"tool": "beta-tool", "role": "second"},
        ],
        "breaker": {"failure_threshold": 2, "cooldown_seconds": 60},
        "resources": [
            {"kind": "gsd-workflow", "path": GSD_WORKFLOW},
            {"kind": "pstack-playbook", "path": PLAYBOOK},
            {"kind": "cursor-skill", "path": CURSOR_SKILL},
        ],
    }
    stack.update(overrides)
    return stack


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class FixtureRepo:
    """A temp repo with a two-tool registry, resource files and a stack dir."""

    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        for rel in (PLAYBOOK, GSD_WORKFLOW, CURSOR_SKILL):
            _write(self.repo / rel, f"# {rel}\n")
        self.tools = {"alpha-tool": _tool("alpha-tool"), "beta-tool": _tool("beta-tool")}
        self.write_registry()
        self.stacks = self.repo / ws.STACKS_REL
        self.stacks.mkdir(parents=True, exist_ok=True)

    def write_registry(self, tools: dict[str, dict[str, Any]] | None=None) -> None:
        registry = {"registry_version": 1,
                    "tools": list((tools or self.tools).values())}
        _write(self.repo / ws.REGISTRY_REL, json.dumps(registry))

    def write_stack(self, stack: dict[str, Any], filename: str | None=None) -> None:
        name = filename or f"{stack['id']}.json"
        _write(self.stacks / name, json.dumps(stack))

    def cleanup(self) -> None:
        self._tmp.cleanup()


class TestRealStacks(unittest.TestCase):
    def test_all_real_stacks_validate_against_the_real_repo(self) -> None:
        stacks, errors = ws.load_stacks(REPO_ROOT)
        self.assertEqual(errors, [])
        self.assertEqual([s["id"] for s in stacks],
                         ["debug-to-proof", "migration-wave", "milestone-run",
                          "parallel-diagnosis", "plan-build-ship",
                          "release-closeout", "review-ladder",
                          "security-hardening", "superpowers-delivery", "ui-deliver"])
        for stack in stacks:
            with self.subTest(stack=stack["id"]):
                self.assertTrue(1 <= len(stack["steps"]) <= ws.MAX_STEPS)
                names = [t for s in stack["steps"]
                         for t in [s["tool"], *s.get("lanes", [])]]
                self.assertEqual(len(set(names)), len(names))
                for resource in stack["resources"]:
                    self.assertTrue((REPO_ROOT / resource["path"]).is_file())

    def test_real_stacks_chain_both_ecosystems(self) -> None:
        stacks, _ = ws.load_stacks(REPO_ROOT)
        for stack in stacks:
            kinds = {r["kind"] for r in stack["resources"]}
            with self.subTest(stack=stack["id"]):
                self.assertIn("gsd-workflow", kinds)
                self.assertTrue(kinds & {"pstack-playbook", "cursor-skill"})

    def test_plan_resolves_steps_workbooks_and_resources(self) -> None:
        plan = ws.plan_stack(REPO_ROOT, "plan-build-ship")
        self.assertEqual([s["tool"] for s in plan["steps"]],
                         ["plan-forge", "execute-wave", "verify-uat", "ci-ship"])
        self.assertEqual([s["index"] for s in plan["steps"]], [1, 2, 3, 4])
        self.assertEqual(plan["steps"][0]["workbooks"],
                         ["plugins/pstack/skills/poteto-mode/playbooks/multi-phase-plan.md"])
        self.assertEqual(plan["steps"][1]["workbooks"],
                         ["plugins/pstack/skills/poteto-mode/playbooks/feature.md"])
        self.assertEqual(plan["steps"][2]["ww_task"], "author-acceptance-tests")
        self.assertEqual(plan["breaker"], {"failure_threshold": 2, "cooldown_seconds": 3600})
        self.assertEqual(plan["stack"]["id"], "plan-build-ship")

    def test_plan_is_deterministic_on_rerun(self) -> None:
        first = json.dumps(ws.plan_stack(REPO_ROOT, "milestone-run"), sort_keys=True)
        second = json.dumps(ws.plan_stack(REPO_ROOT, "milestone-run"), sort_keys=True)
        self.assertEqual(first, second)

    def test_cli_validate_list_plan_exit_zero_and_parse_as_json(self) -> None:
        for argv in (["validate"], ["list"], ["plan", "--stack", "review-ladder"]):
            with self.subTest(argv=argv):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = ws.main(["--repo", str(REPO_ROOT), *argv])
                self.assertEqual(code, 0, err.getvalue())
                payload = json.loads(out.getvalue())
                if argv[0] == "validate":
                    self.assertEqual((payload["ok"], payload["count"]), (True, 10))
                    self.assertEqual(payload["errors"], [])
                elif argv[0] == "list":
                    self.assertEqual(payload["count"], 10)
                    self.assertEqual(payload["stacks"][0]["id"], "debug-to-proof")
                else:
                    self.assertEqual(payload["stack"]["id"], "review-ladder")
                    self.assertEqual([s["tool"] for s in payload["steps"]],
                                     ["code-review-deep", "thermo-review",
                                      "secure-gate", "review-fix"])

    def test_cli_unknown_stack_exits_one_with_json_error(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ws.main(["--repo", str(REPO_ROOT), "plan", "--stack", "nope"])
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("unknown stack 'nope'", json.loads(err.getvalue())["error"])

    def test_validate_list_plan_write_nothing(self) -> None:
        def snapshot() -> list[tuple[str, int, int]]:
            rows: list[tuple[str, int, int]] = []
            for base in (REPO_ROOT / ".gsd", REPO_ROOT / "omp-plugin" / "stacks"):
                if not base.exists():
                    continue
                for path in sorted(base.rglob("*")):
                    stat = path.lstat()
                    rows.append((str(path), stat.st_size, stat.st_mtime_ns))
            return rows

        before = snapshot()
        for argv in (["validate"], ["list"], ["plan", "--stack", "ui-deliver"]):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ws.main(["--repo", str(REPO_ROOT), *argv]), 0)
        self.assertEqual(snapshot(), before)


class TestRealLanes(unittest.TestCase):
    def test_parallel_diagnosis_runs_three_subcommands_on_three_workbooks(self) -> None:
        plan = ws.plan_stack(REPO_ROOT, "parallel-diagnosis")
        first = plan["steps"][0]
        self.assertEqual((first["tool"], [lane["tool"] for lane in first["lanes"]]),
                         ("investigate", ["trace-forensics", "runtime-forensics"]))
        books = [first["workbooks"][0]] + [lane["workbooks"][0] for lane in first["lanes"]]
        self.assertEqual(len(set(books)), 3)
        self.assertTrue(all(b.endswith(".md") and "/playbooks/" in b for b in books))
        for step in plan["steps"][1:]:
            self.assertNotIn("lanes", step)

    def test_other_real_stacks_keep_their_exact_step_shape(self) -> None:
        for stack_id in ("plan-build-ship", "debug-to-proof", "review-ladder"):
            for step in ws.plan_stack(REPO_ROOT, stack_id)["steps"]:
                self.assertEqual(sorted(step), ["artefacts", "index", "role", "state_dir",
                                                "superpowers", "tool", "workbooks", "workflow",
                                                "ww_task"])
                self.assertIn("verification-before-completion", step["superpowers"])

    def test_with_the_overlay_off_the_plan_has_no_superpowers_keys(self) -> None:
        with mock.patch.dict(os.environ, {"GSD_POTETO_SUPERPOWERS": "off"}):
            plan = ws.plan_stack(REPO_ROOT, "parallel-diagnosis")
        for step in plan["steps"]:
            self.assertNotIn("superpowers", step)
            for lane in step.get("lanes", []):
                self.assertNotIn("superpowers", lane)
        self.assertNotIn("warnings", plan)


class TestSuperpowersStack(unittest.TestCase):
    def test_superpowers_delivery_layers_the_pack_over_gsd_and_pstack(self) -> None:
        plan = ws.plan_stack(REPO_ROOT, "superpowers-delivery")
        self.assertEqual([s["tool"] for s in plan["steps"]],
                         ["discuss-forge", "plan-forge", "execute-wave", "code-review-deep",
                          "review-fix", "verify-uat", "ci-ship"])
        kinds = {r["kind"] for r in plan["resources"]}
        self.assertEqual(kinds, {"gsd-workflow", "pstack-playbook", "cursor-skill",
                                 "superpowers-skill"})
        by_tool = {s["tool"]: s["superpowers"] for s in plan["steps"]}
        self.assertEqual(by_tool["execute-wave"], ["test-driven-development",
                                                   "verification-before-completion"])
        self.assertEqual(by_tool["review-fix"][0], "receiving-code-review")
        self.assertTrue(all(r["path"].endswith("/SKILL.md") for r in plan["resources"]
                            if r["kind"] == "superpowers-skill"))

    def test_lanes_carry_their_own_skills(self) -> None:
        plan = ws.plan_stack(REPO_ROOT, "parallel-diagnosis")
        first = plan["steps"][0]
        self.assertEqual(first["superpowers"][0], "systematic-debugging")
        for lane in first["lanes"]:
            self.assertEqual(lane["superpowers"][0], "systematic-debugging")

    def test_malformed_overlay_is_a_stack_error_and_missing_pack_a_warning(self) -> None:
        fx = FixtureRepo()
        self.addCleanup(fx.cleanup)
        fx.write_stack(_stack())
        reg = fx.repo / "omp-plugin" / "registry"
        overlay = {"schema_version": 1, "enabled": True, "pack": "superpowers",
                   "precedence": ["p"], "excluded": {},
                   "skills": {"v": {"audience": "worker", "iron_law": None, "directives": ["d"]}},
                   "always": ["v"], "attach": {}, "flow": [{"step": "s", "tool": "alpha-tool", "skills": ["v"]}]}
        _write(reg / "superpowers.json", json.dumps(overlay))
        plan = ws.plan_stack(fx.repo, "alpha-stack")
        self.assertEqual(plan["warnings"][0][:26], "superpowers pack not found")
        self.assertNotIn("superpowers", plan["steps"][0])
        _write(reg / "superpowers.json", json.dumps(dict(overlay, enabled="yes")))
        with self.assertRaises(ws.StackError) as ctx:
            ws.plan_stack(fx.repo, "alpha-stack")
        self.assertIn("enabled", str(ctx.exception))
        _write(reg / "superpowers.json", json.dumps(overlay))
        for name in ("v",):
            _write(fx.repo / "superpowers" / "skills" / name / "SKILL.md",
                   f"---\nname: {name}\ndescription: Use when x\n---\n")
        plan = ws.plan_stack(fx.repo, "alpha-stack")
        self.assertEqual([s["superpowers"] for s in plan["steps"]], [["v"], ["v"]])
        self.assertNotIn("warnings", plan)


class TestValidation(unittest.TestCase):
    def setUp(self) -> None:
        self.fix = FixtureRepo()
        self.addCleanup(self.fix.cleanup)
        self.repo = self.fix.repo
        self.tools = self.fix.tools

    def errors(self, stack: dict[str, Any], stem: str="alpha-stack") -> list[str]:
        return ws.validate_stack(stack, stem=stem, repo=self.repo, tools=self.tools)

    def test_valid_fixture_stack_has_no_errors(self) -> None:
        self.assertEqual(self.errors(_stack()), [])

    def lane_stack(self, lanes: object) -> dict[str, Any]:
        self.fix.tools["gamma-tool"] = _tool("gamma-tool")
        self.fix.tools["bare-tool"] = _tool("bare-tool", leg=False)
        stack = _stack()
        stack["steps"][0]["lanes"] = lanes
        return stack

    def test_valid_lanes_are_accepted(self) -> None:
        self.assertEqual(self.errors(self.lane_stack(["gamma-tool"])), [])

    def test_lane_errors_are_named(self) -> None:
        cases = {
            "unknown": (["nope"], "steps[0].lanes[0]: unknown tool 'nope'"),
            "dup-step": (["alpha-tool"], "duplicate tool 'alpha-tool' (also steps[0])"),
            "lane-then-step": (["beta-tool"], "steps[1].tool: duplicate tool 'beta-tool' (also steps[0])"),
            "dup-lane": (["gamma-tool", "gamma-tool"], "duplicate tool 'gamma-tool'"),
            "no-workbook": (["bare-tool"], "owns no steps-playbook workbook"),
            "not-a-list": ("gamma-tool", "steps[0].lanes: must be a list of 1..9"),
            "empty": ([], "steps[0].lanes: must be a list of 1..9"),
            "too-many": ([f"t{i}" for i in range(10)], "steps[0].lanes: must be a list of 1..9"),
            "not-a-name": ([5], "steps[0].lanes[0]: must be a non-empty tool name"),
        }
        for label, (lanes, needle) in cases.items():
            with self.subTest(label):
                errors = self.errors(self.lane_stack(lanes))
                self.assertTrue(any(needle in e for e in errors), errors)

    def test_a_lane_whose_playbook_does_not_resolve_is_named(self) -> None:
        stack = self.lane_stack(["gamma-tool"])
        self.fix.tools["gamma-tool"] = _tool("gamma-tool",
                                             "plugins/pstack/skills/poteto-mode/playbooks/gone.md")
        self.assertTrue(any("playbook" in e and "does not resolve" in e
                            for e in self.errors(stack)))

    def test_a_lane_tool_that_a_later_step_reuses_is_a_duplicate_there_too(self) -> None:
        stack = self.lane_stack(["gamma-tool"])
        stack["steps"].append({"tool": "gamma-tool", "role": "third"})
        self.assertTrue(any("duplicate tool 'gamma-tool' (also steps[0])" in e
                            for e in self.errors(stack)))

    def test_plan_lists_lanes_only_on_the_step_that_declares_them(self) -> None:
        stack = self.lane_stack(["gamma-tool"])
        plan = ws.build_plan(stack, self.fix.tools)
        self.assertEqual([lane["tool"] for lane in plan["steps"][0]["lanes"]], ["gamma-tool"])
        self.assertEqual(plan["steps"][0]["lanes"][0]["workbooks"], [PLAYBOOK])
        self.assertNotIn("lanes", plan["steps"][1])

    def test_unknown_step_keys_are_still_rejected(self) -> None:
        stack = _stack()
        stack["steps"][0]["parallel"] = ["gamma-tool"]
        self.assertTrue(any("unknown key(s): parallel" in e for e in self.errors(stack)))

    def test_unknown_tool_is_named(self) -> None:
        stack = _stack()
        stack["steps"][0]["tool"] = "nope"
        self.assertIn("steps[0].tool: unknown tool 'nope'", self.errors(stack))

    def test_duplicate_tool_is_rejected(self) -> None:
        stack = _stack()
        stack["steps"][1]["tool"] = "alpha-tool"
        errors = self.errors(stack)
        self.assertTrue(any("duplicate tool 'alpha-tool'" in e for e in errors), errors)

    def test_duplicate_tool_does_not_skip_earlier_step_error(self) -> None:
        stack = _stack()
        stack["steps"][0]["role"] = ""
        stack["steps"][1]["tool"] = "alpha-tool"
        self.assertTrue(any("steps[0].role" in e for e in self.errors(stack)))

    def test_tool_without_verification_leg_is_rejected(self) -> None:
        self.tools["beta-tool"] = _tool("beta-tool", leg=False)
        stack = _stack()
        self.assertTrue(any("declares no verification leg" in e
                            for e in self.errors(stack)))

    def test_missing_playbook_is_rejected(self) -> None:
        self.tools["beta-tool"] = _tool("beta-tool", playbook="plugins/pstack/missing.md")
        self.assertTrue(any("does not resolve" in e for e in self.errors(_stack())))

    def test_required_fields_and_schema_version(self) -> None:
        for field in ws._TOP_KEYS:
            stack = _stack()
            del stack[field]
            with self.subTest(field=field):
                self.assertTrue(any(e.startswith(f"{field}: required") for e in self.errors(stack)))
        stack = _stack(schema_version=2)
        self.assertIn("schema_version: must be 1", self.errors(stack))
        stack = _stack(schema_version=True)
        self.assertIn("schema_version: must be 1", self.errors(stack))

    def test_id_must_be_kebab_and_match_file_name(self) -> None:
        for bad in ("Upper", "bad_id", "-bad", "a" * 65, ""):
            stack = _stack(bad)
            with self.subTest(bad=bad):
                self.assertTrue(any(e.startswith("id:") for e in self.errors(stack, stem=bad)))
        self.assertTrue(any("must match the file name" in e
                            for e in self.errors(_stack(), stem="other")))

    def test_unknown_keys_are_rejected(self) -> None:
        stack = _stack(extra_key=True)
        self.assertTrue(any("unknown key" in e and "extra_key" in e for e in self.errors(stack)))
        stack = _stack()
        stack["steps"][0]["note"] = "x"
        self.assertTrue(any("unknown key" in e for e in self.errors(stack)))
        stack = _stack()
        stack["breaker"]["reset"] = 1
        self.assertTrue(any("unknown key" in e for e in self.errors(stack)))
        stack = _stack()
        stack["resources"][0]["sha"] = "x"
        self.assertTrue(any("unknown key" in e for e in self.errors(stack)))

    def test_text_fields_are_bounded_and_non_empty(self) -> None:
        self.assertTrue(any("title:" in e for e in self.errors(_stack(title=""))))
        self.assertTrue(any("title:" in e for e in self.errors(_stack(title="x" * 201))))
        self.assertTrue(any("goal:" in e for e in self.errors(_stack(goal="  "))))
        self.assertTrue(any("when:" in e for e in self.errors(_stack(when=None))))
        stack = _stack()
        stack["steps"][0]["role"] = "x" * 41
        self.assertTrue(any("steps[0].role" in e for e in self.errors(stack)))

    def test_steps_bounds(self) -> None:
        for steps in ([], [{"tool": "alpha-tool", "role": "r"}] * 13):
            stack = _stack(steps=steps)
            with self.subTest(len=len(steps)):
                self.assertTrue(any(e.startswith("steps:") for e in self.errors(stack)))
        stack = _stack()
        stack["steps"] = ["not-an-object"]
        self.assertTrue(any("must be an object" in e for e in self.errors(stack)))
        stack = _stack()
        del stack["steps"][0]["role"]
        self.assertTrue(any("missing 'role'" in e for e in self.errors(stack)))

    def test_breaker_bounds_and_types(self) -> None:
        cases = [
            ({"failure_threshold": 0, "cooldown_seconds": 60}, "failure_threshold"),
            ({"failure_threshold": 21, "cooldown_seconds": 60}, "failure_threshold"),
            ({"failure_threshold": True, "cooldown_seconds": 60}, "failure_threshold"),
            ({"failure_threshold": "2", "cooldown_seconds": 60}, "failure_threshold"),
            ({"failure_threshold": 2, "cooldown_seconds": -1}, "cooldown_seconds"),
            ({"failure_threshold": 2, "cooldown_seconds": 604801}, "cooldown_seconds"),
            ({"failure_threshold": 2, "cooldown_seconds": False}, "cooldown_seconds"),
        ]
        for breaker, field in cases:
            stack = _stack(breaker=breaker)
            with self.subTest(breaker=breaker):
                self.assertTrue(any(field in e for e in self.errors(stack)), self.errors(stack))
        self.assertIn("breaker: must be an object", self.errors(_stack(breaker=[])))

    def test_resource_kind_and_path_rules(self) -> None:
        cases = [
            ({"kind": "bogus", "path": GSD_WORKFLOW}, "kind: must be one of"),
            ({"kind": "cursor-skill", "path": GSD_WORKFLOW}, "does not match kind"),
            ({"kind": "gsd-workflow", "path": PLAYBOOK}, "does not match kind"),
            ({"kind": "pstack-playbook", "path": CURSOR_SKILL}, "does not match kind"),
            ({"kind": "cursor-skill", "path": "plugins/x/SKILL.txt"}, "does not match kind"),
            ({"kind": "superpowers-skill", "path": CURSOR_SKILL}, "does not match kind"),
            ({"kind": "superpowers-skill", "path": "superpowers/README.md"}, "does not match kind"),
            ({"kind": "cursor-skill", "path": "superpowers/skills/x/SKILL.md"}, "does not match kind"),
            ({"kind": "gsd-workflow", "path": "../outside.md"}, "repo-relative path"),
            ({"kind": "gsd-workflow", "path": "/etc/passwd"}, "repo-relative path"),
            ({"kind": "gsd-workflow", "path": "gsd-core//x.md"}, "repo-relative path"),
            ({"kind": "gsd-workflow", "path": GSD_WORKFLOW + "x"}, "does not match kind"),
            ({"kind": "gsd-workflow", "path": "gsd-core/gsd-core/workflows/missing.md"}, "does not resolve"),
        ]
        for resource, expected in cases:
            stack = _stack(resources=[resource])
            with self.subTest(resource=resource):
                self.assertTrue(any(expected in e for e in self.errors(stack)), self.errors(stack))
        stack = _stack(resources=[{"kind": "gsd-workflow"}])
        self.assertTrue(any("missing 'path'" in e for e in self.errors(stack)))
        stack = _stack(resources=[{"kind": "gsd-workflow", "path": GSD_WORKFLOW},
                                  {"kind": "gsd-workflow", "path": GSD_WORKFLOW}])
        self.assertTrue(any("duplicate resource" in e for e in self.errors(stack)))
        stack = _stack(resources=[{"kind": "gsd-workflow", "path": GSD_WORKFLOW}] * 21)
        self.assertTrue(any(e.startswith("resources:") for e in self.errors(stack)))

    def test_symlink_escape_is_rejected(self) -> None:
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        target = Path(outside.name) / "secret.md"
        target.write_text("x", encoding="utf-8")
        link = self.repo / "gsd-core" / "escape.md"
        os.symlink(target, link)
        stack = _stack(resources=[{"kind": "gsd-workflow", "path": "gsd-core/escape.md"}])
        self.assertTrue(any("does not resolve" in e for e in self.errors(stack)))

    def test_other_tools_may_use_playbooks_elsewhere_but_stack_must_resolve(self) -> None:
        stack = _stack()
        self.assertEqual(self.errors(stack), [])
        self.fix.write_registry({"alpha-tool": _tool("alpha-tool"),
                                  "beta-tool": _tool("beta-tool")})
        self.assertEqual(self.errors(stack), [])


class TestLoadAndCliFailures(unittest.TestCase):
    def setUp(self) -> None:
        self.fix = FixtureRepo()
        self.addCleanup(self.fix.cleanup)
        self.repo = self.fix.repo
        self.fix.write_stack(_stack())

    def run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ws.main(["--repo", str(self.repo), *argv])
        return code, out.getvalue(), err.getvalue()

    def test_missing_stacks_dir_is_an_error(self) -> None:
        stacks, errors = ws.load_stacks(self.repo, stacks_dir=self.repo / "nope")
        self.assertEqual(stacks, [])
        self.assertIn("stacks directory not found", errors[0]["error"])
        code, out, err = self.run_cli(["validate"])
        self.assertEqual(code, 0)  # default dir exists and is valid
        self.assertEqual(sys.modules[ws.__name__].json.loads(out)["count"], 1)
        _write(self.repo / "bad-dir" / "notes.txt", "x")
        code, out, _err = self.run_cli(["validate", "--stacks", str(self.repo / "missing-dir")])
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        self.assertIn("stacks directory not found", payload["errors"][0]["error"])

    def test_invalid_stack_file_fails_closed_and_lists_valid_ones(self) -> None:
        self.fix.write_stack(_stack("beta-stack"))
        bad = _stack("gamma-stack")
        bad["steps"][0]["tool"] = "nope"
        self.fix.write_stack(bad)
        _write(self.fix.stacks / "broken.json", "{not json")
        code, out, _err = self.run_cli(["validate"])
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["stacks"], ["alpha-stack", "beta-stack"])
        messages = [e["error"] for e in payload["errors"]]
        self.assertTrue(any("unknown tool 'nope'" in m for m in messages))
        self.assertTrue(any("not valid JSON" in m for m in messages))
        code, out, err = self.run_cli(["list"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("stacks invalid", json.loads(err)["error"])

    def test_invalid_registry_is_an_error(self) -> None:
        _write(self.repo / ws.REGISTRY_REL, json.dumps({"registry_version": 1, "tools": [{"name": "bad"}]}))
        stacks, errors = ws.load_stacks(self.repo)
        self.assertEqual(stacks, [])
        self.assertEqual(errors[0]["stack"], "<registry>")
        self.assertIn("registry failed validation", errors[0]["error"])

    def test_plan_unknown_stacks_dir_exits_1(self) -> None:
        code, out, err = self.run_cli(["plan", "--stack", "alpha-stack",
                                       "--stacks", str(self.repo / "nope")])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        message = json.loads(err)["error"]
        self.assertIn("stack set invalid", message)
        self.assertIn("stacks directory not found", message)

    def test_plan_fails_closed_when_another_stack_is_invalid(self) -> None:
        bad = _stack("gamma-stack")
        bad["steps"][0]["tool"] = "nope"
        self.fix.write_stack(bad)
        code, out, err = self.run_cli(["plan", "--stack", "alpha-stack"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        message = json.loads(err)["error"]
        self.assertIn("stack set invalid", message)
        self.assertIn("gamma-stack.json", message)
        self.assertIn("unknown tool 'nope'", message)
        with self.assertRaises(ws.StackError) as caught:
            ws.plan_stack(self.repo, "alpha-stack")
        self.assertIn("stack set invalid", str(caught.exception))

    def test_usage_errors_exit_2(self) -> None:
        code, _out, _err = self.run_cli([])
        self.assertEqual(code, 2)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ws.main(["--repo", str(self.repo / "missing"), "validate"])
        self.assertEqual(code, 2)
        self.assertIn("not a directory", json.loads(err.getvalue())["error"])

    def test_self_test_flag_passes(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ws.main(["--self-test"])
        self.assertEqual(code, 0)
        self.assertIn("SELF-TEST OK", out.getvalue())


if __name__ == "__main__":
    unittest.main()
