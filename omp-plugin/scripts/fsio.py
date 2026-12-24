#!/usr/bin/env python3
"""Shared filesystem primitives for on-disk state (stdlib only, POSIX).

:func:`atomic_write` and :func:`atomic_write_json` replace a file in one step,
so a reader sees the old content or the new, never a partial write.
:func:`locked` holds an exclusive ``flock`` on a sidecar file.
"""
from __future__ import annotations

import fcntl
import json
import os
import secrets
import stat
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class LockBusy(Exception):
    """A non-blocking lock is held elsewhere."""


def _default_mode() -> int:
    """0o644 filtered by the umask, probed without mutating process state.

    The umask is process-global, so setting it to read it races with other
    threads. Instead let the kernel apply it atomically to a probe file.
    """
    for _ in range(100):
        probe = Path(tempfile.gettempdir()) / f".fsio-mode-{secrets.token_hex(8)}"
        try:
            fd = os.open(probe, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o777)
        except FileExistsError:
            continue
        except OSError:
            break
        try:
            mode = stat.S_IMODE(os.fstat(fd).st_mode) & 0o644
            # A restrictive umask (e.g. 0o777) can mask out every bit;
            # never hand back an unusable mode.
            return mode if mode & 0o600 == 0o600 else 0o600
        finally:
            os.close(fd)
            probe.unlink(missing_ok=True)
    return 0o600


def atomic_write(path: str | os.PathLike[str], data: str | bytes, *,
                 mode: int | None = None, fsync_dir: bool = False) -> None:
    """Replace ``path`` with ``data`` (text is encoded as UTF-8).

    ``mode`` defaults to the existing file's mode, else 0o644 under the umask.
    ``fsync_dir`` also makes the rename itself durable.
    """
    target = Path(path)
    if target.is_symlink():
        # Write through the link: replacing the symlink itself would
        # silently strand the real target with stale content.
        target = target.resolve()
    payload = data.encode("utf-8") if isinstance(data, str) else data
    target.parent.mkdir(parents=True, exist_ok=True)
    if mode is None:
        try:
            mode = stat.S_IMODE(target.stat().st_mode)
        except FileNotFoundError:
            mode = _default_mode()
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fchmod(handle.fileno(), mode)
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    if fsync_dir:
        # The rename has committed; a filesystem that rejects directory
        # fsync (e.g. EINVAL) must not report this write as failed.
        try:
            dir_fd = os.open(target.parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass


def atomic_write_json(path: str | os.PathLike[str], obj: object, *,
                      mode: int | None = None) -> None:
    """:func:`atomic_write` of ``obj`` as indented, key-sorted JSON."""
    atomic_write(path, json.dumps(obj, indent=2, sort_keys=True) + "\n", mode=mode)


@contextmanager
def locked(path: str | os.PathLike[str], *, blocking: bool = True) -> Iterator[None]:
    """Exclusive flock on the sidecar file ``path`` for a read-modify-write."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle.fileno(),
                        fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError as exc:
            raise LockBusy(f"{path.name} is held by another process") from exc
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
