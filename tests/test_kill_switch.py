"""Tests for kill_switch (Core 40 F40)."""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "kill_switch.py"
spec = importlib.util.spec_from_file_location("kill_switch_ut", SCRIPT)
assert spec is not None and spec.loader is not None
m = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = m
spec.loader.exec_module(m)

AUDIT_SIBLING = SCRIPT.parent / "audit_log.py"


class KillSwitchTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_engage_halts_dispatch_and_receipts(self) -> None:
        with mock.patch.dict(os.environ):
            os.environ.pop("CORE_SIGNING_KEY", None)
            self.assertTrue(m.check_dispatch(self.root)["allowed"])
            out = m.set_switch(self.root, engaged=True, actor="test", reason="load")
            self.assertEqual(out["receipt"], "local_receipts")
            self.assertFalse(m.check_dispatch(self.root)["allowed"])
            self.assertFalse(m.check_dispatch(self.root, dry_run=True)["allowed"])
            m.set_switch(self.root, engaged=False, actor="test")
            self.assertTrue(m.check_dispatch(self.root)["allowed"])

    def test_safe_mode_refuses_non_dry_run(self) -> None:
        m.set_safe_mode(self.root, on=True, actor="test")
        self.assertFalse(m.check_dispatch(self.root)["allowed"])
        self.assertTrue(m.check_dispatch(self.root, dry_run=True)["allowed"])
        m.set_safe_mode(self.root, on=False, actor="test")
        self.assertTrue(m.check_dispatch(self.root)["allowed"])

    def test_corrupt_state_fails_closed(self) -> None:
        m.state_path(self.root).parent.mkdir(parents=True, exist_ok=True)
        m.state_path(self.root).write_text("{corrupt", encoding="utf-8")
        self.assertFalse(m.check_dispatch(self.root)["allowed"])

    @unittest.skipUnless(AUDIT_SIBLING.is_file(), "audit_log.py (F19) not in this tree yet")
    def test_audit_receipt_when_keyed(self) -> None:
        with mock.patch.dict(os.environ, {"CORE_SIGNING_KEY": "unit-test-key-0123456789abcdef"}):
            out = m.set_switch(self.root, engaged=True, actor="test")
            self.assertEqual(out["receipt"], "audit_log")
            audit = m._load_sibling("audit_log")
            self.assertTrue(audit.verify_log(self.root, audit.signing.load_key(None))["verified"])
            # The keyed flip also signed the state; checking without the key fails closed.
            with mock.patch.dict(os.environ):
                os.environ.pop("CORE_SIGNING_KEY", None)
                self.assertFalse(m.check_dispatch(self.root)["allowed"])

    def test_self_test(self) -> None:
        self.assertEqual(m._self_test(), 0)

    def test_fieldless_state_is_corrupt_not_disengaged(self) -> None:
        m.state_path(self.root).parent.mkdir(parents=True, exist_ok=True)
        m.state_path(self.root).write_text("{}", encoding="utf-8")
        self.assertFalse(m.check_dispatch(self.root)["allowed"])

    def test_flip_over_corrupt_state_refused(self) -> None:
        m.state_path(self.root).parent.mkdir(parents=True, exist_ok=True)
        m.state_path(self.root).write_text("{corrupt", encoding="utf-8")
        with self.assertRaises(ValueError):
            m.set_switch(self.root, engaged=True, actor="test")
        with self.assertRaises(ValueError):
            m.set_safe_mode(self.root, on=True, actor="test")

    def test_deleted_state_file_falls_back_to_tombstone(self) -> None:
        m.set_switch(self.root, engaged=True, actor="test")
        m.state_path(self.root).unlink()
        self.assertFalse(m.check_dispatch(self.root)["allowed"])
        m.set_switch(self.root, engaged=False, actor="test")
        m.state_path(self.root).unlink()
        self.assertTrue(m.check_dispatch(self.root)["allowed"])

    def test_check_dispatch_bad_key_file_fails_closed_as_data(self) -> None:
        out = m.check_dispatch(self.root, key_file=str(self.root / "no-such-key-file"))
        self.assertFalse(out["allowed"])
        self.assertIn("failing closed", out["reason"])

    @unittest.skipUnless((SCRIPT.parent / "record_signing.py").is_file(), "record_signing.py (F9) not in this tree yet")
    def test_unsigned_state_with_key_configured_fails_closed(self) -> None:
        with mock.patch.dict(os.environ):
            os.environ.pop("CORE_SIGNING_KEY", None)
            m.set_switch(self.root, engaged=True, actor="test")
        with mock.patch.dict(os.environ, {"CORE_SIGNING_KEY": "unit-test-key-0123456789abcdef"}):
            self.assertFalse(m.check_dispatch(self.root)["allowed"])

    def test_receipt_failure_exits_nonzero_but_flip_lands(self) -> None:
        # F-75 regression: a landed flip whose receipt failed must not
        # exit 0; the state output still shows the flip landed.
        with mock.patch.object(m, "_receipt", side_effect=OSError("audit down")):
            rc = m.main(["engage", "--root", str(self.root)])
        self.assertNotEqual(rc, 0)
        state = m.read_state(self.root, None)
        self.assertTrue(state["engaged"])

    def test_non_integer_flip_counter_is_corrupt(self) -> None:
        # F-80 regression: a hand-edited flip counter of the wrong type
        # is corrupt state (fail closed), never a setter crash.
        m.set_switch(self.root, engaged=False, actor="test")
        path = m.state_path(self.root)
        state = m.json.loads(path.read_text(encoding="utf-8"))
        state["flip"] = "one"
        path.write_text(m.json.dumps(state), encoding="utf-8")
        out = m.read_state(self.root, None)
        self.assertTrue(out.get("corrupt"))
        self.assertFalse(m.check_dispatch(self.root)["allowed"])

    def test_negative_flip_counter_is_corrupt(self) -> None:
        m.set_switch(self.root, engaged=False, actor="test")
        path = m.state_path(self.root)
        state = m.json.loads(path.read_text(encoding="utf-8"))
        state["flip"] = -1
        path.write_text(m.json.dumps(state), encoding="utf-8")
        out = m.read_state(self.root, None)
        self.assertTrue(out.get("corrupt"))
        self.assertFalse(m.check_dispatch(self.root)["allowed"])

    def test_stale_lock_fallback_breaks_dead_lock(self) -> None:
        # The no-fcntl fallback: a lockfile left by a crashed holder
        # (mtime beyond the stale bound) is broken by rename, and the
        # waiter acquires. The fresh lock is released on exit.
        import os
        import time

        lock_dir = m.state_path(self.root).parent
        lock_dir.mkdir(parents=True, exist_ok=True)
        lockfile = lock_dir / "kill_switch.lockfile"
        lockfile.write_text("dead-holder:0", encoding="utf-8")
        old = time.time() - 60
        os.utime(lockfile, (old, old))
        with mock.patch.object(m, "_fcntl", None):
            with m._locked(self.root):
                self.assertTrue(lockfile.exists())
            self.assertFalse(lockfile.exists())


if __name__ == "__main__":
    unittest.main()
