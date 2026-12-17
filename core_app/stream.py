"""Tornado SSE live push for the Core UI (phase 55).

The UI must not poll ``POST /dispatch`` every two seconds while a run is live.
Instead the bearer-authenticated ``POST /stream/ticket`` mints a single-use,
short-lived opaque ticket, and ``GET /stream?ticket=...`` consumes it once and
holds a Server-Sent Events stream. The bearer token itself never appears in a
URL: tickets are random, stored SHA-256-hashed, expire after ``ticket_ttl_s``
and are capped at ``max_tickets``.

A ``StreamHub`` scans ``<repo>/.gsd`` (bounded to ``MAX_SCAN_ENTRIES``) and
broadcasts ``event: change`` whenever the tree signature changes; handlers
emit ``: keepalive`` comments when idle. ``scan()`` is exposed so tests drive
it deterministically without waiting for the periodic callback.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from tornado import web
from tornado.ioloop import PeriodicCallback
from tornado.iostream import StreamClosedError

__all__ = [
    "StreamHub",
    "StreamHandler",
    "TICKET_TTL_S",
    "MAX_TICKETS",
    "POLL_INTERVAL_S",
    "KEEPALIVE_S",
    "MAX_SCAN_ENTRIES",
]

TICKET_TTL_S = 30.0
MAX_TICKETS = 64
POLL_INTERVAL_S = 1.0
KEEPALIVE_S = 15.0
MAX_SCAN_ENTRIES = 5000
_QUEUE_MAXSIZE = 32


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
    ) -> None:
        self.repo_root = Path(repo_root) if repo_root is not None else None
        self.ticket_ttl_s = float(ticket_ttl_s)
        self.max_tickets = int(max_tickets)
        self.poll_interval_s = float(poll_interval_s)
        self.keepalive_s = float(keepalive_s)
        self._clock = clock
        self._tickets: Dict[str, float] = {}
        self._subscribers: List[asyncio.Queue] = []
        self._last_signature: Optional[Tuple[int, int, int, bool]] = None
        self._initialized = False
        self._poll_cb: Optional[PeriodicCallback] = None

    # -- tickets -----------------------------------------------------------
    def _prune_tickets(self, now: float) -> None:
        for key in [k for k, exp in self._tickets.items() if exp <= now]:
            del self._tickets[key]

    def mint_ticket(self) -> Dict[str, Any]:
        """Mint one single-use ticket; returns ``{"ticket", "ttl_s"}``."""
        now = self._clock()
        self._prune_tickets(now)
        while len(self._tickets) >= self.max_tickets:
            oldest = min(self._tickets, key=self._tickets.get)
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
    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=_QUEUE_MAXSIZE)
        self._subscribers.append(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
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
    def signature(self) -> Optional[Tuple[int, int, int, bool]]:
        """Bounded fingerprint of ``<repo>/.gsd`` (None when absent)."""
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
        stack = [gsd]
        try:
            while stack:
                directory = stack.pop()
                try:
                    entries = list(os.scandir(directory))
                except OSError:
                    continue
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
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        else:
                            total += stat.st_size
                            if stat.st_mtime_ns > newest:
                                newest = stat.st_mtime_ns
                    except OSError:
                        continue
                if capped:
                    break
        except Exception:
            pass
        return (count, newest, total, capped)

    def scan(self) -> bool:
        """Broadcast ``event: change`` when the ``.gsd`` signature changed."""
        signature = self.signature()
        if not self._initialized:
            self._initialized = True
            self._last_signature = signature
            return False
        if signature == self._last_signature:
            return False
        self._last_signature = signature
        self.broadcast(self.change_frame())
        return True

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        if self._poll_cb is not None:
            return
        self.scan()
        self._poll_cb = PeriodicCallback(
            self.scan, max(0.05, self.poll_interval_s) * 1000.0)
        self._poll_cb.start()

    def stop(self) -> None:
        if self._poll_cb is not None:
            self._poll_cb.stop()
            self._poll_cb = None


class StreamHandler(web.RequestHandler):
    """``GET /stream?ticket=...`` - Server-Sent Events stream of change frames."""

    async def get(self) -> None:
        hub = self.settings.get("stream_hub")
        ticket = self.get_query_argument("ticket", default=None)
        if hub is None or not hub.consume_ticket(ticket):
            self.set_status(401)
            self.set_header("Content-Type", "application/json")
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
                queue.put_nowait(None)
            except asyncio.QueueFull:
                pass
