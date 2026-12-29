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
            diag = (done.stdout + done.stderr)[-4000:]
            self.assertTrue(report.is_file(), msg=f"harness wrote no report (exit {done.returncode}): {diag}")
            self.assertEqual(done.returncode, 0, msg=diag)
            data = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(len(data["cases"]), 30)
            statuses = {case["id"]: case["status"] for case in data["cases"]}
            reasons = {case["id"]: case.get("reason", "") for case in data["cases"]}
            for cid, status in statuses.items():
                if cid in ("REG-19", "REG-20"):
                    self.assertEqual(status, "NOT-RUN", msg=cid)
                    self.assertTrue(reasons[cid], msg=f"{cid} NOT-RUN without a reason")
                else:
                    self.assertEqual(status, "PASS", msg=f"{cid}: {status} (only REG-19/REG-20 may be NOT-RUN)")


if __name__ == "__main__":
    unittest.main()
