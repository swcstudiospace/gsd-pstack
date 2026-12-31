"""Tests for audit_log (Core 40 F19)."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "audit_log.py"
spec = importlib.util.spec_from_file_location("audit_log_ut", SCRIPT)
assert spec is not None and spec.loader is not None
m = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = m
spec.loader.exec_module(m)

KEY = b"unit-test-key-0123456789abcdef"


class AuditLogTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        m.append_entry(self.root, "run.created", "run-1", "runner", KEY)
        m.append_entry(self.root, "killswitch.engaged", "run-1", "operator", KEY)

    def test_verify_ok(self) -> None:
        self.assertTrue(m.verify_log(self.root, KEY)["verified"])

    def test_tamper_fails(self) -> None:
        path = m.log_path(self.root)
        path.write_text(path.read_text(encoding="utf-8").replace("runner", "forger"), encoding="utf-8")
        self.assertFalse(m.verify_log(self.root, KEY)["verified"])

    def test_tail_truncation_fails(self) -> None:
        path = m.log_path(self.root)
        lines = path.read_text(encoding="utf-8").splitlines()
        path.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
        self.assertFalse(m.verify_log(self.root, KEY)["verified"])

    def test_corrupt_line_fails_cleanly(self) -> None:
        path = m.log_path(self.root)
        with path.open("a", encoding="utf-8") as fh:
            fh.write("not json\n")
        self.assertFalse(m.verify_log(self.root, KEY)["verified"])

    def test_role_exports_disjoint(self) -> None:
        self.assertTrue(m.views_disjoint())
        auditor = m.export_role(self.root, "auditor")
        public = m.export_role(self.root, "public")
        self.assertTrue(all("signature" in row for row in auditor))
        self.assertTrue(all("signature" not in row and "digest" not in row for row in public))
        self.assertTrue(all("actor" not in row for row in auditor))

    def test_self_test(self) -> None:
        self.assertEqual(m._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
