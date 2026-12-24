"""Superpowers overlay injected into fan-out worker briefs."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import multiwb_support as sup  # noqa: E402

LAW = "NO BUGS WITHOUT A FAILING TEST"
SECTION = "## Superpowers discipline"


def overlay_data() -> dict[str, Any]:
    return {
        "schema_version": 1, "enabled": True, "pack": "superpowers",
        "precedence": ["layered rule"], "excluded": {"meta": "not a step"},
        "skills": {
            "tdd": {"audience": "worker", "iron_law": LAW, "directives": ["test first"]},
            "verify": {"audience": "worker", "iron_law": None, "directives": ["run it"]},
            "wt": {"audience": "orchestrator", "iron_law": None, "directives": ["isolate"]},
        },
        "always": ["verify"], "attach": {"tool-a": ["tdd"], "tool-m": ["tdd"]},
        "flow": [{"step": "execute", "tool": "tool-a", "skills": ["wt", "tdd"]}],
    }


def install_overlay(repo: Path, data: dict[str, Any] | None = None, skills: Sequence[str] = ("tdd", "verify", "wt", "meta")) -> None:
    reg = repo / "omp-plugin" / "registry"
    reg.mkdir(parents=True, exist_ok=True)
    (reg / "superpowers.json").write_text(json.dumps(data or overlay_data()), encoding="utf-8")
    for name in skills:
        d = repo / "superpowers" / "skills" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: Use when {name} applies\n---\n{LAW if name == 'tdd' else ''}\n",
            encoding="utf-8")


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.fd = sup.load_fanout("fanout_dispatch_sp")
        self.repo, self.registry = sup.make_repo(self._tmp.name, {"tool-a": 1, "tool-b": 1, "tool-m": 2})

    def dispatch(self, units: list[dict[str, Any]], dry_run: bool=False) -> tuple[int, dict[str, Any], str]:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GSD_POTETO_SUPERPOWERS", None)
            code, out = self.fd.dispatch(self.repo, self.registry,
                                         {"goal": "g", "units": units}, dry_run=dry_run)
        return code, out, err.getvalue()

    @staticmethod
    def unit(uid: str, tool: str) -> dict[str, Any]:
        return {"id": uid, "task": f"do {uid}", "tool": tool,
                "verify": ["true", "true"] if tool == "tool-m" else "true"}

    def brief(self, out: dict[str, Any], uid: str, index: int=0) -> str:
        unit = next(u for u in out["units"] if u["id"] == uid)
        text: str = (self.repo / unit["assignments"][index]).read_text(encoding="utf-8")
        return text


class InjectionTests(Base):
    def test_without_an_overlay_briefs_and_manifest_are_unchanged(self) -> None:
        code, out, err = self.dispatch([self.unit("u1", "tool-a")])
        text = self.brief(out, "u1")
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("Superpowers", text)
        self.assertNotIn("superpowers", out["units"][0])
        self.assertNotIn("warnings", out)

    def test_overlay_adds_one_layered_section_between_task_and_bar(self) -> None:
        install_overlay(self.repo)
        _, out, _ = self.dispatch([self.unit("u1", "tool-a"), self.unit("u2", "tool-b")])
        a, b = self.brief(out, "u1"), self.brief(out, "u2")
        self.assertEqual(a.count(SECTION), 1)
        self.assertEqual(a.count("superpowers-applied: tool-a"), 1)
        self.assertLess(a.index("## Task"), a.index(SECTION))
        self.assertLess(a.index(SECTION), a.index("## Bar"))
        self.assertIn(f"Iron law: {LAW}", a)
        self.assertIn("### verify", a)
        self.assertIn(sup.marker("tool-a", 1), a)  # the workbook is still verbatim
        self.assertNotIn("### tdd", b)             # tool-b only carries the always set
        self.assertIn("### verify", b)
        self.assertNotIn("### wt", a)              # orchestrator skills never reach workers
        by_id = {u["id"]: u for u in out["units"]}
        self.assertEqual(by_id["u1"]["superpowers"], ["tdd", "verify"])
        self.assertEqual(by_id["u2"]["superpowers"], ["verify"])
        manifest = json.loads((self.repo / ".gsd/fanout-dispatch" / out["fanout_id"]
                               / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["units"][0]["superpowers"], ["tdd", "verify"])

    def test_every_workbook_brief_of_a_multi_workbook_unit_carries_the_section(self) -> None:
        install_overlay(self.repo)
        _, out, _ = self.dispatch([self.unit("m1", "tool-m")])
        for i in (0, 1):
            text = self.brief(out, "m1", i)
            self.assertEqual(text.count(SECTION), 1)
            self.assertIn(sup.marker("tool-m", i + 1), text)
            self.assertNotIn(sup.marker("tool-m", 2 - i), text)

    def test_the_section_is_the_only_difference_from_the_plain_brief(self) -> None:
        install_overlay(self.repo)
        overlay, _ = self.fd.superpowers.load(self.repo, env={})
        section = self.fd.superpowers.render(self.repo, overlay, "tool-a")
        unit = self.unit("u1", "tool-a")
        binding = {"tool": "tool-a", "run_id": "r1", "workbook": "wb.md"}
        plain = self.fd._render_assignment(unit, binding, "g", "STEPS", "wb.md")
        layered = self.fd._render_assignment(unit, binding, "g", "STEPS", "wb.md", discipline=section)
        self.assertEqual(layered, plain.replace("## Bar", section + "\n## Bar", 1))

    def test_dry_run_reports_the_overlay_and_writes_nothing(self) -> None:
        install_overlay(self.repo)
        _, out, _ = self.dispatch([self.unit("u1", "tool-a")], dry_run=True)
        self.assertEqual(out["units"][0]["superpowers"], ["tdd", "verify"])
        self.assertFalse((self.repo / ".gsd" / "fanout-dispatch").exists())


class SwitchAndDegradeTests(Base):
    def test_env_switch_restores_the_plain_brief(self) -> None:
        install_overlay(self.repo)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), mock.patch.dict(os.environ, {"GSD_POTETO_SUPERPOWERS": "off"}):
            _, out = self.fd.dispatch(self.repo, self.registry,
                                      {"goal": "g", "units": [self.unit("u1", "tool-a")]})
        self.assertNotIn("Superpowers", self.brief(out, "u1"))
        self.assertNotIn("superpowers", out["units"][0])
        self.assertEqual(err.getvalue(), "")

    def test_missing_pack_warns_and_dispatches_plain(self) -> None:
        install_overlay(self.repo, skills=())
        code, out, err = self.dispatch([self.unit("u1", "tool-a")])
        self.assertEqual(code, 0)
        self.assertIn("WARNING: superpowers pack not found", err)
        self.assertEqual(len(out["warnings"]), 1)
        self.assertNotIn("Superpowers", self.brief(out, "u1"))

    def test_malformed_overlay_is_a_usage_error_before_any_side_effect(self) -> None:
        data = overlay_data()
        data["enabled"] = "yes"
        install_overlay(self.repo, data)
        with self.assertRaises(self.fd.FanoutError) as ctx:
            self.dispatch([self.unit("u1", "tool-a")])
        self.assertIn("enabled", str(ctx.exception))
        self.assertFalse((self.repo / ".gsd" / "fanout-dispatch").exists())
        self.assertFalse((self.repo / ".gsd" / "tool-a").exists())


if __name__ == "__main__":
    unittest.main()
