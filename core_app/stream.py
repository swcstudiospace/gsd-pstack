"""Tornado SSE live push for the Core UI (phase 55, hardened in phase 58).

The UI must not poll ``POST /dispatch`` every two seconds while a run is live.
The bearer-authenticated ``POST /stream/ticket`` mints a single-use, short-lived
opaque ticket and delivers it in an ``HttpOnly; SameSite=Strict;
Path=/stream`` cookie (never in a URL and never in a response body). ``GET
/stream`` consumes the cookie once and holds a Server-Sent Events stream.
Tickets are random, stored SHA-256-hashed, expire after ``ticket_ttl_s`` and
are capped at ``max_tickets``.

A ``StreamHub`` watches ``<repo>/.gsd`` with Linux inotify (recursive directory
watches, debounced) and falls back to a bounded signature scan on platforms
without inotify or before ``.gsd`` exists; either way it broadcasts
``event: change`` when the tree changes. Handlers emit ``: keepalive``
comments when idle. ``scan()`` stays exposed so tests and the fallback drive
change detection deterministically.
"""

from __future__ import annotations

import asyncio
import ctypes
import errno
import hashlib
import json
import os
import secrets
import struct
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from tornado.ioloop import IOLoop, PeriodicCallback
from tornado.iostream import StreamClosedError

from .web import CoreHandler

__all__ = [
    "StreamHub",
    "StreamHandler",
    "TICKET_TTL_S",
    "MAX_TICKETS",
    "POLL_INTERVAL_S",
    "KEEPALIVE_S",
    "MAX_SCAN_ENTRIES",
    "TICKET_COOKIE",
    "TICKET_COOKIE_PATH",
    "WATCH_DEBOUNCE_S",
    "WATCH_RETRY_MAX_S",
]

TICKET_TTL_S = 30.0
MAX_TICKETS = 64
POLL_INTERVAL_S = 1.0
KEEPALIVE_S = 15.0
MAX_SCAN_ENTRIES = 5000
TICKET_COOKIE = "core_stream_ticket"
TICKET_COOKIE_PATH = "/stream"
# Every event costs each client a full refetch, so bursts are batched. The window
# opens at the first event and is never extended: steady writes cannot starve it.
WATCH_DEBOUNCE_S = 0.5
WATCH_RETRY_MAX_S = 60.0
_QUEUE_MAXSIZE = 32

# Linux inotify constants (sys/inotify.h); stdlib only via ctypes.
_IN_MODIFY = 0x00000002
_IN_ATTRIB = 0x00000004
_IN_CLOSE_WRITE = 0x00000008
_IN_MOVED_FROM = 0x00000040
_IN_MOVED_TO = 0x00000080
_IN_CREATE = 0x00000100
_IN_DELETE = 0x00000200
_IN_DELETE_SELF = 0x00000400
_IN_MOVE_SELF = 0x00000800
_IN_Q_OVERFLOW = 0x00004000
_IN_IGNORED = 0x00008000
_IN_ISDIR = 0x40000000
_IN_WATCH_MASK = (
    _IN_MODIFY | _IN_ATTRIB | _IN_CLOSE_WRITE | _IN_MOVED_FROM | _IN_MOVED_TO
    | _IN_CREATE | _IN_DELETE | _IN_DELETE_SELF | _IN_MOVE_SELF
)
_INOTIFY_EVENT = struct.Struct("=iIII")


