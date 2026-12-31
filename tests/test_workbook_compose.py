"""Stdlib unittest suite for Core 40 F29 (workbook composition).

Covers omp-plugin/scripts/workbook_compose.py: two workbooks compose
into exactly one gated run record (created through run_record, state
planned, legs in order with playbook digests), plan-only creates
nothing, and a broken contract / unknown / repeated / single workbook
refuses with no record created.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "workbook_compose.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("workbook_compose_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


wc = _load()
run_record = wc.run_record


class TestCompose(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        wc._fixture_repo(self.repo)
        self.runs_dir = self.repo / "runs"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_two_workbooks_one_gated_run(self) -> None:
        plan = wc.compose(self.repo, ["wb-a", "wb-b"], runs_dir=self.runs_dir, run_id="run-1")
        self.assertEqual(plan["state"], "planned")
        self.assertEqual([leg["tool"] for leg in plan["legs"]], ["wb-a", "wb-b"])
        self.assertTrue(all(len(leg["playbook_sha256"]) == 64 for leg in plan["legs"]))
        records = run_record.list_runs(self.runs_dir)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["tool"], wc.COMPOSE_TOOL)
        self.assertEqual(records[0]["composition"]["legs"], plan["legs"])

    def test_legs_carry_entry_point_digest(self) -> None:
        plan = wc.compose(self.repo, ["wb-a", "wb-b"], runs_dir=self.runs_dir, run_id="run-entry")
        self.assertTrue(all(len(leg["entry_point_sha256"] or "") == 64 for leg in plan["legs"]))
        records = run_record.list_runs(self.runs_dir)
        self.assertEqual(records[0]["composition"]["legs"], plan["legs"])

    def test_save_failure_rolls_back_record(self) -> None:
        real_save = run_record.save_run

        def _boom(record: object, runs_dir: object = None) -> object:
            raise run_record.RunRecordError("simulated save failure")

        run_record.save_run = _boom  # type: ignore[assignment]
        try:
            with self.assertRaises(wc.ComposeError):
                wc.compose(self.repo, ["wb-a", "wb-b"], runs_dir=self.runs_dir, run_id="run-orphan")
        finally:
            run_record.save_run = real_save  # type: ignore[assignment]
        self.assertEqual(run_record.list_runs(self.runs_dir), [])

    def test_plan_only_creates_nothing(self) -> None:
        plan = wc.compose(self.repo, ["wb-a", "wb-b"], runs_dir=self.runs_dir, plan_only=True)
        self.assertIsNone(plan["run_id"])
        self.assertEqual(run_record.list_runs(self.runs_dir), [])

    def test_refusals_create_nothing(self) -> None:
        for bad in (
            ["wb-a", "wb-broken"],
            ["wb-a", "ghost"],
            ["wb-a", "wb-a"],
            ["wb-a"],
            ["wb-a", "wb-swarm"],
        ):
            with self.assertRaises(wc.ComposeError):
                wc.compose(self.repo, bad, runs_dir=self.runs_dir, run_id="run-x")
        self.assertEqual(run_record.list_runs(self.runs_dir), [])


if __name__ == "__main__":
    unittest.main()
