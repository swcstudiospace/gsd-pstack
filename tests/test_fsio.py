"""Shared filesystem primitives: atomic replace and sidecar locks."""
from __future__ import annotations

import importlib.util
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "omp-plugin" / "scripts" / "fsio.py"
spec = importlib.util.spec_from_file_location("fsio_ut", SCRIPT)
if spec is None or spec.loader is None:
    raise ImportError(f"cannot load {SCRIPT}")
fsio = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = fsio
spec.loader.exec_module(fsio)


class AtomicWriteTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "state.json"

    def _mode(self) -> int:
        return stat.S_IMODE(self.path.stat().st_mode)

    def test_existing_mode_is_preserved(self) -> None:
        self.path.write_text("old", encoding="utf-8")
        self.path.chmod(0o640)
        fsio.atomic_write(self.path, "new")
        self.assertEqual(self.path.read_text(encoding="utf-8"), "new")
        self.assertEqual(self._mode(), 0o640)

    def test_explicit_mode_is_applied(self) -> None:
        self.path.write_text("old", encoding="utf-8")
        self.path.chmod(0o644)
        fsio.atomic_write(self.path, b"new", mode=0o600, fsync_dir=True)
        self.assertEqual(self.path.read_bytes(), b"new")
        self.assertEqual(self._mode(), 0o600)

    def test_failed_write_keeps_the_target_and_leaves_no_temp_file(self) -> None:
        self.path.write_text("old", encoding="utf-8")
        with mock.patch.object(fsio.os, "fsync", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                fsio.atomic_write(self.path, "new")
        self.assertEqual(self.path.read_text(encoding="utf-8"), "old")
        self.assertEqual([entry.name for entry in self.root.iterdir()], ["state.json"])


class LockedTests(unittest.TestCase):
    def test_non_blocking_lock_raises_while_held(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "run.lock"
            with fsio.locked(path):
                with self.assertRaises(fsio.LockBusy):
                    with fsio.locked(path, blocking=False):
                        self.fail("second holder acquired the lock")
            with fsio.locked(path, blocking=False):
                pass


if __name__ == "__main__":
    unittest.main()