class _InotifyWatcher:
    """Recursive inotify watch over one directory tree (stdlib ctypes)."""

    def __init__(self, root: Path, on_change: Callable[[], None]) -> None:
        self.root = Path(root)
        self._on_change = on_change
        self._fd: Optional[int] = None
        self._libc: Any = None
        self._wd_to_path: Dict[int, Path] = {}
        self._ioloop: Optional[IOLoop] = None
        self.lost = False

    def start(self) -> None:
        if self._fd is not None:
            return
        libc = ctypes.CDLL(None, use_errno=True)
        init = getattr(libc, "inotify_init1", None)
        add = getattr(libc, "inotify_add_watch", None)
        if init is None or add is None:
            raise OSError(errno.ENOSYS, "inotify is not available")
        init.argtypes = [ctypes.c_int]
        init.restype = ctypes.c_int
        add.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
        add.restype = ctypes.c_int
        fd = init(os.O_NONBLOCK | os.O_CLOEXEC)
        if fd < 0:
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err))
        self._fd = fd
        self._libc = libc
        try:
            self._add_tree(self.root, required=True)
        except OSError:
            self.stop()
            raise
        self._ioloop = IOLoop.current()
        self._ioloop.add_handler(fd, self._on_fd_event, IOLoop.READ)

    def _add_watch(self, directory: Path) -> None:
        if self._fd is None or self._libc is None:
            return
        wd = self._libc.inotify_add_watch(
            self._fd, os.fsencode(str(directory)), _IN_WATCH_MASK
        )
        if wd < 0:
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err), str(directory))
        self._wd_to_path[wd] = directory

    def _add_tree(self, root: Path, *, required: bool = False) -> None:
        if not root.is_dir():
            if required:
                raise FileNotFoundError(str(root))
            return
        stack = [root]
        while stack:
            directory = stack.pop()
            try:
                self._add_watch(directory)
            except OSError as exc:
                if directory == root and required:
                    raise
                # A vanished or unreadable subdirectory must not cost the
                # whole tree its watches. signature() cannot list an unreadable
                # one either; it is watched once IN_ATTRIB reports it changed.
                if exc.errno in (errno.ENOENT, errno.ENOTDIR,
                                 errno.EACCES, errno.EPERM):
                    continue
                raise
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                stack.append(Path(entry.path))
                        except OSError:
                            continue
            except OSError:
                continue

    def _consume(self, data: bytes) -> bool:
        changed = False
        offset = 0
        size = _INOTIFY_EVENT.size
        while offset + size <= len(data):
            wd, mask, _cookie, length = _INOTIFY_EVENT.unpack_from(data, offset)
            name_start = offset + size
            offset = name_start + length
            raw_name = data[name_start:offset].split(b"\0", 1)[0] if length else b""
            if mask & _IN_Q_OVERFLOW:
                changed = True
                continue
            directory = self._wd_to_path.get(wd)
            if mask & _IN_IGNORED:
                if directory == self.root:
                    self.lost = True
                self._wd_to_path.pop(wd, None)
                continue
            if directory is None:
                continue
            if directory == self.root and mask & (_IN_DELETE_SELF | _IN_MOVE_SELF):
                self.lost = True
            # IN_ATTRIB: a chmod/chown may make a previously skipped directory readable.
            # The event is in _IN_WATCH_MASK, so it also marks the tree changed below.
            if (mask & _IN_ISDIR and raw_name
                    and mask & (_IN_CREATE | _IN_MOVED_TO | _IN_ATTRIB)):
                try:
                    self._add_tree(directory / os.fsdecode(raw_name))
                except OSError as exc:
                    if exc.errno not in (errno.ENOENT, errno.ENOTDIR):
                        self.lost = True
            if mask & _IN_WATCH_MASK:
                changed = True
        return changed

    def _on_fd_event(self, fd: int, _events: int) -> None:
        if fd != self._fd:
            return
        changed = False
        try:
            while True:
                try:
                    data = os.read(fd, 16384)
                except BlockingIOError:
                    break
                if not data:
                    break
                changed = self._consume(data) or changed
        except OSError:
            self.lost = True
            self.stop()
            self._on_change()
            return
        if changed or self.lost:
            self._on_change()

    def stop(self) -> None:
        fd = self._fd
        self._fd = None
        if self._ioloop is not None and fd is not None:
            try:
                self._ioloop.remove_handler(fd)
            except Exception:  # code-quality: allow[swallowed-exception] - loop teardown
                pass
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        self._ioloop = None
        self._wd_to_path.clear()
        self._libc = None


