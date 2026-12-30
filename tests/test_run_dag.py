"""Stdlib unittest suite for Core 40 F34 (multi-run dependency DAG).

Covers omp-plugin/scripts/run_dag.py: a dependent run waits while its
prerequisite has no verdict, becomes ready when the prerequisite is
done, is blocked (not merely waiting) when it failed, waits on a
missing prerequisite, and cycles/self-dependency are refused at
declare time.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "run_dag.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_dag_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


dag = _load()
run_record = dag.run_record


class TestDag(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.state_dir = Path(self._tmp.name)
        self.runs_dir = self.state_dir / "runs"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _set_state(self, run_id: str, state: str) -> None:
        record = run_record.load_run(self.runs_dir, run_id)
        record["state"] = state
        run_record.save_run(record, self.runs_dir)

    def test_waits_then_ready(self) -> None:
        dag._fixture_run(self.runs_dir, "run-pre", "running")
        dag._fixture_run(self.runs_dir, "run-dep", "planned")
        dag.declare(self.state_dir, "run-dep", ["run-pre"])
        self.assertEqual(dag.check(self.state_dir, self.runs_dir, "run-dep")["status"], "waiting")
        self._set_state("run-pre", "done")
        self.assertEqual(dag.check(self.state_dir, self.runs_dir, "run-dep")["status"], "ready")

    def test_failed_blocks_and_missing_waits(self) -> None:
        dag._fixture_run(self.runs_dir, "run-fail", "failed")
        dag._fixture_run(self.runs_dir, "run-dep", "planned")
        dag.declare(self.state_dir, "run-dep", ["run-fail"])
        self.assertEqual(dag.check(self.state_dir, self.runs_dir, "run-dep")["status"], "blocked-failed")
        dag.declare(self.state_dir, "run-dep2", ["run-ghost"])
        verdict = dag.check(self.state_dir, self.runs_dir, "run-dep2")
        self.assertEqual(verdict["status"], "waiting")
        self.assertEqual(verdict["prerequisites"][0]["state"], "missing")

    def test_malformed_deps_file_is_dag_error(self) -> None:
        (self.state_dir / "run-deps.json").write_text('["not", "an", "object"]', encoding="utf-8")
        with self.assertRaises(dag.DagError):
            dag.check(self.state_dir, self.runs_dir, "run-dep")
        (self.state_dir / "run-deps.json").write_text('{"deps": [{"nope": 1}]}', encoding="utf-8")
        with self.assertRaises(dag.DagError):
            dag.load_deps(self.state_dir)

    def test_cycles_refused(self) -> None:
        dag.declare(self.state_dir, "run-a", ["run-b"])
        with self.assertRaises(dag.DagError):
            dag.declare(self.state_dir, "run-b", ["run-a"])
        with self.assertRaises(dag.DagError):
            dag.declare(self.state_dir, "run-a", ["run-a"])


if __name__ == "__main__":
    unittest.main()
