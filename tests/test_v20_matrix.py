"""v20 phase 86: cross-cutting matrix - regression, add-a-skill, canary sweep."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_poteto_flow import (FakeGuard, FakePrClient, FakeTracker,  # noqa: E402
                                    PHASE, MILESTONE, build_workspace,
                                    chain_entry, make_work)

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "omp-plugin" / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"m_{name}", SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


fl = _load("poteto_flow")
cc = _load("core_contract")
pl = _load("phase_loop")


class EmptyRegistryRegressionTests(unittest.TestCase):
    """The shipped-empty manifest leaves the plain /gsd-poteto flow unchanged."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_workspace(self.root, entries=[])

    def test_empty_manifest_keeps_the_flow_behaviour(self) -> None:
        code, report = fl.run(self.root, goal="g", milestone_key=MILESTONE,
                              work=make_work(self.root), skip_gh=True,
                              sleep=lambda seconds: None)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["phases"][0]["status"], "complete")
        record = fl.load_state(self.root)["phases"][PHASE]
        for point in ("pre-discuss", "post-plan", "post-execute", "phase-audit"):
            self.assertEqual(record["points"][point]["status"], "not_attached",
                             point)
            self.assertEqual(record["points"][point]["exit_code"], 0)

    def test_empty_manifest_adds_no_attachment_record(self) -> None:
        code, payload = pl.dispatch_point(self.root, "post-plan", goal="g",
                                          phase=83)
        self.assertEqual(code, 0)
        self.assertEqual(payload["attachments"], [])
        self.assertEqual(payload["status"], "not_attached")


class AddASkillWorkedExampleTests(unittest.TestCase):
    """AC2: adding a skill is a manifest entry; no control-flow edit."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_manifest_entry_alone_invokes_the_new_skill(self) -> None:
        build_workspace(self.root, entries=[])
        code, payload = pl.dispatch_point(self.root, "post-plan", goal="g",
                                          phase=83)
        self.assertEqual(code, 0)
        self.assertEqual(payload["attachments"], [])

        manifest_path = (self.root / "omp-plugin" / "registry" /
                         "skill-chains.json")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["entries"].append(chain_entry())
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        code, payload = pl.dispatch_point(self.root, "post-plan", goal="g",
                                          phase=83)
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok")
        attachment = payload["attachments"][0]
        self.assertEqual(attachment["subcommand"], "alpha")
        self.assertEqual(attachment["skills"], ["tdd"])
        self.assertEqual(attachment["status"], "invoked")

    def test_new_entry_runs_inside_the_flow_with_no_code_change(self) -> None:
        build_workspace(self.root, entries=[chain_entry()])
        code, report = fl.run(self.root, goal="g", milestone_key=MILESTONE,
                              work=make_work(self.root), skip_gh=True,
                              sleep=lambda seconds: None)
        self.assertEqual(code, 0, report)
        record = fl.load_state(self.root)["phases"][PHASE]
        self.assertEqual(record["points"]["post-plan"]["attachments"][0]["status"],
                         "invoked")


class CanarySweepTests(unittest.TestCase):
    """AC10: no env-canary value in any artifact the flow writes."""

    CANARY = "C4NARY-" + "Q" * 14

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_workspace(self.root)
        self._old = os.environ.get(fl.CANARY_ENV)

    def tearDown(self) -> None:
        if self._old is None:
            os.environ.pop(fl.CANARY_ENV, None)
        else:
            os.environ[fl.CANARY_ENV] = self._old

    def _scan_gsd(self) -> list[str]:
        findings: list[str] = []
        gsd = self.root / ".gsd"
        if not gsd.exists():
            return findings
        for path in sorted(gsd.rglob("*")):
            if path.is_file():
                text = path.read_text(encoding="utf-8", errors="replace")
                for hit in cc.find_secrets(text, canary=self.CANARY):
                    findings.append(f"{path}: {hit['kind']}")
        return findings

    def test_canary_absent_from_every_artifact_after_blocked_run(self) -> None:
        os.environ[fl.CANARY_ENV] = self.CANARY

        def work(phase: object) -> tuple[int, dict[str, str]]:
            return 3, {"failure_class": "blocked_on_human",
                       "error": f"human needed for {self.CANARY}"}

        code, report = fl.run(self.root, goal=f"run for {self.CANARY}",
                              milestone_key=MILESTONE, work=work, skip_gh=True,
                              sleep=lambda seconds: None)
        self.assertEqual(code, 3)
        self.assertEqual(self._scan_gsd(), [])
        self.assertNotIn(self.CANARY, json.dumps(report))

    def test_canary_absent_after_full_happy_run(self) -> None:
        os.environ[fl.CANARY_ENV] = self.CANARY
        linear, notion = FakeTracker("L"), FakeTracker("N")
        client, guard = FakePrClient(), FakeGuard()
        code, report = fl.run(self.root, goal="g", milestone_key=MILESTONE,
                              work=make_work(self.root), linear=linear,
                              notion=notion, pr_client=client, guard=guard,
                              required_checks=["foundation"], skip_gh=True,
                              sleep=lambda seconds: None)
        self.assertEqual(code, 0, report)
        self.assertEqual(self._scan_gsd(), [])
        body_texts = []
        for record in linear.records.values():
            body_texts.append(json.dumps(record["payload"]))
        for record in notion.records.values():
            body_texts.append(json.dumps(record["payload"]))
        for text in body_texts:
            self.assertEqual(cc.find_secrets(text, canary=self.CANARY), [])


class StepOrderTests(unittest.TestCase):
    """The flow records steps in the documented order."""

    def test_steps_run_in_phase_order(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            build_workspace(root, entries=[chain_entry()])
            code, report = fl.run(root, goal="g", milestone_key=MILESTONE,
                                  work=make_work(root), skip_gh=True,
                                  sleep=lambda seconds: None)
            self.assertEqual(code, 0, report)
            steps = [step["step"] for step in report["phases"][0]["steps"]]
            self.assertEqual(steps,
                             ["pre-discuss", "worker", "post-plan",
                              "post-execute", "phase-audit", "verify"])


if __name__ == "__main__":
    unittest.main()
