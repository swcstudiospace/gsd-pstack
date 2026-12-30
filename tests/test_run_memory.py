"""Stdlib unittest suite for Core 40 F23 + F35 (substrate-backed run memory).

Covers omp-plugin/scripts/run_memory.py: a finished run's outcome is
published to the fabric and offered to the Substrate; while the
Substrate is degraded the entry stays pending (the backfill queue) and
the degradation is receipted; backfill acks it once the Substrate
accepts; recall returns it to a later dispatch; and the F35 uplift
comparison shows recall-on differing measurably from recall-off. The
Substrate leg uses a fake client (the live server serves no memory
tool); the fabric round-trip is real.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "run_memory.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_memory_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


rm = _load()


class TestRunMemory(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        self.runs_dir = self.repo / "runs"
        rm._fixture_run(self.runs_dir, "run-mem-1", "execute-wave", "done")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_degraded_record_then_backfill(self) -> None:
        receipt = rm.record_outcome(self.repo, self.runs_dir, "run-mem-1", client=rm._FakeClient(ok=False))
        self.assertTrue(receipt["published"])
        self.assertFalse(receipt["backfilled"])
        self.assertTrue(receipt["substrate"]["degraded"])
        self.assertEqual(receipt["pending"], 1)
        filled = rm.backfill(self.repo, client=rm._FakeClient(ok=True))
        self.assertEqual(filled["acked"], 1)
        self.assertEqual(filled["pending_after"], 0)

    def test_recall_and_uplift_delta(self) -> None:
        rm.record_outcome(self.repo, self.runs_dir, "run-mem-1", client=rm._FakeClient(ok=True))
        found = rm.recall(self.repo, tool="execute-wave")
        self.assertEqual(found["run_ids"], ["run-mem-1"])
        comparison = rm.compare_uplift(self.repo, "fix the alpha bug", tool="execute-wave")
        self.assertEqual(comparison["delta"]["added_entries"], 1)
        self.assertTrue(comparison["delta"]["packets_differ"])
        self.assertEqual(comparison["recall_off"]["count"], 0)

    def test_duplicate_record_is_noop_after_ack(self) -> None:
        rm.record_outcome(self.repo, self.runs_dir, "run-mem-1", client=rm._FakeClient(ok=True))
        again = rm.record_outcome(self.repo, self.runs_dir, "run-mem-1", client=rm._FakeClient(ok=True))
        self.assertTrue(again["duplicate"])
        self.assertEqual(again["substrate"]["reason"], "already-acked")

    def test_recall_limit_validated(self) -> None:
        with self.assertRaises(rm.MemoryError):
            rm.recall(self.repo, limit=0)
        with self.assertRaises(rm.MemoryError):
            rm.recall(self.repo, limit=-1)

    def test_empty_memory_packets_identical(self) -> None:
        with tempfile.TemporaryDirectory() as empty:
            on = rm.uplift_packet(Path(empty), "brief", True)
            off = rm.uplift_packet(Path(empty), "brief", False)
            self.assertEqual(on["packet_sha256"], off["packet_sha256"])

    def test_non_terminal_refused(self) -> None:
        rm._fixture_run(self.runs_dir, "run-mem-2", "execute-wave", "running")
        with self.assertRaises(rm.MemoryError):
            rm.record_outcome(self.repo, self.runs_dir, "run-mem-2", client=rm._FakeClient(ok=True))


if __name__ == "__main__":
    unittest.main()