class StreamHub:
    """Per-app SSE broker: tickets, subscribers and ``.gsd`` change scanning."""

    def __init__(
        self,
        repo_root: Optional[Path],
        *,
        ticket_ttl_s: float = TICKET_TTL_S,
        max_tickets: int = MAX_TICKETS,
        poll_interval_s: float = POLL_INTERVAL_S,
        keepalive_s: float = KEEPALIVE_S,
        clock: Callable[[], float] = time.monotonic,
        watcher_factory: Optional[Callable[[Path, Callable[[], None]], Any]] = None,
    ) -> None:
        self.repo_root = Path(repo_root) if repo_root is not None else None
        self.ticket_ttl_s = float(ticket_ttl_s)
        self.max_tickets = int(max_tickets)
        self.poll_interval_s = float(poll_interval_s)
        self.keepalive_s = float(keepalive_s)
        self._clock = clock
        self._watcher_factory = watcher_factory or _InotifyWatcher
        self._tickets: Dict[str, float] = {}
        self._subscribers: List[asyncio.Queue[str | None]] = []
        self._last_signature: Optional[Tuple[int, int, int, bool, str]] = None
        self._initialized = False
        self._poll_cb: Optional[PeriodicCallback] = None
        self._watcher: Any = None
        self._mode: Optional[str] = None
        self._change_pending = False
        self._debounce_cb: Any = None
        self._retry_delay = 0.0
        self._retry_at = 0.0

    @property
    def watcher_kind(self) -> Optional[str]:
        """Active change source: ``"inotify"``, ``"poll"`` or ``None``."""
        return self._mode

    # -- tickets -----------------------------------------------------------
    def _prune_tickets(self, now: float) -> None:
        for key in [k for k, exp in self._tickets.items() if exp <= now]:
            del self._tickets[key]

    def mint_ticket(self) -> Dict[str, Any]:
        """Mint one single-use ticket; returns ``{"ticket", "ttl_s"}``."""
        now = self._clock()
        self._prune_tickets(now)
        while len(self._tickets) >= self.max_tickets:
            oldest = min(self._tickets, key=self._tickets.__getitem__)
            del self._tickets[oldest]
        token = secrets.token_urlsafe(32)
        key = hashlib.sha256(token.encode("utf-8")).hexdigest()
        self._tickets[key] = now + self.ticket_ttl_s
        return {"ticket": token, "ttl_s": self.ticket_ttl_s}

    def consume_ticket(self, token: Optional[str]) -> bool:
        """Consume a ticket once; True only for a live, unused ticket."""
        if not isinstance(token, str) or not token or len(token) > 256:
            return False
        now = self._clock()
        self._prune_tickets(now)
        key = hashlib.sha256(token.encode("utf-8")).hexdigest()
        expires = self._tickets.pop(key, None)
        return expires is not None

    # -- subscribers -------------------------------------------------------
    def subscribe(self) -> asyncio.Queue[str | None]:
        queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=_QUEUE_MAXSIZE)
        self._subscribers.append(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str | None]) -> None:
        try:
            self._subscribers.remove(queue)
        except ValueError:
            pass

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    def broadcast(self, frame: str) -> int:
        """Queue ``frame`` to every subscriber; returns the number queued."""
        delivered = 0
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(frame)
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    queue.put_nowait(frame)
                except asyncio.QueueFull:
                    continue
            delivered += 1
        return delivered

    def change_frame(self) -> str:
        payload = json.dumps({"at": time.time()}, separators=(",", ":"))
        return f"event: change\ndata: {payload}\n\n"

    def close_all(self) -> None:
        """Wake and drop every subscriber (used on shutdown and in tests)."""
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(None)
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                    queue.put_nowait(None)
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    pass
        self._subscribers.clear()

    # -- change scanning ---------------------------------------------------
    def signature(self) -> Optional[Tuple[int, int, int, bool, str]]:
        """Bounded fingerprint of ``<repo>/.gsd`` (None when absent).

        Includes a SHA-256 digest of relative paths, sizes and mtimes so a
        rename with unchanged count/size/mtime is still detected.
        """
        root = self.repo_root
        if root is None:
            return None
        gsd = root / ".gsd"
        if not gsd.is_dir():
            return None
        count = 0
        newest = 0
        total = 0
        capped = False
        digest = hashlib.sha256()
        stack = [gsd]
        while stack:
            directory = stack.pop()
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        count += 1
                        if count > MAX_SCAN_ENTRIES:
                            capped = True
                            break
                        try:
                            stat = entry.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        try:
                            rel = os.fsencode(
                                os.path.relpath(entry.path, gsd))
                            if entry.is_dir(follow_symlinks=False):
                                stack.append(Path(entry.path))
                                digest.update(b"D" + rel + b"\0")
                            else:
                                total += stat.st_size
                                if stat.st_mtime_ns > newest:
                                    newest = stat.st_mtime_ns
                                digest.update(
                                    b"F" + rel + b"\0"
                                    + str(stat.st_size).encode("ascii") + b"\0"
                                    + str(stat.st_mtime_ns).encode("ascii") + b"\0")
                        except OSError:
                            continue
            except OSError:
                continue
            if capped:
                break
        return (count, newest, total, capped, digest.hexdigest())

    def scan(self) -> bool:
        """Broadcast ``event: change`` when the ``.gsd`` signature changed.

        In polling mode it also upgrades to inotify once ``.gsd`` exists.
        """
        return self._apply_signature(self.signature())

    async def _poll(self) -> None:
        """One polling tick: walk ``.gsd`` in a worker thread, not the IOLoop.

        ``PeriodicCallback`` awaits this before scheduling the next tick, so
        walks never overlap, and a tick that stops it (inotify upgrade) is the
        last one.
        """
        callback = self._poll_cb
        signature = await IOLoop.current().run_in_executor(None, self.signature)
        if self._poll_cb is callback:
            self._apply_signature(signature)

    def _apply_signature(
        self, signature: Optional[Tuple[int, int, int, bool, str]]
    ) -> bool:
        if not self._initialized:
            self._initialized = True
            self._last_signature = signature
            return False
        changed = False
        if signature != self._last_signature:
            self._last_signature = signature
            self.broadcast(self.change_frame())
            changed = True
        # On the loop this costs one stat; only the tree walk goes to a worker.
        # A successful upgrade stops polling, so it broadcasts at most once.
        gsd = self.repo_root / ".gsd" if self.repo_root is not None else None
        if self._poll_cb is not None and self._watcher is None and gsd is not None:
            if not gsd.is_dir():
                self._reset_retry()  # watch a re-created tree without delay
            elif self._clock() >= self._retry_at and self._try_start_watcher(gsd):
                self._poll_cb.stop()
                self._poll_cb = None
                self._mode = "inotify"
                if not changed:
                    # A write after the walk but before the watch has no event.
                    self.broadcast(self.change_frame())
                    changed = True
        return changed

    # -- watcher callbacks -------------------------------------------------
    def _on_watch_change(self) -> None:
        self._change_pending = True
        if self._debounce_cb is not None:
            return
        self._debounce_cb = IOLoop.current().call_later(
            WATCH_DEBOUNCE_S, self._flush_watch_change
        )

    def _flush_watch_change(self) -> None:
        self._debounce_cb = None
        if not self._change_pending:
            return
        self._change_pending = False
        if self._watcher is not None and getattr(self._watcher, "lost", False):
            self._fallback_to_poll()
        self.broadcast(self.change_frame())

    def _try_start_watcher(self, gsd: Path) -> bool:
        try:
            watcher = self._watcher_factory(gsd, self._on_watch_change)
            watcher.start()
        except OSError:
            self._retry_delay = min(
                WATCH_RETRY_MAX_S,
                max(self.poll_interval_s, self._retry_delay * 2))
            self._retry_at = self._clock() + self._retry_delay
            return False
        self._watcher = watcher
        self._reset_retry()
        return True

    def _reset_retry(self) -> None:
        self._retry_delay = 0.0
        self._retry_at = 0.0

    def _fallback_to_poll(self) -> None:
        if self._watcher is not None:
            try:
                self._watcher.stop()
            except OSError:
                pass
            self._watcher = None
        if self._poll_cb is None:
            self._poll_cb = PeriodicCallback(
                self._poll, max(0.05, self.poll_interval_s) * 1000.0)
            self._poll_cb.start()
        self._mode = "poll"

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        if self._watcher is not None or self._poll_cb is not None:
            return
        gsd = self.repo_root / ".gsd" if self.repo_root is not None else None
        if gsd is not None and gsd.is_dir() and self._try_start_watcher(gsd):
            self._mode = "inotify"
        else:
            self._poll_cb = PeriodicCallback(
                self._poll, max(0.05, self.poll_interval_s) * 1000.0)
            self._mode = "poll"
        self._initialized = True
        self._last_signature = self.signature()
        if self._poll_cb is not None:
            self._poll_cb.start()

    def stop(self) -> None:
        if self._watcher is not None:
            try:
                self._watcher.stop()
            except OSError:
                pass
            self._watcher = None
        if self._debounce_cb is not None:
            try:
                self._debounce_cb.cancel()
            except Exception:  # code-quality: allow[swallowed-exception] - loop teardown
                pass
            self._debounce_cb = None
        self._change_pending = False
        if self._poll_cb is not None:
            self._poll_cb.stop()
            self._poll_cb = None
        self._reset_retry()
        self._mode = None


