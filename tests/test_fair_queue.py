"""Stdlib unittest suite for Core 40 F16 (backpressure + fair queueing).

Covers omp-plugin/scripts/fair_queue.py. Import is by path via importlib,
mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "fair_queue.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fair_queue_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


m = _load()


class TestLoadTest(unittest.TestCase):
    def test_fairness_within_bound(self) -> None:
        report = m.load_test()
        self.assertTrue(report["all_tasks_served"])
        self.assertTrue(report["within_bound"])
        self.assertLessEqual(report["max_deviation"], report["bound"])
        self.assertGreater(report["total_refused"], 0)

    def test_deterministic(self) -> None:
        self.assertEqual(m.load_test(), m.load_test())

    def test_weighted_window(self) -> None:
        q = m.FairQueue(capacity_per_programme=128)
        q.register("heavy", weight=3)
        q.register("light", weight=1)
        for i in range(100):
            q.submit("heavy", i)
            q.submit("light", i)
        window = q.drain(max_tasks=40)
        counts = {"heavy": 0, "light": 0}
        for programme, _ in window:
            counts[programme] += 1
        self.assertEqual(counts, {"heavy": 30, "light": 10})

    def test_backpressure_is_per_programme(self) -> None:
        q = m.FairQueue(capacity_per_programme=1)
        q.register("a")
        q.register("b")
        q.submit("a", 1)
        with self.assertRaises(m.BackpressureError):
            q.submit("a", 2)
        q.submit("b", 1)
        self.assertEqual(q.pending("b"), 1)
        self.assertEqual(q.refused["a"], 1)

    def test_unregistered_programme(self) -> None:
        q = m.FairQueue()
        with self.assertRaises(KeyError):
            q.submit("ghost", 1)


class TestReviewRound1(unittest.TestCase):
    def test_chunked_drains_rotate(self) -> None:
        q = m.FairQueue(capacity_per_programme=8)
        q.register("a")
        q.register("b")
        for i in range(3):
            q.submit("a", i)
            q.submit("b", i)
        first = q.drain(max_tasks=1)
        second = q.drain(max_tasks=1)
        self.assertEqual([first[0][0], second[0][0]], ["a", "b"])

    def test_max_tasks_zero_and_negative(self) -> None:
        q = m.FairQueue()
        q.register("a")
        q.submit("a", 1)
        self.assertEqual(q.drain(max_tasks=0), [])
        with self.assertRaises(ValueError):
            q.drain(max_tasks=-1)

    def test_validation(self) -> None:
        with self.assertRaises(ValueError):
            m.FairQueue(capacity_per_programme=1.5)
        with self.assertRaises(ValueError):
            m.FairQueue().register("x", weight=1.5)

    def test_weighted_jain(self) -> None:
        report = m.fairness_report({"heavy": 30, "light": 10}, {"heavy": 3, "light": 1})
        self.assertAlmostEqual(report["jain_index"], 1.0)

    def test_prefix_fairness_measured(self) -> None:
        report = m.load_test()
        self.assertGreater(report["prefixes_measured"], 0)
        self.assertLessEqual(report["max_prefix_deviation"], report["bound"])


class TestReviewRound2(unittest.TestCase):
    def test_deficit_carries_across_single_drains(self) -> None:
        q = m.FairQueue(capacity_per_programme=128)
        q.register("heavy", weight=3)
        q.register("light", weight=1)
        for i in range(100):
            q.submit("heavy", i)
            q.submit("light", i)
        singles = [q.drain(max_tasks=1)[0][0] for _ in range(8)]
        self.assertEqual(
            singles,
            ["heavy", "heavy", "heavy", "light", "heavy", "heavy", "heavy", "light"],
        )

    def test_missing_weight_refused(self) -> None:
        with self.assertRaises(ValueError):
            m.fairness_report({"ghost": 1}, {"a": 1})


if __name__ == "__main__":
    unittest.main()
