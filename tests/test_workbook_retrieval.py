"""Stdlib unittest suite for Core 40 F24 (semantic workbook retrieval)
+ F25 (graph-shape cost forecasting).

Covers omp-plugin/scripts/workbook_retrieval.py: retrieval over the
runner's fixture registry must return the known-correct workbook for
each fixture brief, and the forecast report over synthetic records
with a known cost law must score every run and report a small mean
absolute percentage error. Import is by path via importlib, mirroring
the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "workbook_retrieval.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "workbook_retrieval_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


wr = _load()
runner = wr.runner


def _record(nodes: int, seconds: float) -> dict[str, Any]:
    base = datetime(2026, 1, 1, 0, 0, 0)
    states = ["selected", "running", "verifying", "done"]
    transitions = []
    for i in range(nodes):
        at = base + timedelta(seconds=seconds * i / max(nodes - 1, 1))
        transitions.append({"seq": i + 1, "to": states[min(i, 3)],
                            "at": at.isoformat() + "Z"})
    return {"transitions": transitions}


class TestRetrieval(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = runner._fixture_registry()
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        playbooks = self.repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text(
            "# fix\nRepair the defect, alpha fix workflow, verify the repair.\n",
            encoding="utf-8")
        (playbooks / "build.md").write_text(
            "# build\nAssemble the artefact, beta build workflow, verify the build.\n",
            encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_fixture_briefs_return_proven_workbook(self) -> None:
        for case in wr.RETRIEVAL_FIXTURES:
            top = wr.retrieve(self.repo, self.registry, case["brief"], top=1)
            self.assertEqual(len(top), 1)
            self.assertEqual(top[0]["workbook"], case["workbook"],
                             case["brief"])

    def test_ranking_carries_scores(self) -> None:
        ranked = wr.retrieve(self.repo, self.registry,
                             "please alpha fix this", top=2)
        self.assertEqual(ranked[0]["tool"], "alpha-fix")
        self.assertGreater(ranked[0]["combined"], 0.0)
        self.assertIn("cosine", ranked[0])
        self.assertIn("match_score", ranked[0])


class TestForecast(unittest.TestCase):
    def test_report_scores_runs_and_reports_error(self) -> None:
        records = [_record(n, 10.0 * n) for n in (2, 3, 4, 5, 6)]
        report = wr.forecast_report(records)
        self.assertEqual(report["runs_scored"], 5)
        self.assertEqual(report["runs_skipped_no_timestamps"], 0)
        self.assertIsNotNone(report["mean_abs_pct_error"])
        self.assertLess(report["mean_abs_pct_error"], 25.0)

    def test_records_without_timestamps_are_skipped_and_counted(self) -> None:
        report = wr.forecast_report([{"transitions": [{"to": "selected"}]}])
        self.assertEqual(report["runs_scored"], 0)
        self.assertEqual(report["runs_skipped_no_timestamps"], 1)

    def test_shape_counts_transitions(self) -> None:
        shape = wr.run_shape(_record(4, 30.0))
        self.assertEqual(shape["nodes"], 4)
        self.assertEqual(shape["edges"], 3)
        self.assertEqual(shape["tools"], 1)


if __name__ == "__main__":
    unittest.main()
