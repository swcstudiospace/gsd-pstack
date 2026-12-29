"""Conformance harness (Core W2(b)): the REG-01..REG-30 register replay.

Runs omp-plugin/scripts/conformance_harness.py as a subprocess against
throwaway scratch repos and asserts the whole register corpus replays
clean: every executable case PASSes against the live Python baseline,
and the two cases whose system under test lives in claude-ultrathink
(REG-19/REG-20) report NOT-RUN with their reason recorded.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "conformance_harness.py"


class ConformanceHarnessTest(unittest.TestCase):
    def test_full_corpus_replays_clean(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            done = subprocess.run(
                [sys.executable, str(SCRIPT), "--self-test", "--report", str(report)],
                capture_output=True,
                text=True,
                timeout=1800,
                check=False,
            )
            data = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(len(data["cases"]), 30)
            statuses = {case["id"]: case["status"] for case in data["cases"]}
            self.assertEqual(statuses["REG-19"], "NOT-RUN")
            self.assertEqual(statuses["REG-20"], "NOT-RUN")
            for cid in ("REG-15", "REG-18", "REG-23"):
                self.assertEqual(statuses[cid], "PASS", msg=cid)
            failures = [cid for cid, status in statuses.items() if status == "FAIL"]
            self.assertEqual(failures, [], msg=done.stdout[-4000:])
            self.assertEqual(done.returncode, 0, msg=done.stdout[-4000:])


if __name__ == "__main__":
    unittest.main()
