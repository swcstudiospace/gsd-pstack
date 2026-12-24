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


def _default_mode(directory: Path) -> int:
    """0o644 filtered by the umask, probed without mutating process state.

    The umask is process-global, so setting it to read it races with other
    threads. Instead let the kernel apply it atomically to a probe file in
    ``directory`` (the target's own directory, whose mode semantics match
    the file about to be written — not TMPDIR). The probe is unlinked
    while its fd is still open and only if the path still names that
    inode, so a file another process creates at the same name afterwards
    is never deleted.
    """
    for _ in range(100):
        probe = directory / f".fsio-mode-{secrets.token_hex(8)}"
        try:
            fd = os.open(probe, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o777)
        except FileExistsError:
            continue
        except OSError:
            break
        try:
            info = os.fstat(fd)
            mode = stat.S_IMODE(info.st_mode) & 0o644
            try:
                current = probe.stat()
                if (current.st_dev, current.st_ino) == (info.st_dev, info.st_ino):
                    probe.unlink(missing_ok=True)
            except OSError:
                pass
            # A restrictive umask (e.g. 0o777) can mask out every bit;
            # never hand back an unusable mode.
            return mode if mode & 0o600 == 0o600 else 0o600
        finally:
            os.close(fd)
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
            mode = _default_mode(target.parent)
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
        # fsync (EINVAL/EOPNOTSUPP) must not report this write as failed.
        # Any other error (ENOENT/EIO from open or fsync) propagates: the
        # caller asked for durability and must learn it was not provided.
        try:
            dir_fd = os.open(target.parent, os.O_RDONLY)
        except OSError as exc:
            if exc.errno in (22, 95):  # EINVAL, EOPNOTSUPP/ENOTSUP
                return
            raise
        try:
            os.fsync(dir_fd)
        except OSError as exc:
            if exc.errno not in (22, 95):
                raise
        finally:
            os.close(dir_fd)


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
