"""Stdlib unittest suite for Core 40 F28/F39 (provenance + loop health).

Covers omp-plugin/scripts/provenance_graph.py: a run's provenance
chain queries end to end (selection -> transitions -> bus events ->
verdict -> evidence), a PR reference finds its chain, and
loop-health scores compute over recorded loops. Import is by path
via importlib, mirroring the other suites.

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
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "provenance_graph.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("provenance_graph_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


prov = _load()
runner = prov.runner
lifecycle_events = prov.lifecycle_events
lifecycle_fsm = lifecycle_events.lifecycle_fsm


class TestProvenanceGraph(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = runner._fixture_registry()
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        playbooks = self.repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        (playbooks / "build.md").write_text("# build\n", encoding="utf-8")
        _, out = runner.dispatch(self.repo, self.registry, prompt="alpha fix provenance suite")
        self.done_id = out["work_order"]["run_id"]
        lifecycle_events.drive_transition(self.repo, self.registry, self.done_id, "running", note="opened for PR #999")
        lifecycle_events.drive_transition(self.repo, self.registry, self.done_id, "verifying")
        verdict = {
            "leg": lifecycle_fsm.FIXTURE_LEG,
            "result": "pass",
            "checks": [
                {"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 0}},
                {"name": "playbook", "evidence": {"artefact": lifecycle_fsm.FIXTURE_LEG}},
            ],
        }
        lifecycle_events.drive_transition(self.repo, self.registry, self.done_id, "done", verdict=verdict)
        _, out = runner.dispatch(self.repo, self.registry, prompt="beta build loop health suite")
        self.live_id = out["work_order"]["run_id"]
        runner.transition(self.repo, self.registry, self.live_id, "running")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_chain_end_to_end(self) -> None:
        result = prov.chain(self.repo, self.done_id)
        self.assertTrue(result["end_to_end"], result["problems"])
        kinds = [link["kind"] for link in result["links"]]
        for expected in ("selection", "transition", "bus_event", "verdict", "evidence"):
            self.assertIn(expected, kinds)
        self.assertIs(result["bus_chain"]["verified"], True)

    def test_chain_for_pr_ref(self) -> None:
        found = prov.chain_for_ref(self.repo, "#999")
        self.assertEqual(found["runs"], [self.done_id])
        self.assertTrue(found["chains"][0]["end_to_end"])

    def test_loop_health_scores_compute(self) -> None:
        scores = prov.loop_health(self.repo)
        self.assertEqual(scores["tools"]["alpha-fix"]["score"], 100.0)
        self.assertIsNotNone(scores["overall"])
        self.assertEqual(scores["overall"]["runs"], 2)

    def test_stalled_loop_score_drops(self) -> None:
        scores = prov.loop_health(self.repo, now=time.time() + 7200)
        self.assertEqual(scores["tools"]["beta-build"]["stalled"], 1)
        self.assertLess(scores["tools"]["beta-build"]["score"], 100.0)


if __name__ == "__main__":
    unittest.main()
