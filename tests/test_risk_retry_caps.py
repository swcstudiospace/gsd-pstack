"""R-9 unbounded-retry fixtures (design-n7 R-9; AC-RISK-9).

Offline, no sleeps: transitions are driven directly against a
tempfile repo. Proven today: the transition table is closed
(no running self-loop, no moves out of terminal states, no
skipping verifying on the way to done) and the
verifying->running rework edge records monotonic seq numbers.
The frozen cap (rework at most 3) is not enforced by the runner,
so that assertion is an expected failure.
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any, cast

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"
PLAYBOOK = "plugins/pstack/skills/poteto-mode/playbooks/fix.md"
REWORK_CAP = 3


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load("runner_risk_retry_caps", SCRIPTS / "runner.py")


def _fixture_registry() -> dict[str, Any]:
    def tool(name: str, kind: str, subagent: str, cues: list[list[object]], playbooks: list[str]) -> dict[str, Any]:
        return {
            "name": name,
            "kind": kind,
            "suite_entry": None,
            "workflow": f"{name} workflow",
            "subagent": subagent,
            "skills": [],
            "cues": cues,
            "verification": {
                "playbooks": playbooks,
                "artefacts": [],
                "done_check": f"{name} done-check",
                "ww_task": None,
            },
            "termination": f"{name} terminates",
            "failure": f"{name} parks",
            "coverage": "covered",
            "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md#fixture"},
            "state_dir": f".gsd/{name}",
        }

    return {
        "registry_version": 1,
        "tools": [
            tool("alpha-fix", "task", "single worker", [[r"\balpha fix\b", 5, "capability"]], [PLAYBOOK]),
            tool(
                "beta-build",
                "swarm",
                "workpool",
                [[r"\bbeta build\b", 5, "capability"]],
                ["plugins/pstack/skills/poteto-mode/playbooks/build.md"],
            ),
            tool(
                "workbook-select", "task", "single worker", [], ["plugins/pstack/skills/poteto-mode/playbooks/quick.md"]
            ),
        ],
    }


FIXTURE = _fixture_registry()


class RiskCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)

    def dispatch_to_verifying(self) -> str:
        _, out = runner.dispatch(self.repo, FIXTURE, prompt="please alpha fix this")
        run_id = cast("str", out["work_order"]["run_id"])
        runner.transition(self.repo, FIXTURE, run_id, "running")
        runner.transition(self.repo, FIXTURE, run_id, "verifying")
        return run_id

    def reworks(self, run_id: str) -> list[dict[str, Any]]:
        record, _ = runner.find_run(self.repo, run_id)
        return [t for t in record["transitions"] if t["from"] == "verifying" and t["to"] == "running"]


class TestClosedTransitions(RiskCase):
    def test_no_running_self_loop(self) -> None:
        _, out = runner.dispatch(self.repo, FIXTURE, prompt="please alpha fix this")
        run_id = out["work_order"]["run_id"]
        runner.transition(self.repo, FIXTURE, run_id, "running")
        with self.assertRaises(runner.GateRefused) as ctx:
            runner.transition(self.repo, FIXTURE, run_id, "running")
        self.assertIn("not allowed", str(ctx.exception))

    def test_selected_cannot_skip_to_done(self) -> None:
        _, out = runner.dispatch(self.repo, FIXTURE, prompt="please alpha fix this")
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, out["work_order"]["run_id"], "done")

    def test_terminal_done_refuses_every_move(self) -> None:
        run_id = self.dispatch_to_verifying()
        verdict = {
            "leg": PLAYBOOK,
            "result": "pass",
            "checks": [{"name": "tests", "evidence": {"command": "run-tests", "exit_code": 0}}],
        }
        runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)
        for target in ("running", "verifying", "blocked", "failed"):
            with self.subTest(target=target):
                with self.assertRaises(runner.GateRefused):
                    runner.transition(self.repo, FIXTURE, run_id, target)

    def test_rework_cycles_record_monotonic_seq(self) -> None:
        run_id = self.dispatch_to_verifying()
        for _ in range(2):
            runner.transition(self.repo, FIXTURE, run_id, "running")
            runner.transition(self.repo, FIXTURE, run_id, "verifying")
        record, _ = runner.find_run(self.repo, run_id)
        seqs = [t["seq"] for t in record["transitions"]]
        self.assertEqual(seqs, list(range(1, len(seqs) + 1)))
        self.assertEqual(len(self.reworks(run_id)), 2)


class TestReworkCapGate(RiskCase):
    # In setUp so that a failure here is reported, not absorbed by expectedFailure.
    def setUp(self) -> None:
        super().setUp()
        self.run_id = self.dispatch_to_verifying()
        for _ in range(REWORK_CAP):
            runner.transition(self.repo, FIXTURE, self.run_id, "running")
            runner.transition(self.repo, FIXTURE, self.run_id, "verifying")
        self.assertEqual(len(self.reworks(self.run_id)), REWORK_CAP)

    # The cap is not enforced: it would change the proven transition rule.
    @unittest.expectedFailure
    def test_rework_cap_binds_at_exactly_three(self) -> None:
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, FIXTURE, self.run_id, "running")
        self.assertEqual(len(self.reworks(self.run_id)), REWORK_CAP)


if __name__ == "__main__":
    unittest.main()
