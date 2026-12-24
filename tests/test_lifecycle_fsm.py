"""Stdlib unittest suite for Core 40 F22 (FSM-verified lifecycle
transitions).

Covers omp-plugin/scripts/lifecycle_fsm.py: the canonical transition
table must match runner.TRANSITIONS exactly (no drift), the exercise
must cover every declared edge on fixture runs driven through the
real runner, and every illegal transition attempt must be refused
with the record byte-identical afterwards. Import is by path via
importlib, mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "lifecycle_fsm.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("lifecycle_fsm_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


lifecycle_fsm = _load()
runner = lifecycle_fsm.runner


class TestCanonicalTable(unittest.TestCase):
    def test_no_drift_from_runner(self) -> None:
        self.assertEqual(lifecycle_fsm.check_drift(), [])

    def test_table_shape(self) -> None:
        self.assertEqual(len(lifecycle_fsm.declared_edges()), 15)
        self.assertEqual(
            set(lifecycle_fsm.TERMINAL), {"done", "blocked", "failed"}
        )
        for state in lifecycle_fsm.TERMINAL:
            self.assertEqual(lifecycle_fsm.TRANSITIONS[state], ())

    def test_digest_is_stable_and_versioned(self) -> None:
        self.assertEqual(lifecycle_fsm.table_digest(), lifecycle_fsm.table_digest())
        self.assertEqual(len(lifecycle_fsm.table_digest()), 64)
        self.assertIn(lifecycle_fsm.TABLE_VERSION, lifecycle_fsm.pin_note())


class TestExercise(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = runner._fixture_registry()
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        playbooks = self.repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        self.log = lifecycle_fsm.exercise(self.repo, self.registry)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_every_declared_edge_covered(self) -> None:
        self.assertEqual(self.log["edges_missing"], [])
        self.assertEqual(
            {tuple(e) for e in self.log["edges_covered"]},
            set(lifecycle_fsm.declared_edges()),
        )

    def test_all_paths_end_terminal(self) -> None:
        for run in self.log["runs"]:
            self.assertIn(run["final_status"], lifecycle_fsm.TERMINAL)
            self.assertEqual(run["table_version"], lifecycle_fsm.TABLE_VERSION)
            self.assertEqual(run["table_digest"], lifecycle_fsm.table_digest())

    def test_illegal_attempts_refused_without_touching_records(self) -> None:
        self.assertTrue(self.log["illegal_attempts"])
        for attempt in self.log["illegal_attempts"]:
            self.assertTrue(attempt["refused"], attempt)
            self.assertTrue(attempt["record_unchanged"], attempt)

    def test_log_ok(self) -> None:
        self.assertTrue(self.log["ok"])


if __name__ == "__main__":
    unittest.main()
