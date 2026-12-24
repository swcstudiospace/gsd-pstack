"""Stdlib unittest suite for Core 40 F1 (dispatch match-scoring) + F2
(dry-run work orders).

Covers omp-plugin/scripts/dispatch_score.py: the ranking fixtures must
match their designed order over the runner's fixture registry, the
dry-run preview must diff empty against the real work order, and a dry
run must persist nothing (no run record, no selection log). Import is
by path via importlib, mirroring the other suites; the module's own
sys.path insertion makes its runner/tool_registry imports resolve to
the repo's scripts.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "dispatch_score.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("dispatch_score_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


dispatch_score = _load()
runner = dispatch_score.runner


class TestRankingFixtures(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = runner._fixture_registry()

    def test_fixture_rankings_match_expected_order(self) -> None:
        results = dispatch_score.check_fixtures(self.registry,
                                                dispatch_score.FIXTURES)
        for result in results:
            self.assertEqual(result["ranking"], result["expected"],
                             result["brief"])
            self.assertTrue(result["match"])

    def test_score_table_is_descending_with_cues(self) -> None:
        table = dispatch_score.score_table(self.registry,
                                           "please alpha fix this")
        self.assertEqual([e["tool"] for e in table], ["alpha-fix"])
        self.assertGreater(table[0]["score"], 0)
        self.assertTrue(table[0]["cues_matched"])

    def test_tie_breaks_by_registry_order(self) -> None:
        table = dispatch_score.score_table(
            self.registry, "beta build first, then alpha fix")
        self.assertEqual([e["tool"] for e in table],
                         ["alpha-fix", "beta-build"])
        self.assertEqual(table[0]["score"], table[1]["score"])


class TestDryRunDiff(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = runner._fixture_registry()

    def test_dry_run_diff_empty_and_nothing_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            results = dispatch_score.dry_run_diff(
                self.registry, dispatch_score.DIFF_FIXTURES, Path(tmp))
        for entry in results:
            self.assertEqual(entry["diff"], [], entry["brief"])
            self.assertFalse(entry["dry_run_persisted"], entry["brief"])
            self.assertEqual(entry["dry_code"], 0)
            self.assertEqual(entry["real_code"], 0)
            self.assertTrue(entry["run_id"].startswith("run-"))

    def test_dry_run_creates_no_run_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            code, payload = runner.dispatch(
                repo, self.registry, prompt="please alpha fix this",
                dry_run=True)
            self.assertEqual(code, 0)
            self.assertIn("work_order_preview", payload)
            self.assertFalse((repo / ".gsd").exists())


if __name__ == "__main__":
    unittest.main()
