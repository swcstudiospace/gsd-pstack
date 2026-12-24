"""Stdlib unittest suite for Core 40 F21 (graph-native run model).

Covers omp-plugin/scripts/run_graph.py: querying a recorded run
returns its phase path (the record's own transition sequence) and
its verdict provenance (result, leg, per-check evidence with
artefact digests resolved against the repo). Import is by path via
importlib, mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import IO, Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "run_graph.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_graph_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


run_graph = _load()
runner = run_graph.runner
lifecycle_fsm = run_graph.lifecycle_fsm


class TestQuery(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = runner._fixture_registry()
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        playbooks = self.repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        _, out = runner.dispatch(self.repo, self.registry, prompt="alpha fix graph suite")
        self.run_id = out["work_order"]["run_id"]
        runner.transition(self.repo, self.registry, self.run_id, "running")
        runner.transition(self.repo, self.registry, self.run_id, "verifying")
        verdict = {
            "leg": lifecycle_fsm.FIXTURE_LEG,
            "result": "pass",
            "checks": [
                {"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 0}},
                {"name": "playbook", "evidence": {"artefact": lifecycle_fsm.FIXTURE_LEG}},
            ],
        }
        runner.transition(self.repo, self.registry, self.run_id, "done", verdict=verdict)
        self.result = run_graph.query_run(self.repo, self.run_id)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_phase_path(self) -> None:
        self.assertEqual(
            self.result["phase_path"], ["selected", "running", "verifying", "done"]
        )
        self.assertEqual(self.result["status"], "done")

    def test_verdict_provenance(self) -> None:
        provenance = self.result["verdict_provenance"]
        self.assertEqual(provenance["result"], "pass")
        self.assertEqual(provenance["leg"], lifecycle_fsm.FIXTURE_LEG)
        by_kind = {check["kind"]: check for check in provenance["checks"]}
        self.assertEqual(by_kind["command"]["exit_code"], 0)
        self.assertTrue(by_kind["artefact"]["exists"])
        self.assertEqual(len(by_kind["artefact"]["digest"]), 64)

    def test_subgraph_shape(self) -> None:
        kinds = {node["kind"] for node in self.result["nodes"]}
        self.assertTrue({"run", "tool", "state", "workbook", "evidence"} <= kinds)
        edge_kinds = {edge["kind"] for edge in self.result["edges"]}
        self.assertTrue({"EXECUTES", "TRAVERSED", "VERIFIED_BY", "EVIDENCED_BY"} <= edge_kinds)

    def test_whole_store_build(self) -> None:
        graph = run_graph.build_graph(self.repo)
        self.assertEqual(graph["runs_queried"], 1)
        self.assertEqual(graph["skipped"], [])

    def test_unknown_run_raises(self) -> None:
        with self.assertRaises(runner.RunnerError):
            run_graph.query_run(self.repo, "run-00000000T000000Z-nope")

    def test_artefact_symlink_loop_reports_missing(self) -> None:
        loop = self.repo / "loop"
        loop.write_text("data", encoding="utf-8")
        _, out = runner.dispatch(self.repo, self.registry, prompt="alpha fix loop probe")
        run_id = out["work_order"]["run_id"]
        runner.transition(self.repo, self.registry, run_id, "running")
        runner.transition(self.repo, self.registry, run_id, "verifying")
        verdict = {
            "leg": lifecycle_fsm.FIXTURE_LEG,
            "result": "pass",
            "checks": [
                {"name": "loop", "evidence": {"artefact": "loop"}},
            ],
        }
        runner.transition(self.repo, self.registry, run_id, "done", verdict=verdict)
        # The artefact turns into a symlink loop after the run completed.
        loop.unlink()
        try:
            loop.symlink_to(loop)
        except OSError:
            self.skipTest("symlinks unavailable")
        result = run_graph.query_run(self.repo, run_id)
        artefact = result["verdict_provenance"]["checks"][0]
        self.assertFalse(artefact["exists"])
        self.assertIsNone(artefact["digest"])
        graph = run_graph.build_graph(self.repo)
        self.assertEqual(graph["runs_queried"], 2)

    def test_artefact_unreadable_reports_missing(self) -> None:
        artefact_path = self.repo / "unreadable.txt"
        artefact_path.write_text("data", encoding="utf-8")
        _, out = runner.dispatch(self.repo, self.registry, prompt="alpha fix denied probe")
        run_id = out["work_order"]["run_id"]
        runner.transition(self.repo, self.registry, run_id, "running")
        runner.transition(self.repo, self.registry, run_id, "verifying")
        verdict = {
            "leg": lifecycle_fsm.FIXTURE_LEG,
            "result": "pass",
            "checks": [
                {"name": "denied", "evidence": {"artefact": "unreadable.txt"}},
            ],
        }
        runner.transition(self.repo, self.registry, run_id, "done", verdict=verdict)
        real_open = Path.open

        def _denied_open(self: Path, *args: Any, **kwargs: Any) -> IO[Any]:
            if self.name == "unreadable.txt":
                raise PermissionError("denied")
            handle: IO[Any] = real_open(self, *args, **kwargs)
            return handle

        with mock.patch.object(Path, "open", _denied_open):
            result = run_graph.query_run(self.repo, run_id)
            graph = run_graph.build_graph(self.repo)
        artefact = result["verdict_provenance"]["checks"][0]
        self.assertFalse(artefact["exists"])
        self.assertIsNone(artefact["digest"])
        self.assertEqual(graph["runs_queried"], 2)


if __name__ == "__main__":
    unittest.main()
