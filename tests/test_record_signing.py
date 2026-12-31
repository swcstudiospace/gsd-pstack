"""Tests for record_signing (Core 40 F9)."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "record_signing.py"
spec = importlib.util.spec_from_file_location("record_signing_ut", SCRIPT)
assert spec is not None and spec.loader is not None
m = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = m
spec.loader.exec_module(m)

KEY = b"unit-test-key-0123456789abcdef"


class RecordSigningTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.runs = Path(self._tmp.name) / "runs"
        m.rr.create_run(self.runs, "run-9", "fixture_tool", selection={"mode": "explicit", "rationale": "t"})

    def test_sign_and_verify(self) -> None:
        m.sign_record(self.runs, "run-9", KEY)
        self.assertTrue(m.verify_record(self.runs, "run-9", KEY)["verified"])

    def test_tamper_fails(self) -> None:
        m.sign_record(self.runs, "run-9", KEY)
        rec = m.rr.load_run(self.runs, "run-9")
        rec["selection"] = {"mode": "explicit", "rationale": "tampered"}
        m.rr.save_run(rec, self.runs)
        self.assertFalse(m.verify_record(self.runs, "run-9", KEY)["verified"])

    def test_unsigned_fails(self) -> None:
        self.assertFalse(m.verify_record(self.runs, "run-9", KEY)["verified"])

    def test_traversal_run_id_refused(self) -> None:
        with self.assertRaises(m.SigningError):
            m.sign_record(self.runs, "../escape", KEY)
        self.assertFalse(m.verify_record(self.runs, "../escape", KEY)["verified"])

    def test_malformed_sidecar_fails_cleanly(self) -> None:
        m.sig_path(self.runs, "run-9").write_text('["x"]', encoding="utf-8")
        self.assertFalse(m.verify_record(self.runs, "run-9", KEY)["verified"])

    def test_role_views_disjoint(self) -> None:
        self.assertTrue(m.views_disjoint())
        rec = m.rr.load_run(self.runs, "run-9")
        self.assertNotIn("verdicts", m.role_view(rec, "public"))
        self.assertIn("selection", m.role_view(rec, "operator"))
        self.assertNotIn("selection", m.role_view(rec, "auditor"))

    def test_self_test(self) -> None:
        self.assertEqual(m._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
