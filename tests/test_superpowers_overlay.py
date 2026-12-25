"""Superpowers overlay: loading, degradation, rendering, drift checks."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "superpowers_overlay.py"
spec = importlib.util.spec_from_file_location("superpowers_overlay_ut", SCRIPT)
assert spec is not None and spec.loader is not None
so = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = so
spec.loader.exec_module(so)

LAW = "NO BUGS WITHOUT A FAILING TEST"


def setUpModule() -> None:
    # The developer's own overlay switch must not turn the overlay off under test.
    isolated = mock.patch.dict(os.environ)
    isolated.start()
    unittest.addModuleCleanup(isolated.stop)
    os.environ.pop(so.ENV_SWITCH, None)


def overlay_data() -> dict[str, Any]:
    return {
        "schema_version": 1, "enabled": True, "pack": "superpowers",
        "precedence": ["layered rule"],
        "excluded": {"meta": "not a step"},
        "skills": {
            "tdd": {"audience": "worker", "iron_law": LAW, "directives": ["test first"]},
            "verify": {"audience": "worker", "iron_law": None, "directives": ["run it"]},
            "plan-big": {"audience": "orchestrator", "iron_law": None, "directives": ["size it"]},
        },
        "always": ["verify"],
        "attach": {"alpha": ["tdd"]},
        "flow": [{"step": "execute", "tool": "alpha", "skills": ["plan-big", "tdd"]}],
    }


def write_skill(root: Path, name: str, body: str="", desc: str="Use when testing things") -> None:
    d = root / "superpowers" / "skills" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {desc}\n---\n{body}\n",
                                encoding="utf-8")


def make_repo(root: Path, data: dict[str, Any] | None = None,
              skills: tuple[str, ...] = ("tdd", "verify", "plan-big", "meta")) -> None:
    (root / "omp-plugin" / "registry").mkdir(parents=True)
    (root / so.OVERLAY_REL).write_text(json.dumps(data or overlay_data()), encoding="utf-8")
    (root / so.REGISTRY_REL).write_text(json.dumps({"tools": [{"name": "alpha"}, {"name": "beta"}]}),
                                        encoding="utf-8")
    for name in skills:
        write_skill(root, name, body=LAW if name == "tdd" else "")


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)


class RealRepoTests(unittest.TestCase):
    def test_shipped_overlay_passes_the_strict_check_against_the_pinned_pack(self) -> None:
        self.assertEqual(so.check(REPO), [])

    def test_every_attached_tool_resolves_only_worker_skills(self) -> None:
        overlay, warns = so.load(REPO, env={})
        self.assertEqual(warns, [])
        for tool in overlay["attach"]:
            for name in so.skills_for(overlay, tool):
                self.assertEqual(overlay["skills"][name]["audience"], "worker")


class DocsAndWiringTests(unittest.TestCase):
    def test_docs_name_every_skill_flow_step_and_the_switch(self) -> None:
        data = json.loads(so.overlay_path(REPO).read_text(encoding="utf-8"))
        doc = (REPO / "docs/core/SUPERPOWERS.md").read_text(encoding="utf-8")
        for name in list(data["skills"]) + list(data["excluded"]):
            self.assertIn(f"`{name}`", doc, name)
        for row in data["flow"]:
            self.assertIn(f"| {row['step']} | `{row['tool']}` |", doc, row["step"])
        self.assertIn(so.ENV_SWITCH, doc)

    def test_ci_runs_the_check_and_the_submodule_is_pinned_outside_auto_bump(self) -> None:
        ci = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        self.assertIn("superpowers_overlay.py check", ci)
        self.assertIn('python3 "$script" --self-test', ci)
        bump = (REPO / ".github/workflows/submodule-bump.yml").read_text(encoding="utf-8")
        self.assertNotIn("superpowers", bump)


class LoadTests(Base):
    def test_valid_repo_loads_without_warnings(self) -> None:
        make_repo(self.root)
        overlay, warns = so.load(self.root, env={})
        self.assertEqual((overlay["pack"], warns), ("superpowers", []))

    def test_no_registry_file_is_plain_gsd_core(self) -> None:
        self.assertEqual(so.load(self.root, env={}), (None, []))

    def test_registry_flag_and_env_switch_both_disable(self) -> None:
        data = overlay_data()
        data["enabled"] = False
        make_repo(self.root, data)
        self.assertEqual(so.load(self.root, env={}), (None, []))
        data["enabled"] = True
        so.overlay_path(self.root).write_text(json.dumps(data), encoding="utf-8")
        for off in ("off", "0", "FALSE", "no"):
            self.assertEqual(so.load(self.root, env={so.ENV_SWITCH: off}), (None, []), off)
        self.assertIsNotNone(so.load(self.root, env={so.ENV_SWITCH: "on"})[0])

    def test_missing_pack_degrades_with_one_warning_naming_the_path(self) -> None:
        make_repo(self.root, skills=())
        overlay, warns = so.load(self.root, env={})
        self.assertIsNone(overlay)
        self.assertEqual(len(warns), 1)
        self.assertIn("superpowers/skills", warns[0])

    def test_missing_skill_is_dropped_everywhere_with_a_warning(self) -> None:
        make_repo(self.root, skills=("verify", "plan-big", "meta"))
        overlay, warns = so.load(self.root, env={})
        self.assertEqual(len(warns), 1)
        self.assertIn("'tdd'", warns[0])
        self.assertNotIn("tdd", overlay["skills"])
        self.assertEqual(overlay["attach"]["alpha"], [])
        self.assertEqual(overlay["flow"][0]["skills"], ["plan-big"])
        self.assertEqual(so.skills_for(overlay, "alpha"), ["verify"])

    def test_malformed_registry_raises_naming_the_key(self) -> None:
        data = overlay_data()
        data["skills"]["tdd"]["directives"] = []
        make_repo(self.root, data)
        with self.assertRaises(so.OverlayError) as ctx:
            so.load(self.root, env={})
        self.assertIn("skills.tdd.directives", str(ctx.exception))
        so.overlay_path(self.root).write_text("{oops", encoding="utf-8")
        with self.assertRaises(so.OverlayError):
            so.load(self.root, env={})


class ShapeTests(unittest.TestCase):
    def errors(self, mutate: Callable[[dict[str, Any]], object]) -> list[str]:
        data = overlay_data()
        mutate(data)
        return cast("list[str]", so.validate_shape(data))

    def test_each_rule_is_named(self) -> None:
        cases: dict[str, Callable[[dict[str, Any]], object]] = {
            "schema_version": lambda d: d.update(schema_version=True),
            "enabled": lambda d: d.update(enabled=1),
            "pack": lambda d: d.update(pack="Bad Pack"),
            "precedence": lambda d: d.update(precedence=[]),
            "excluded": lambda d: d.update(excluded={"x": ""}),
            "skills.tdd.audience": lambda d: d["skills"]["tdd"].update(audience="both"),
            "skills.tdd.iron_law": lambda d: d["skills"]["tdd"].update(iron_law="a\nb"),
            "skills.tdd.directives": lambda d: d["skills"]["tdd"].update(directives=["x" * 301]),
            "also listed under excluded": lambda d: d["excluded"].update(tdd="dup"),
            "always: unknown skill": lambda d: d.update(always=["ghost"]),
            "attach.alpha: duplicate": lambda d: d["attach"].update(alpha=["tdd", "tdd"]),
            "attach.alpha: 'plan-big' is not a worker": lambda d: d["attach"].update(alpha=["plan-big"]),
            "flow[1]: duplicate step": lambda d: d["flow"].append(dict(d["flow"][0])),
            "flow[0]": lambda d: d["flow"][0].pop("tool"),
        }
        for needle, mutate in cases.items():
            errs = self.errors(mutate)
            self.assertTrue(any(needle in e for e in errs), (needle, errs))

    def test_a_null_skill_row_that_is_referenced_is_reported(self) -> None:
        errs = self.errors(lambda d: d["skills"].update(tdd=None))
        self.assertIn("skills.tdd: must be an object", errs)

    def test_empty_always_is_allowed(self) -> None:
        self.assertEqual(self.errors(lambda d: d.update(always=[])), [])


class ResolveRenderTests(Base):
    def setUp(self) -> None:
        super().setUp()
        make_repo(self.root)
        self.overlay, _ = so.load(self.root, env={})

    def test_attached_skills_come_first_then_always_without_duplicates(self) -> None:
        self.assertEqual(so.skills_for(self.overlay, "alpha"), ["tdd", "verify"])
        self.assertEqual(so.skills_for(self.overlay, "beta"), ["verify"])
        self.overlay["attach"]["beta"] = ["verify"]
        self.assertEqual(so.skills_for(self.overlay, "beta"), ["verify"])
        self.assertEqual(so.skills_for(None, "alpha"), [])

    def test_render_is_source_attributed_and_carries_the_iron_law(self) -> None:
        out = so.render(self.root, self.overlay, "alpha")
        self.assertIn(f"{so.MARKER_PREFIX} alpha", out)
        self.assertIn("layered rule", out)
        self.assertIn("### tdd", out)
        self.assertIn("Source: superpowers/skills/tdd/SKILL.md", out)
        self.assertIn(f"Iron law: {LAW}", out)
        self.assertIn("Use when: testing things", out)
        self.assertNotIn("plan-big", out)  # orchestrator skills never reach workers
        self.assertEqual(out.count(so.MARKER_PREFIX), 1)
        self.assertTrue(so.has_marker(out))
        self.assertEqual(out, so.render(self.root, self.overlay, "alpha"))

    def test_nothing_applies_renders_empty(self) -> None:
        self.overlay["always"] = []
        self.assertEqual(so.render(self.root, self.overlay, "beta"), "")

    def test_flow_lists_audience_and_source(self) -> None:
        row = so.flow(self.overlay)[0]
        self.assertEqual([s["name"] for s in row["skills"]], ["plan-big", "tdd"])
        self.assertEqual(row["skills"][0]["audience"], "orchestrator")
        self.assertEqual(row["skills"][1]["source"], "superpowers/skills/tdd/SKILL.md")


class CheckTests(Base):
    def test_clean_fixture_passes(self) -> None:
        make_repo(self.root)
        self.assertEqual(so.check(self.root), [])

    def test_drift_cases_are_each_reported(self) -> None:
        make_repo(self.root)
        write_skill(self.root, "newcomer")
        self.assertTrue(any("'newcomer' is neither" in e for e in so.check(self.root)))
        (self.root / "superpowers/skills/newcomer/SKILL.md").unlink()
        (self.root / "superpowers/skills/newcomer").rmdir()
        (self.root / "superpowers/skills/verify/SKILL.md").unlink()
        self.assertTrue(any("'verify' is not in the pack" in e for e in so.check(self.root)))
        write_skill(self.root, "verify")
        write_skill(self.root, "tdd", body="no law here")
        self.assertTrue(any("not found verbatim" in e for e in so.check(self.root)))
        (self.root / "superpowers/skills/tdd/SKILL.md").write_text(
            f"---\nname: other\n---\n{LAW}\n", encoding="utf-8")
        self.assertTrue(any("frontmatter name differs" in e for e in so.check(self.root)))

    def test_unknown_registry_tools_are_reported(self) -> None:
        data = overlay_data()
        data["attach"]["ghost"] = ["tdd"]
        data["flow"][0]["tool"] = "phantom"
        make_repo(self.root, data)
        errs = so.check(self.root)
        self.assertTrue(any("attach.ghost" in e for e in errs))
        self.assertTrue(any("flow[0].tool" in e for e in errs))

    def test_missing_pack_and_missing_file_fail_closed(self) -> None:
        make_repo(self.root, skills=())
        self.assertTrue(any("not checked out" in e for e in so.check(self.root)))
        self.assertTrue(any("missing" in e for e in so.check(self.root / "nowhere")))


class CliTests(Base):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)

    def test_check_exit_codes(self) -> None:
        make_repo(self.root)
        self.assertEqual(self.run_cli("check", "--repo", str(self.root)).returncode, 0)
        write_skill(self.root, "extra")
        proc = self.run_cli("check", "--repo", str(self.root))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("extra", proc.stdout)

    def test_resolve_render_and_flow_output(self) -> None:
        make_repo(self.root)
        got = json.loads(self.run_cli("resolve", "--tool", "alpha", "--repo", str(self.root)).stdout)
        self.assertEqual(got["skills"], ["tdd", "verify"])
        self.assertIn("### tdd", self.run_cli("render", "--tool", "alpha", "--repo", str(self.root)).stdout)
        self.assertEqual(json.loads(self.run_cli("flow", "--repo", str(self.root)).stdout)[0]["step"], "execute")

    def test_malformed_registry_is_exit_2_with_a_message(self) -> None:
        make_repo(self.root)
        so.overlay_path(self.root).write_text("{", encoding="utf-8")
        proc = self.run_cli("resolve", "--tool", "alpha", "--repo", str(self.root))
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("Traceback", proc.stderr)

    def test_missing_pack_warns_on_stderr_and_resolves_nothing(self) -> None:
        make_repo(self.root, skills=())
        proc = self.run_cli("resolve", "--tool", "alpha", "--repo", str(self.root))
        self.assertEqual(proc.returncode, 0)
        self.assertIn("WARNING:", proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["skills"], [])

    def test_self_test_exits_0(self) -> None:
        self.assertEqual(self.run_cli("--self-test").returncode, 0)


if __name__ == "__main__":
    unittest.main()
