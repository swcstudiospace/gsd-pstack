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
    """A non-blocking lock is held elsewhere."""


def atomic_write(path: str | os.PathLike[str], data: str | bytes, *,
                 mode: int | None = None, fsync_dir: bool = False) -> None:
    """Replace ``path`` with ``data`` (text is encoded as UTF-8).

    ``mode`` defaults to the existing file's mode, else 0o644 under the umask
    (never less than 0o600). A symlink at ``path`` is replaced, not followed.
    ``fsync_dir`` also makes the rename itself durable.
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
            pass
        else:
            if stat.S_ISREG(info.st_mode):
                mode = stat.S_IMODE(info.st_mode)
    # Not mkstemp (always 0o600) and not os.umask (process-global, racy across
    # threads): the kernel applies the umask to the mode given to os.open, so
    # the temp file is never more permissive than requested.
    tmp = target.parent / f".{target.name}.{secrets.token_hex(8)}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                 0o644 if mode is None else mode)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            if mode is not None:
                # Restore the bits the umask took from an explicit/existing mode.
                os.fchmod(handle.fileno(), mode)
            else:
                created = stat.S_IMODE(os.fstat(handle.fileno()).st_mode)
                if created & 0o600 != 0o600:
                    # A hostile umask must not leave state its owner cannot use.
                    os.fchmod(handle.fileno(), created | 0o600)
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
