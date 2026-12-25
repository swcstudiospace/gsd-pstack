"""Skill cross-reference chains (v17 phase 71): manifest validation, resolution, CLI."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "skill_chains.py"
if TYPE_CHECKING:
    import skill_chains as sc
else:
    spec = importlib.util.spec_from_file_location("skill_chains_ut", SCRIPT)
    sc = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = sc
    spec.loader.exec_module(sc)

LAW = "NO FIXES WITHOUT ROOT CAUSE INVESTIGATION FIRST"
PB = "plugins/pstack/skills/poteto-mode/playbooks/demo.md"


def setUpModule() -> None:
    # The developer's own overlay switch must not turn the overlay off under test.
    isolated = mock.patch.dict(os.environ)
    isolated.start()
    unittest.addModuleCleanup(isolated.stop)
    os.environ.pop("GSD_POTETO_SUPERPOWERS", None)


def entry(**over: object) -> dict[str, Any]:
    base = {
        "id": "alpha", "subcommand": "alpha", "invocation_point": "post-plan",
        "purpose": "demo entry", "precedence": 10, "skills": ["superpowers:tdd"],
        "workbook": PB, "expected_output": ["name", "iron_law"],
        "failure_policy": "fail_run", "verification_participating": False,
        "requires": [], "chain": [],
    }
    base.update(over)
    return base


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        reg = self.root / "omp-plugin" / "registry"
        reg.mkdir(parents=True)
        (reg / "tools.json").write_text(json.dumps({
            "registry_version": 1,
            "tools": [{"name": n} for n in ("alpha", "beta", "gamma")]}),
            encoding="utf-8")
        (reg / "superpowers.json").write_text(json.dumps({
            "schema_version": 1, "enabled": True, "pack": "superpowers",
            "precedence": ["p"], "excluded": {},
            "skills": {
                "tdd": {"audience": "worker", "iron_law": LAW, "directives": ["d1"]},
                "verify": {"audience": "worker", "iron_law": None, "directives": ["d2"]},
                "orch": {"audience": "orchestrator", "iron_law": None, "directives": ["d3"]},
            },
            "always": [], "attach": {},
            "flow": [{"step": "s", "tool": "alpha", "skills": ["tdd"]}],
        }), encoding="utf-8")
        for name, body in (("tdd", LAW), ("verify", ""), ("orch", "")):
            d = self.root / "superpowers" / "skills" / name
            d.mkdir(parents=True)
            (d / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: Use when {name}\n---\n{body}\n",
                encoding="utf-8")
        pb = self.root / "plugins/pstack/skills/poteto-mode/playbooks"
        pb.mkdir(parents=True)
        (pb / "demo.md").write_text("# Demo workbook\n\n1. step\n", encoding="utf-8")
        (pb / "empty.md").write_text("", encoding="utf-8")
        cur = self.root / "plugins/cursor-team-kit/skills/fix-ci"
        cur.mkdir(parents=True)
        (cur / "SKILL.md").write_text(
            "---\nname: fix-ci\ndescription: Fix CI\n---\nbody\n", encoding="utf-8")

    def write(self, entries: list[dict[str, Any]], **top: object) -> dict[str, Any]:
        data = {"schema_version": 1, "max_depth": 2, "entries": entries}
        data.update(top)
        path = self.root / sc.MANIFEST_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
        return data

    def findings(self, entries: list[dict[str, Any]], **top: object) -> list[str]:
        return sc.validate(self.root, self.write(entries, **top))


class RealManifestTests(unittest.TestCase):
    def test_shipped_manifest_validates_and_has_entries(self) -> None:
        self.assertEqual(sc.check(REPO), [])
        data = sc.load(REPO)
        self.assertEqual(data["schema_version"], 1)
        self.assertGreaterEqual(len(data["entries"]), 15)
        tools = {t["name"] for t in json.loads(
            (REPO / "omp-plugin/registry/tools.json").read_text(encoding="utf-8"))["tools"]}
        for e in data["entries"]:
            self.assertIn(e["subcommand"], tools)

    def test_every_shipped_entry_resolves_real_skills_and_workbook(self) -> None:
        data = sc.load(REPO)
        for e in data["entries"]:
            with self.subTest(entry=e["id"]):
                out = sc.resolve(REPO, e["subcommand"])
                self.assertEqual([x["id"] for x in out["entries"]], [e["id"]])
                for sk in out["entries"][0]["skills"]:
                    self.assertTrue((REPO / sk["path"]).is_file(), sk["path"])
                    self.assertTrue(sk["digest"].startswith("sha256:"))
                if e["workbook"]:
                    wb = out["entries"][0]["workbook"]
                    self.assertEqual(wb["path"], e["workbook"])
                    self.assertTrue(wb["heading"])

    def test_cursor_plugin_reference_resolves_to_its_skill_file(self) -> None:
        out = sc.resolve(REPO, "ci-ship")
        skill = out["entries"][0]["skills"][0]
        self.assertEqual((skill["source"], skill["id"]),
                         ("cursor", "fix-ci"))
        self.assertEqual(skill["path"],
                         "plugins/cursor-team-kit/skills/fix-ci/SKILL.md")
        self.assertEqual(out["entries"][0]["workbook"]["path"],
                         "plugins/pstack/skills/poteto-mode/playbooks/shipping.md")

    def test_ralph_debug_run_invokes_skills_then_the_pstack_workbook(self) -> None:
        code, env = sc.run_chain(REPO, "ralph-debug", goal="fix the parser")
        self.assertEqual((code, env["status"]), (sc.EXIT_OK, "ok"))
        row = env["entries"][0]
        self.assertEqual([s["id"] for s in row["skills"]],
                         ["systematic-debugging", "test-driven-development"])
        self.assertTrue(all(s["iron_law"] for s in row["skills"]))
        self.assertEqual(row["workbook"]["path"],
                         "plugins/pstack/skills/poteto-mode/playbooks/bug-fix.md")
        call = row["workbook_call"]
        self.assertEqual(call["params"]["goal"], "fix the parser")
        self.assertEqual([s["id"] for s in call["params"]["skill_results"]],
                         ["systematic-debugging", "test-driven-development"])
        self.assertEqual(call["params"]["skill_results"][0]["digest"],
                         row["skills"][0]["digest"])

    def test_unknown_subcommand_resolves_and_runs_empty(self) -> None:
        self.assertEqual(sc.resolve(REPO, "no-such-tool")["entries"], [])
        code, env = sc.run_chain(REPO, "no-such-tool", goal="g")
        self.assertEqual((code, env["status"]),
                         (sc.EXIT_OK, "no_chain_for_subcommand"))


    def test_shipped_chain_expands_dependencies_before_the_entry(self) -> None:
        data = sc.load(REPO)
        by_id = {e["id"]: e for e in data["entries"]}
        self.assertEqual(by_id["execute-wave"]["chain"], ["plan-forge"])
        self.assertEqual(by_id["review-fix"]["chain"], ["code-review-deep"])
        self.assertEqual(by_id["ci-ship"]["chain"], ["review-fix"])
        code, env = sc.run_chain(REPO, "ci-ship", goal="ship the phase")
        self.assertEqual((code, env["status"]), (sc.EXIT_OK, "ok"))
        self.assertEqual([e["id"] for e in env["entries"]],
                         ["code-review-deep", "review-fix", "ci-ship"])
        self.assertIsNone(env["entries"][0]["workbook"])
        self.assertEqual(env["entries"][-1]["workbook_call"]["params"]["goal"],
                         "ship the phase")


class ValidationTests(Fixture):
    def test_fixture_is_valid(self) -> None:
        self.assertEqual(self.findings([entry()]), [])

    def test_schema_and_required_fields(self) -> None:
        self.assertTrue(any("unknown key 'bogus'" in f
                            for f in self.findings([entry(bogus=1)])))
        self.assertTrue(any("unknown key 'extra'" in f
                            for f in self.findings([entry()], extra=1)))
        broken = entry()
        del broken["purpose"]
        self.assertTrue(any("missing required field" in f and "purpose" in f
                            for f in self.findings([broken])))

    def test_dangling_and_non_worker_skill_refs_are_named(self) -> None:
        errs = self.findings([entry(skills=["superpowers:nope"])])
        self.assertTrue(any("(id 'alpha')" in f and "'nope'" in f for f in errs), errs)
        errs = self.findings([entry(skills=["superpowers:orch"])])
        self.assertTrue(any("not a worker skill" in f for f in errs), errs)
        errs = self.findings([entry(skills=["cursor:nope"])])
        self.assertTrue(any("unknown cursor skill" in f for f in errs), errs)
        errs = self.findings([entry(skills=["nonsense:tdd"])])
        self.assertTrue(any("superpowers:<id> or cursor:" in f for f in errs), errs)

    def test_ambiguous_and_escaping_cursor_refs_are_rejected(self) -> None:
        dup = self.root / "plugins/pstack/skills/fix-ci"
        dup.mkdir(parents=True)
        (dup / "SKILL.md").write_text("---\nname: fix-ci\n---\n", encoding="utf-8")
        errs = self.findings([entry(skills=["cursor:fix-ci"])])
        self.assertTrue(any("ambiguous cursor skill" in f for f in errs), errs)
        errs = self.findings([entry(skills=["cursor:../outside"])])
        self.assertTrue(any("escapes the repo" in f for f in errs), errs)

    def test_identity_point_and_precedence_rules(self) -> None:
        errs = self.findings([entry(), entry(id="beta", subcommand="beta")])
        self.assertEqual(errs, [])
        errs = self.findings([entry(), entry()])
        self.assertTrue(any("duplicate id 'alpha'" in f for f in errs), errs)
        errs = self.findings([entry(invocation_point="mid-flight")])
        self.assertTrue(any("invocation_point 'mid-flight'" in f for f in errs), errs)
        errs = self.findings([entry(subcommand="ghost")])
        self.assertTrue(any("not a registry tool" in f for f in errs), errs)
        errs = self.findings([entry(precedence=0)])
        self.assertTrue(any("precedence" in f for f in errs), errs)
        errs = self.findings([entry(precedence=True)])
        self.assertTrue(any("precedence" in f for f in errs), errs)
        errs = self.findings([entry(), entry(id="beta")])
        self.assertTrue(any("precedence tie" in f and "'beta'" in f and "'alpha'" in f
                            for f in errs), errs)

    def test_verification_participating_cannot_degrade(self) -> None:
        errs = self.findings([entry(verification_participating=True,
                                    failure_policy="degrade")])
        self.assertTrue(any("cannot use failure_policy 'degrade'" in f
                            for f in errs), errs)
        errs = self.findings([entry(failure_policy="skip")])
        self.assertTrue(any("failure_policy 'skip'" in f for f in errs), errs)

    def test_expected_output_and_workbook_rules(self) -> None:
        errs = self.findings([entry(expected_output=["bogus"])])
        self.assertTrue(any("expected_output field 'bogus'" in f for f in errs), errs)
        errs = self.findings([entry(expected_output=[])])
        self.assertTrue(any("expected_output must be" in f for f in errs), errs)
        errs = self.findings([entry(workbook="README.md")])
        self.assertTrue(any("not a pstack playbook path" in f for f in errs), errs)
        errs = self.findings([entry(workbook="plugins/pstack/skills/poteto-mode/playbooks/x.md")])
        self.assertTrue(any("does not resolve" in f for f in errs), errs)
        errs = self.findings([entry(requires=["nothing"])])
        self.assertTrue(any("requires must list names" in f for f in errs), errs)

    def test_chain_unknown_cycle_and_depth(self) -> None:
        errs = self.findings([entry(chain=["ghost"])])
        self.assertTrue(any("chain names unknown entry 'ghost'" in f for f in errs), errs)
        errs = self.findings([entry(chain=["beta"]),
                              entry(id="beta", subcommand="beta", chain=["alpha"])])
        self.assertTrue(any("chain cycle: alpha -> beta -> alpha" in f
                            for f in errs), errs)
        errs = self.findings([entry(chain=["beta"]),
                              entry(id="beta", subcommand="beta", chain=["gamma"]),
                              entry(id="gamma", subcommand="gamma")], max_depth=1)
        self.assertTrue(any("chain depth" in f and "max_depth 1" in f
                            for f in errs), errs)
        self.assertEqual(self.findings([entry(chain=["beta"]),
                                        entry(id="beta", subcommand="beta")],
                                       max_depth=1), [])


class ResolveTests(Fixture):
    def test_higher_precedence_wins_and_lower_is_recorded_skipped(self) -> None:
        self.write([entry(precedence=10), entry(id="alpha-low", precedence=5)])
        out = sc.resolve(self.root, "alpha")
        self.assertEqual([e["id"] for e in out["entries"]], ["alpha"])
        self.assertEqual(out["skipped"][0]["id"], "alpha-low")
        self.assertIn("lower precedence", out["skipped"][0]["reason"])

    def test_point_filter_selects_one_stage(self) -> None:
        self.write([entry(invocation_point="pre-discuss"),
                    entry(id="alpha-late", invocation_point="phase-audit")])
        self.assertEqual([e["id"] for e in sc.resolve(
            self.root, "alpha", point="pre-discuss")["entries"]], ["alpha"])
        self.assertEqual([e["id"] for e in sc.resolve(
            self.root, "alpha", point="phase-audit")["entries"]], ["alpha-late"])

    def test_invalid_manifest_raises_and_missing_is_empty(self) -> None:
        self.write([entry(skills=["superpowers:nope"])])
        with self.assertRaises(sc.ChainError):
            sc.resolve(self.root, "alpha")
        (self.root / sc.MANIFEST_REL).unlink()
        self.assertEqual(sc.resolve(self.root, "alpha")["entries"], [])

    def test_cursor_and_superpowers_refs_resolve_to_files(self) -> None:
        self.write([entry(skills=["superpowers:tdd", "cursor:fix-ci"])])
        skills = sc.resolve(self.root, "alpha")["entries"][0]["skills"]
        self.assertEqual([s["source"] for s in skills], ["superpowers", "cursor"])
        self.assertEqual(skills[1]["path"],
                         "plugins/cursor-team-kit/skills/fix-ci/SKILL.md")
        self.assertEqual(skills[1]["description"], "Fix CI")


class RunTests(Fixture):
    def test_success_envelope_carries_skill_results_and_workbook_call(self) -> None:
        self.write([entry()])
        code, env = sc.run_chain(self.root, "alpha", goal="g")
        self.assertEqual((code, env["status"]), (sc.EXIT_OK, "ok"))
        row = env["entries"][0]
        self.assertEqual(row["workbook"]["heading"], "Demo workbook")
        self.assertEqual(row["workbook_call"]["params"]["goal"], "g")
        self.assertEqual(row["workbook_call"]["params"]["skill_results"][0]["id"], "tdd")
        self.assertTrue(row["skills"][0]["directives"])

    def test_missing_required_input_is_usage_error(self) -> None:
        self.write([entry(requires=["goal"])])
        code, env = sc.run_chain(self.root, "alpha")
        self.assertEqual((code, env["status"]), (sc.EXIT_USAGE, "usage_error"))
        self.assertIn("goal", env["error"])
        code, env = sc.run_chain(self.root, "alpha", goal="g", phase=2)
        self.assertEqual(code, sc.EXIT_OK)

    def test_expected_output_absent_is_skill_failure(self) -> None:
        self.write([entry(skills=["superpowers:verify"])])  # verify has no iron_law
        code, env = sc.run_chain(self.root, "alpha", goal="g")
        self.assertEqual((code, env["status"]), (sc.EXIT_SKILL, "skill_failed"))
        self.assertIn("iron_law", env["error"])
        self.assertEqual(env["failed_entry"], "alpha")

    def test_empty_workbook_is_workbook_failure(self) -> None:
        self.write([entry(workbook=PB.replace("demo", "empty"))])
        code, env = sc.run_chain(self.root, "alpha", goal="g")
        self.assertEqual((code, env["status"]), (sc.EXIT_WORKBOOK, "workbook_failed"))

    def test_verification_participating_failure_is_the_gate(self) -> None:
        self.write([entry(skills=["superpowers:verify"],
                          verification_participating=True)])
        code, env = sc.run_chain(self.root, "alpha", goal="g")
        self.assertEqual((code, env["status"]),
                         (sc.EXIT_VERIFICATION, "verification_failed"))

    def test_degrade_records_a_skip_and_returns_partial(self) -> None:
        self.write([entry(skills=["superpowers:verify"], failure_policy="degrade")])
        code, env = sc.run_chain(self.root, "alpha", goal="g")
        self.assertEqual((code, env["status"]), (sc.EXIT_OK, "partial"))
        self.assertEqual(env["degraded"], ["alpha"])
        self.assertIn("iron_law", env["entries"][0]["degraded"])

    def test_chain_runs_dependencies_before_the_entry(self) -> None:
        self.write([entry(id="beta", subcommand="alpha", chain=["prequel"],
                          invocation_point="pre-discuss", precedence=10),
                    entry(id="prequel", subcommand="gamma", chain=[])])
        code, env = sc.run_chain(self.root, "alpha", goal="g", point="pre-discuss")
        self.assertEqual(code, sc.EXIT_OK)
        self.assertEqual([e["id"] for e in env["entries"]], ["prequel", "beta"])

    def test_runtime_cycle_and_depth_backstop(self) -> None:
        by_id = {"a": {"id": "a", "chain": ["b"]}, "b": {"id": "b", "chain": ["a"]}}
        with self.assertRaises(sc.ChainError) as ctx:
            sc._expand(by_id, ["a"], 3)
        self.assertIn("cycle", str(ctx.exception))
        by_id = {"a": {"id": "a", "chain": ["b"]}, "b": {"id": "b", "chain": ["c"]},
                 "c": {"id": "c", "chain": []}}
        with self.assertRaises(sc.ChainError) as ctx:
            sc._expand(by_id, ["a"], 1)
        self.assertIn("max_depth", str(ctx.exception))

    def test_missing_manifest_is_no_chains_ok(self) -> None:
        code, env = sc.run_chain(self.root, "alpha", goal="g")
        self.assertEqual((code, env["status"]), (sc.EXIT_OK, "no_chains"))


class CliTests(Fixture):
    def run_cli(self, *args: str, env: dict[str, str] | None = None
                ) -> subprocess.CompletedProcess[str]:
        e = dict(os.environ)
        if env:
            e.update(env)
        return subprocess.run([sys.executable, str(SCRIPT), *args],
                              capture_output=True, text=True, env=e)

    def test_check_exit_codes(self) -> None:
        self.write([entry()])
        proc = self.run_cli("check", "--repo", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("skill chains: ok", proc.stdout)
        self.write([entry(skills=["superpowers:nope"])])
        proc = self.run_cli("check", "--repo", str(self.root))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("nope", proc.stdout)
        proc = self.run_cli("check", "--repo", str(self.root / "nowhere"))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("missing", proc.stdout)

    def test_resolve_prints_json_and_rejects_bad_point(self) -> None:
        self.write([entry()])
        proc = self.run_cli("resolve", "--subcommand", "alpha",
                            "--repo", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["entries"][0]["id"], "alpha")
        proc = self.run_cli("resolve", "--subcommand", "alpha", "--point", "nope",
                            "--repo", str(self.root))
        self.assertEqual(proc.returncode, 2)
        proc = self.run_cli("resolve", "--subcommand", "alpha",
                            "--repo", str(self.root / "nowhere"))
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout)["entries"], [])

    def test_run_cli_exit_codes_and_streams(self) -> None:
        self.write([entry()])
        proc = self.run_cli("run", "--subcommand", "alpha", "--goal", "g",
                            "--repo", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["status"], "ok")
        self.assertIn("skill_chains:", proc.stderr)
        self.write([entry(skills=["superpowers:verify"])])
        proc = self.run_cli("run", "--subcommand", "alpha", "--goal", "g",
                            "--repo", str(self.root))
        self.assertEqual(proc.returncode, sc.EXIT_SKILL)
        self.assertEqual(json.loads(proc.stdout)["status"], "skill_failed")
        self.write([entry(requires=["goal"])])
        proc = self.run_cli("run", "--subcommand", "alpha", "--repo", str(self.root))
        self.assertEqual(proc.returncode, sc.EXIT_USAGE)
        self.write([entry()])
        proc = self.run_cli("run", "--subcommand", "alpha", "--goal", "g",
                            "--phase", "0", "--repo", str(self.root))
        self.assertEqual(proc.returncode, 2)

    def test_invalid_manifest_is_exit_1_json(self) -> None:
        self.write([entry(skills=["superpowers:nope"])])
        proc = self.run_cli("run", "--subcommand", "alpha", "--goal", "g",
                            "--repo", str(self.root))
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["status"], "invalid_manifest")

    def test_self_test_exits_0(self) -> None:
        self.assertEqual(self.run_cli("--self-test").returncode, 0)


class BriefWiringTests(unittest.TestCase):
    """Cross-referenced Cursor-plugin skills in the fan-out worker brief."""

    def setUp(self) -> None:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import multiwb_support as sup
        self.sup = sup
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.fd = sup.load_fanout("fanout_dispatch_skill_refs")
        self.repo, self.registry = sup.make_repo(self._tmp.name, {"tool-a": 1, "tool-b": 1})
        cur = self.repo / "plugins/cursor-team-kit/skills/fix-ci"
        cur.mkdir(parents=True)
        (cur / "SKILL.md").write_text(
            "---\nname: fix-ci\ndescription: Fix CI\n---\n", encoding="utf-8")

    def dispatch(self, skills: list[str]) -> tuple[int, dict[str, Any]]:
        tool = next(t for t in self.registry["tools"] if t["name"] == "tool-a")
        tool["skills"] = skills
        result: tuple[int, dict[str, Any]] = self.fd.dispatch(
            self.repo, self.registry,
            {"goal": "g", "units": [
                {"id": "u1", "task": "do u1", "tool": "tool-a",
                 "verify": "true"}]})
        return result

    def test_tool_skills_render_a_cross_referenced_section_in_the_brief(self) -> None:
        code, out = self.dispatch(["fix-ci"])
        brief = (self.repo / out["units"][0]["assignments"][0]).read_text(encoding="utf-8")
        self.assertEqual(code, 0)
        self.assertIn("## Cross-referenced skills", brief)
        self.assertIn("- fix-ci: plugins/cursor-team-kit/skills/fix-ci/SKILL.md - Fix CI",
                      brief)
        self.assertLess(brief.index("## Task"), brief.index("## Cross-referenced skills"))
        self.assertLess(brief.index("## Cross-referenced skills"), brief.index("## Bar"))

    def test_cross_referenced_section_precedes_the_superpowers_discipline(self) -> None:
        reg = self.repo / "omp-plugin" / "registry"
        reg.mkdir(parents=True)
        (reg / "superpowers.json").write_text(json.dumps({
            "schema_version": 1, "enabled": True, "pack": "superpowers",
            "precedence": ["p"], "excluded": {},
            "skills": {"tdd": {"audience": "worker", "iron_law": "L", "directives": ["d"]}},
            "always": [], "attach": {"tool-a": ["tdd"]},
            "flow": [{"step": "s", "tool": "tool-a", "skills": ["tdd"]}],
        }), encoding="utf-8")
        d = self.repo / "superpowers/skills/tdd"
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text("---\nname: tdd\ndescription: TDD\n---\nL\n",
                                    encoding="utf-8")
        code, out = self.dispatch(["fix-ci"])
        brief = (self.repo / out["units"][0]["assignments"][0]).read_text(encoding="utf-8")
        self.assertEqual(code, 0)
        refs = brief.index("## Cross-referenced skills")
        disc = brief.index("## Superpowers discipline")
        self.assertLess(brief.index("## Task"), refs)
        self.assertLess(refs, disc)
        self.assertLess(disc, brief.index("## Bar"))

    def test_no_section_without_declared_skills(self) -> None:
        code, out = self.dispatch([])
        brief = (self.repo / out["units"][0]["assignments"][0]).read_text(encoding="utf-8")
        self.assertNotIn("Cross-referenced skills", brief)


class RunnerWiringTests(unittest.TestCase):
    """The runner work order carries the overlay's Superpowers skills."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
        spec2 = importlib.util.spec_from_file_location(
            "runner_skill_chains_ut", REPO / "omp-plugin/scripts/runner.py")
        assert spec2 is not None and spec2.loader is not None
        self.runner = importlib.util.module_from_spec(spec2)
        sys.modules[spec2.name] = self.runner
        spec2.loader.exec_module(self.runner)
        self.reg = self.runner._fixture_registry()
        for name in ("fix", "build", "quick"):
            p = self.repo / f"plugins/pstack/skills/poteto-mode/playbooks/{name}.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("# w\n", encoding="utf-8")

    def install_overlay(self) -> None:
        reg = self.repo / "omp-plugin" / "registry"
        reg.mkdir(parents=True, exist_ok=True)
        (reg / "superpowers.json").write_text(json.dumps({
            "schema_version": 1, "enabled": True, "pack": "superpowers",
            "precedence": ["p"], "excluded": {},
            "skills": {"tdd": {"audience": "worker", "iron_law": "L", "directives": ["d"]},
                       "verify": {"audience": "worker", "iron_law": None, "directives": ["d"]}},
            "always": ["verify"], "attach": {"alpha-fix": ["tdd"]},
            "flow": [{"step": "s", "tool": "alpha-fix", "skills": ["tdd"]}],
        }), encoding="utf-8")
        for name in ("tdd", "verify"):
            d = self.repo / "superpowers/skills" / name
            d.mkdir(parents=True)
            (d / "SKILL.md").write_text(f"---\nname: {name}\n---\n", encoding="utf-8")

    def test_work_order_and_preview_carry_the_overlay_skills(self) -> None:
        self.install_overlay()
        code, dry = self.runner.dispatch(self.repo, self.reg, prompt="alpha fix",
                                         dry_run=True)
        self.assertEqual(code, 0)
        self.assertEqual(dry["work_order_preview"]["superpowers"], ["tdd", "verify"])
        code, out = self.runner.dispatch(self.repo, self.reg, prompt="alpha fix")
        self.assertEqual(code, 0)
        self.assertEqual(out["work_order"]["superpowers"], ["tdd", "verify"])
        self.assertNotIn("superpowers", out["work_order"]["skills"])

    def test_no_overlay_keeps_the_list_empty(self) -> None:
        code, out = self.runner.dispatch(self.repo, self.reg, prompt="alpha fix")
        self.assertEqual(code, 0)
        self.assertEqual(out["work_order"]["superpowers"], [])

    def test_env_switch_off_empties_the_list(self) -> None:
        self.install_overlay()
        with mock.patch.dict(os.environ, {"GSD_POTETO_SUPERPOWERS": "off"}):
            code, out = self.runner.dispatch(self.repo, self.reg, prompt="alpha fix")
        self.assertEqual(out["work_order"]["superpowers"], [])


if __name__ == "__main__":
    unittest.main()