class StreamHandler(CoreHandler):
    """``GET /stream`` - Server-Sent Events stream authenticated by cookie."""

    async def get(self) -> None:
        hub = self.settings.get("stream_hub")
        token = self.get_cookie(TICKET_COOKIE)
        self.clear_cookie(TICKET_COOKIE, path=TICKET_COOKIE_PATH)
        if hub is None or not hub.consume_ticket(token):
            self.set_status(401)
            self.set_header("Content-Type", "application/json")
            self.set_header("Cache-Control", "no-store")
            self.write(json.dumps({"error": "invalid_ticket"}))
            return
        self.set_status(200)
        self.set_header("Content-Type", "text/event-stream; charset=utf-8")
        self.set_header("Cache-Control", "no-store")
        self.set_header("X-Content-Type-Options", "nosniff")
        self.set_header("Referrer-Policy", "no-referrer")
        self.set_header("X-Accel-Buffering", "no")
        queue = hub.subscribe()
        self._hub = hub
        self._queue = queue
        try:
            self.write('event: ready\ndata: {"retry_ms": 2000}\n\n')
            await self.flush()
            while True:
                try:
                    frame = await asyncio.wait_for(queue.get(), timeout=hub.keepalive_s)
                except asyncio.TimeoutError:
                    frame = ": keepalive\n\n"
                if frame is None:
                    break
                self.write(frame)
                await self.flush()
        except (StreamClosedError, asyncio.CancelledError):
            pass
        finally:
            hub.unsubscribe(queue)

    def on_connection_close(self) -> None:
        hub = getattr(self, "_hub", None)
        queue = getattr(self, "_queue", None)
        if hub is not None and queue is not None:
            hub.unsubscribe(queue)
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            try:
                queue.put_nowait(None)
            except asyncio.QueueFull:
                pass
