"""Stdlib unittest suite for Core 40 F4 (checkpoint-granular resume).

Covers omp-plugin/scripts/run_resume.py: a run killed mid-flight
(abandoned after two of four step checkpoints) plans its resume from
the exact next step, and the resumed run reaches the same verdict as
an uninterrupted control run. Import is by path via importlib,
mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "run_resume.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_resume_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


run_resume = _load()
runner = run_resume.runner


class TestCheckpointResume(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = runner._fixture_registry()
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        playbooks = self.repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        self.result = run_resume.exercise(self.repo, self.registry)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_plan_at_kill_names_the_next_step(self) -> None:
        plan = self.result["plan_at_kill"]
        self.assertEqual(plan["status"], "running")
        self.assertTrue(plan["interrupted"])
        self.assertEqual(plan["resume_from"], "verify-leg")
        self.assertEqual(plan["checkpoints_recorded"], ["gather", "build"])
        self.assertEqual(
            [(s["step"], s["checkpointed"]) for s in plan["steps"]],
            [("gather", True), ("build", True), ("verify-leg", False), ("report", False)],
        )

    def test_resumed_run_reaches_control_verdict(self) -> None:
        self.assertEqual(self.result["resumed_run"]["status"], "done")
        self.assertTrue(self.result["same_verdict"])
        self.assertEqual(
            self.result["resumed_run"]["verdict"], self.result["control_run"]["verdict"]
        )

    def test_plan_after_resume_is_complete(self) -> None:
        plan = self.result["plan_after_resume"]
        self.assertIsNone(plan["resume_from"])
        self.assertTrue(all(s["checkpointed"] for s in plan["steps"]))

    def test_exercise_ok(self) -> None:
        self.assertTrue(self.result["ok"])


if __name__ == "__main__":
    unittest.main()
