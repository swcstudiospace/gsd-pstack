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


class ReviewFixTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "state.json"

    def test_default_mode_usable_under_restrictive_umask(self) -> None:
        import os
        old = os.umask(0o777)
        try:
            fsio.atomic_write(self.path, "new")
        finally:
            os.umask(old)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "new")

    def test_symlinked_target_writes_through(self) -> None:
        real = self.root / "real.json"
        real.write_text("old", encoding="utf-8")
        real.chmod(0o640)
        link = self.root / "link.json"
        link.symlink_to(real)
        fsio.atomic_write(link, "new")
        self.assertTrue(link.is_symlink())
        self.assertEqual(real.read_text(encoding="utf-8"), "new")
        self.assertEqual(stat.S_IMODE(real.stat().st_mode), 0o640)

    def test_dir_fsync_failure_after_replace_is_not_propagated(self) -> None:
        calls: list = []

        def flaky(fd) -> None:
            calls.append(fd)
            if len(calls) > 1:
                raise OSError(22, "EINVAL")

        with mock.patch.object(fsio.os, "fsync", side_effect=flaky):
            fsio.atomic_write(self.path, "new", fsync_dir=True)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "new")

    def test_phase_graph_locked_reusable_and_retryable_after_busy(self) -> None:
        scripts = Path(__file__).resolve().parents[1] / "omp-plugin" / "scripts"
        pg_spec = importlib.util.spec_from_file_location("pg_ut", scripts / "phase_graph.py")
        pg = importlib.util.module_from_spec(pg_spec)
        sys.modules[pg_spec.name] = pg
        pg_spec.loader.exec_module(pg)
        path = self.root / "g.lock"
        lock = pg.locked(path, blocking=False)
        with lock:
            pass
        with lock:
            pass
        with fsio.locked(path):
            with self.assertRaises(pg.LockBusy) as caught:
                with lock:
                    self.fail("busy lock acquired")
        self.assertIsInstance(caught.exception.__cause__, pg.fsio.LockBusy)
        self.assertIsInstance(caught.exception, pg.GraphError)
        with lock:
            pass


if __name__ == "__main__":
    unittest.main()
