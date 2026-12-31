"""Tests for audit_log (Core 40 F19)."""

from __future__ import annotations

import importlib.util
import json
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

    def test_seq_gap_fails_verification(self) -> None:
        # F-50: dropping a middle entry breaks seq continuity, not just
        # the hash chain -- verification must fail on the seq check.
        m.append_entry(self.root, "run.finished", "run-1", "runner", KEY)
        path = m.log_path(self.root)
        lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 3)
        path.write_text("\n".join([lines[0], lines[2]]) + "\n", encoding="utf-8")
        result = m.verify_log(self.root, KEY)
        self.assertFalse(result["verified"])
        self.assertIn("seq continuity", str(result))

    def test_seq_duplicate_fails_verification(self) -> None:
        path = m.log_path(self.root)
        lines = path.read_text(encoding="utf-8").splitlines()
        path.write_text("\n".join([lines[0], lines[1], lines[1]]) + "\n", encoding="utf-8")
        self.assertFalse(m.verify_log(self.root, KEY)["verified"])

    def test_seq_reorder_fails_verification(self) -> None:
        path = m.log_path(self.root)
        lines = path.read_text(encoding="utf-8").splitlines()
        path.write_text("\n".join([lines[1], lines[0]]) + "\n", encoding="utf-8")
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

    def test_append_refuses_tampered_head_signature(self) -> None:
        head = json.loads(m.head_path(self.root).read_text(encoding="utf-8"))
        head["seq"] = 99
        m.head_path(self.root).write_text(json.dumps(head), encoding="utf-8")
        with self.assertRaises(m.AuditError):
            m.append_entry(self.root, "run.created", "run-1", "runner", KEY)

    def test_append_refuses_nonobject_head(self) -> None:
        m.head_path(self.root).write_text('["not", "an", "object"]', encoding="utf-8")
        with self.assertRaises(m.AuditError):
            m.append_entry(self.root, "run.created", "run-1", "runner", KEY)

    def test_append_refuses_emptied_log_under_anchor(self) -> None:
        m.log_path(self.root).write_text("", encoding="utf-8")
        with self.assertRaises(m.AuditError):
            m.append_entry(self.root, "run.created", "run-1", "runner", KEY)

    def test_surrogate_entry_fails_verification_cleanly(self) -> None:
        with m.log_path(self.root).open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {"seq": 3, "event": "x\ud800y", "digest": "0" * 64, "signature": "0" * 64, "prev_digest": "0" * 64}
                )
                + "\n"
            )
        self.assertFalse(m.verify_log(self.root, KEY)["verified"])

    def test_invalid_utf8_log_fails_verification_cleanly(self) -> None:
        with m.log_path(self.root).open("ab") as fh:
            fh.write(b"\xff\xfe not utf-8\n")
        self.assertFalse(m.verify_log(self.root, KEY)["verified"])

    def test_absent_log_does_not_verify_by_default(self) -> None:
        fresh = self.root / "fresh-root"
        self.assertFalse(m.verify_log(fresh, KEY)["verified"])
        self.assertTrue(m.verify_log(fresh, KEY, allow_empty=True)["verified"])

    def test_symlinked_head_refused_before_mutation(self) -> None:
        genuine = m.head_path(self.root).read_text(encoding="utf-8")
        elsewhere = self.root / "elsewhere.json"
        elsewhere.write_text(genuine, encoding="utf-8")
        m.head_path(self.root).unlink()
        m.head_path(self.root).symlink_to(elsewhere)
        before = m.log_path(self.root).read_text(encoding="utf-8")
        with self.assertRaises(m.AuditError):
            m.append_entry(self.root, "run.created", "run-1", "runner", KEY)
        self.assertEqual(m.log_path(self.root).read_text(encoding="utf-8"), before)

    def test_stale_anchor_repaired_from_verified_tail(self) -> None:
        root = self.root / "repair"
        m.append_entry(root, "run.created", "run-1", "runner", KEY)
        head1 = m.head_path(root).read_text(encoding="utf-8")
        m.append_entry(root, "run.updated", "run-1", "runner", KEY)
        m.head_path(root).write_text(head1, encoding="utf-8")
        m.append_entry(root, "run.updated", "run-1", "runner", KEY)
        self.assertTrue(m.verify_log(root, KEY)["verified"])
        self.assertEqual(m.verify_log(root, KEY)["entries"], 3)

    def test_head_type_confusion_refused(self) -> None:
        head = json.loads(m.head_path(self.root).read_text(encoding="utf-8"))
        head["seq"] = str(head["seq"])
        head["signature"] = m._head_signature(head, KEY)
        m.head_path(self.root).write_text(json.dumps(head), encoding="utf-8")
        with self.assertRaises(m.AuditError):
            m.append_entry(self.root, "run.created", "run-1", "runner", KEY)
        self.assertFalse(m.verify_log(self.root, KEY)["verified"])

    def test_external_pin(self) -> None:
        entries = m.read_entries(self.root)
        tail = entries[-1]
        self.assertTrue(
            m.verify_log(self.root, KEY, expected_seq=tail["seq"], expected_digest=tail["digest"])["verified"]
        )
        self.assertFalse(m.verify_log(self.root, KEY, expected_seq=tail["seq"] + 1)["verified"])


if __name__ == "__main__":
    unittest.main()
