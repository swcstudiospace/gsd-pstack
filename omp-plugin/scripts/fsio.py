#!/usr/bin/env python3
"""Shared filesystem primitives for on-disk state (stdlib only, POSIX).

:func:`atomic_write` and :func:`atomic_write_json` replace a file in one step,
so a reader sees the old content or the new, never a partial write.
:func:`locked` holds an exclusive ``flock`` on a sidecar file.
"""
from __future__ import annotations

import errno
import fcntl
import json
import os
import secrets
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class LockBusy(Exception):
    """A non-blocking lock is held elsewhere.

    Only ``locked(..., blocking=False)`` raises it; a blocking lock waits. The
    sole non-blocking user is ``poteto_flow``, which catches it at both call
    sites, so it is deliberately not a ``phase_graph.GraphError``.
    """


def atomic_write(path: str | os.PathLike[str], data: str | bytes, *,
                 mode: int | None = None, fsync_dir: bool = False) -> None:
    """Replace ``path`` with ``data`` (text is encoded as UTF-8).

    ``mode`` defaults to the existing file's mode, else 0o600. A symlink at
    ``path`` is replaced, not followed. ``fsync_dir`` also makes the rename
    itself durable.
    """
    target = Path(path)
    payload = data.encode("utf-8") if isinstance(data, str) else data
    target.parent.mkdir(parents=True, exist_ok=True)
    if mode is None:
        # lstat, never stat or resolve: following a planted symlink would let
        # it redirect the write or choose the permissions of the state file.
        try:
            info = target.lstat()
        except FileNotFoundError:
            mode = 0o600
        else:
            mode = stat.S_IMODE(info.st_mode) if stat.S_ISREG(info.st_mode) else 0o600
    # Unpredictable name, and O_EXCL fails on anything already there, symlinks
    # included, so a planted link cannot redirect the write.
    tmp = target.parent / f".{target.name}.{secrets.token_hex(8)}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            # os.open may have dropped bits; set the requested mode exactly.
            os.fchmod(handle.fileno(), mode)
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    if fsync_dir:
        dir_fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        except OSError as exc:
            # EINVAL: this filesystem cannot fsync directories. Anything else
            # (EIO, ENOSPC) means durability was lost and must surface.
            if exc.errno not in (errno.EINVAL, errno.EOPNOTSUPP):
                raise
        finally:
            os.close(dir_fd)


def atomic_write_json(path: str | os.PathLike[str], obj: object, *,
                      mode: int | None = None, fsync_dir: bool = True) -> None:
    """:func:`atomic_write` of ``obj`` as indented, key-sorted JSON.

    Durable by default: the parent directory is fsynced after the rename.
    """
    atomic_write(path, json.dumps(obj, indent=2, sort_keys=True) + "\n",
                 mode=mode, fsync_dir=fsync_dir)


@contextmanager
def locked(path: str | os.PathLike[str], *, blocking: bool = True) -> Iterator[None]:
    """Exclusive flock on the sidecar file ``path`` for a read-modify-write.

    Raises :class:`LockBusy` only when ``blocking=False`` and the lock is held;
    the sole non-blocking user is ``poteto_flow``. A symlink at ``path`` is
    refused (``OSError``): following it would create or lock its target.

    ``flock`` is advisory: it serialises cooperating writers only. Keeping
    others out is the job of the state directory's permissions.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # O_NOFOLLOW in the open itself: a separate is_symlink() check would race.
    # POSIX only (fcntl above), so the flag exists; no caller links a lock file.
    with open(path, "a", encoding="utf-8",
              opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW,
                                                 0o666)) as handle:
        try:
            fcntl.flock(handle.fileno(),
                        fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError as exc:
            raise LockBusy(f"{path.name} is held by another process") from exc
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
