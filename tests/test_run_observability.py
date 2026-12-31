"""Stdlib unittest suite for Core 40 F6/F8/F10 (run observability).

Covers omp-plugin/scripts/run_observability.py: the heartbeat health
view surfaces a stalled run, cost attribution reconciles to raw
counts exactly, and the history query returns full records by
verdict/tool/date/cost. Import is by path via importlib, mirroring
the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "run_observability.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_observability_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


obs = _load()
runner = obs.runner
lifecycle_fsm = obs.lifecycle_events.lifecycle_fsm


class TestObservability(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = runner._fixture_registry()
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        playbooks = self.repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        (playbooks / "build.md").write_text("# build\n", encoding="utf-8")
        _, out = runner.dispatch(self.repo, self.registry, prompt="alpha fix observability suite")
        self.done_id = out["work_order"]["run_id"]
        runner.transition(self.repo, self.registry, self.done_id, "running")
        runner.transition(self.repo, self.registry, self.done_id, "verifying")
        verdict = {
            "leg": lifecycle_fsm.FIXTURE_LEG,
            "result": "pass",
            "checks": [{"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 0}}],
        }
        runner.transition(self.repo, self.registry, self.done_id, "done", verdict=verdict)
        _, out = runner.dispatch(self.repo, self.registry, prompt="beta build observability suite")
        self.live_id = out["work_order"]["run_id"]
        runner.transition(self.repo, self.registry, self.live_id, "running")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_health_totals_reconcile(self) -> None:
        view = obs.health(self.repo)
        self.assertTrue(view["totals"]["reconciled"])
        self.assertEqual(view["totals"]["runs"], 2)
        self.assertEqual(view["totals"]["terminal"], 1)

    def test_stalled_driver_surfaces_gap(self) -> None:
        view = obs.health(self.repo, now=time.time() + 7200)
        by_id = {r["run_id"]: r for r in view["runs"]}
        self.assertEqual(by_id[self.live_id]["state"], "stalled")
        self.assertGreater(by_id[self.live_id]["heartbeat_gap_seconds"], 3600)
        self.assertEqual(by_id[self.done_id]["state"], "terminal")

    def test_costs_reconcile_exactly(self) -> None:
        report = obs.costs(self.repo)
        self.assertTrue(report["reconciled"])
        self.assertEqual(report["attributed_totals"], report["raw_totals"])
        done = [e for e in report["per_run"] if e["run_id"] == self.done_id][0]
        self.assertEqual(done["transitions"], 4)
        self.assertEqual(done["verdict_checks"], 1)

    def test_query_by_verdict_tool_and_id(self) -> None:
        self.assertEqual(obs.query(self.repo, verdict="pass")["matched"], 1)
        self.assertEqual(obs.query(self.repo, tool="beta-build")["matched"], 1)
        found = obs.query(self.repo, run_id=self.done_id)
        self.assertEqual(found["matched"], 1)
        self.assertEqual(found["runs"][0]["record"]["status"], "done")
        self.assertEqual(obs.query(self.repo, verdict="fail")["matched"], 0)


if __name__ == "__main__":
    unittest.main()
