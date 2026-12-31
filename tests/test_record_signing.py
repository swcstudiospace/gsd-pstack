"""Tests for record_signing (Core 40 F9)."""

from __future__ import annotations

import importlib.util
import json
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

    def test_missing_record_fails_verification_not_raises(self) -> None:
        m.sig_path(self.runs, "run-ghost").write_text(
            json.dumps({"digest": "0" * 64, "signature": "0" * 64}), encoding="utf-8"
        )
        out = m.verify_record(self.runs, "run-ghost", KEY)
        self.assertFalse(out["verified"])
        self.assertIn("unreadable", out["reason"])

    def test_corrupt_record_fails_verification_not_raises(self) -> None:
        m.sign_record(self.runs, "run-9", KEY)
        (self.runs / "run-9.json").write_text("{corrupt", encoding="utf-8")
        self.assertFalse(m.verify_record(self.runs, "run-9", KEY)["verified"])

    def test_verify_refuses_symlinked_sidecar(self) -> None:
        m.sign_record(self.runs, "run-9", KEY)
        genuine = m.sig_path(self.runs, "run-9").read_text(encoding="utf-8")
        elsewhere = Path(self._tmp.name) / "elsewhere-sig.json"
        elsewhere.write_text(genuine, encoding="utf-8")
        m.sig_path(self.runs, "run-9").unlink()
        m.sig_path(self.runs, "run-9").symlink_to(elsewhere)
        out = m.verify_record(self.runs, "run-9", KEY)
        self.assertFalse(out["verified"])
        self.assertIn("symlink", out["reason"])

    def test_sign_refuses_symlinked_sidecar(self) -> None:
        target = Path(self._tmp.name) / "elsewhere.json"
        target.write_text("{}", encoding="utf-8")
        m.sig_path(self.runs, "run-9").symlink_to(target)
        with self.assertRaises(m.SigningError):
            m.sign_record(self.runs, "run-9", KEY)
        self.assertEqual(target.read_text(encoding="utf-8"), "{}")


if __name__ == "__main__":
    unittest.main()
