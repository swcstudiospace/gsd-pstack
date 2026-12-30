"""Shared filesystem primitives: atomic replace and sidecar locks."""

from __future__ import annotations

import importlib.util
import os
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

    def test_new_file_is_owner_only(self) -> None:
        old = os.umask(0o022)
        try:
            fsio.atomic_write_json(self.path, {"a": 1})
        finally:
            os.umask(old)
        self.assertEqual(self._mode(), 0o600)

    def test_json_write_fsyncs_the_directory_by_default(self) -> None:
        synced_dirs: list[bool] = []
        real_fsync = os.fsync

        def recording(fd: int) -> None:
            synced_dirs.append(stat.S_ISDIR(os.fstat(fd).st_mode))
            real_fsync(fd)

        with mock.patch.object(fsio.os, "fsync", side_effect=recording):
            fsio.atomic_write_json(self.path, {})
        self.assertIn(True, synced_dirs)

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

    def test_symlinked_lock_path_is_refused_and_its_target_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "victim"
            path = Path(tmp) / "run.lock"
            path.symlink_to(target)
            with self.assertRaises(OSError):
                with fsio.locked(path):
                    self.fail("locked through a symlink")
            self.assertFalse(target.exists())


class ReviewFixTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "state.json"

    def test_default_mode_usable_under_restrictive_umask(self) -> None:
        old = os.umask(0o777)
        try:
            fsio.atomic_write(self.path, "new")
        finally:
            os.umask(old)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "new")

    def test_symlink_is_replaced_not_followed(self) -> None:
        other = self.root / "other.json"
        other.write_text("untouched", encoding="utf-8")
        self.path.symlink_to(other)
        fsio.atomic_write(self.path, "new")
        self.assertFalse(self.path.is_symlink())
        self.assertEqual(self.path.read_text(encoding="utf-8"), "new")
        self.assertEqual(other.read_text(encoding="utf-8"), "untouched")

    def test_symlink_planted_at_the_temp_name_is_not_written_through(self) -> None:
        other = self.root / "other.json"
        other.write_text("untouched", encoding="utf-8")
        (self.root / ".state.json.fixed.tmp").symlink_to(other)
        with mock.patch.object(fsio.secrets, "token_hex", return_value="fixed"):
            with self.assertRaises(FileExistsError):
                fsio.atomic_write(self.path, "new")
        self.assertEqual(other.read_text(encoding="utf-8"), "untouched")
        self.assertFalse(self.path.exists())

    def test_dir_fsync_failure_after_replace_is_not_propagated(self) -> None:
        calls: list[int] = []

        def flaky(fd: int) -> None:
            calls.append(fd)
            if len(calls) > 1:
                raise OSError(22, "EINVAL")

        with mock.patch.object(fsio.os, "fsync", side_effect=flaky):
            fsio.atomic_write(self.path, "new", fsync_dir=True)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "new")


if __name__ == "__main__":
    unittest.main()
