"""Phase 55 + 58: Tornado SSE live push for the Core UI.

Covers the ticket broker (single-use, expiry, cap, hashed storage), the
bounded .gsd signature scanner and broadcast, close_all wake-ups, the inotify
watcher with polling fallback, the cookie-based HTTP ticket handshake, and a
real streaming GET /stream exchange that emits event: ready then
event: change after a .gsd write.
"""

import asyncio
import errno
import json
import os
import shutil
import tempfile
import threading
import unittest
from http.cookies import Morsel, SimpleCookie
from pathlib import Path
from typing import Any, Callable, Optional, Tuple
from unittest import mock

from tornado.httpclient import HTTPResponse
from tornado.ioloop import IOLoop
from tornado.testing import AsyncHTTPTestCase, AsyncTestCase, gen_test
from tornado.web import Application

from core_app.app import make_app
from core_app.config import Config
from core_app.stream import (
    StreamHub,
    TICKET_COOKIE,
    TICKET_COOKIE_PATH,
    WATCH_DEBOUNCE_S,
    WATCH_RETRY_MAX_S,
    _InotifyWatcher,
)

TOKEN = "stream-test-token-55"
ENV_KEYS = ("CORE_API_TOKEN", "CORE_CHECKPOINT_TOKEN", "CORE_AUTH_TOKEN")


class HubTicketTests(unittest.TestCase):
    def test_ticket_is_single_use_and_expires(self) -> None:
        now = [100.0]
        hub = StreamHub(None, ticket_ttl_s=10.0, clock=lambda: now[0])
        minted = hub.mint_ticket()
        self.assertEqual(minted["ttl_s"], 10.0)
        ticket = minted["ticket"]
        self.assertGreaterEqual(len(ticket), 32)
        self.assertNotIn(ticket, hub._tickets)
        self.assertTrue(hub.consume_ticket(ticket))
        self.assertFalse(hub.consume_ticket(ticket))
        again = hub.mint_ticket()["ticket"]
        now[0] += 10.5
        self.assertFalse(hub.consume_ticket(again))

    def test_ticket_cap_drops_oldest(self) -> None:
        hub = StreamHub(None, max_tickets=3)
        tickets = [hub.mint_ticket()["ticket"] for _ in range(5)]
        self.assertLessEqual(len(hub._tickets), 3)
        self.assertEqual(
            [hub.consume_ticket(t) for t in tickets],
            [False, False, True, True, True],
        )

    def test_bad_tokens_rejected(self) -> None:
        hub = StreamHub(None)
        for bad in (None, "", "   ", "x" * 300, 5, ["x"]):
            self.assertFalse(hub.consume_ticket(bad))  # type: ignore[arg-type]


class HubScanTests(unittest.TestCase):
    def test_scan_broadcasts_only_on_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gsd = root / ".gsd"
            gsd.mkdir()
            (gsd / "a.json").write_text("1", encoding="utf-8")
            hub = StreamHub(root)
            queue = hub.subscribe()
            self.assertFalse(hub.scan())  # baseline
            self.assertTrue(queue.empty())
            self.assertFalse(hub.scan())
            (gsd / "a.json").write_text("12", encoding="utf-8")
            self.assertTrue(hub.scan())
            frame = queue.get_nowait()
            assert frame is not None
            self.assertTrue(frame.startswith("event: change\ndata: "), frame)
            self.assertTrue(frame.endswith("\n\n"))
            self.assertEqual(json.loads(frame.split("data: ", 1)[1])["at"] > 0, True)
            self.assertFalse(hub.scan())

    def test_scan_without_gsd_is_stable_and_detects_creation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            hub = StreamHub(root)
            queue = hub.subscribe()
            self.assertFalse(hub.scan())
            self.assertFalse(hub.scan())
            self.assertTrue(queue.empty())
            (root / ".gsd").mkdir()
            self.assertTrue(hub.scan())
            self.assertFalse(queue.empty())

    def test_scan_detects_rename_with_same_size_and_mtime(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gsd = root / ".gsd"
            gsd.mkdir()
            source = gsd / "a.json"
            source.write_text("x", encoding="utf-8")
            hub = StreamHub(root)
            self.assertFalse(hub.scan())
            os.rename(source, gsd / "b.json")
            self.assertTrue(hub.scan())

    def test_scan_skips_an_unreadable_subdirectory(self) -> None:
        real_scandir = os.scandir

        def scandir(path: str) -> Any:
            if Path(path).name == "locked":
                raise PermissionError(errno.EACCES, "denied", str(path))
            return real_scandir(path)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gsd = root / ".gsd"
            (gsd / "locked").mkdir(parents=True)
            (gsd / "a.json").write_text("1", encoding="utf-8")
            hub = StreamHub(root)
            with mock.patch("core_app.stream.os.scandir", scandir):
                self.assertFalse(hub.scan())  # baseline
                (gsd / "a.json").write_text("12", encoding="utf-8")
                self.assertTrue(hub.scan())

    def test_queue_full_drops_oldest(self) -> None:
        hub = StreamHub(None)
        queue = hub.subscribe()
        for i in range(40):
            hub.broadcast(f"frame-{i}\n\n")
        items = [queue.get_nowait() for _ in range(queue.qsize())]
        self.assertEqual(len(items), 32)
        self.assertEqual(items[0], "frame-8\n\n")
        self.assertEqual(items[-1], "frame-39\n\n")

    def test_close_all_wakes_and_clears_subscribers(self) -> None:
        hub = StreamHub(None)
        queue = hub.subscribe()
        self.assertEqual(hub.subscriber_count, 1)
        hub.close_all()
        self.assertIsNone(queue.get_nowait())
        self.assertEqual(hub.subscriber_count, 0)


class _BrokenWatcher:
    def __init__(self, root: Path, on_change: Callable[[], None]) -> None:
        self.root = root
        self.on_change = on_change

    def start(self) -> None:
        raise OSError(errno.ENOSYS, "inotify unavailable")

    def stop(self) -> None:
        return None


class HubWatchTests(AsyncTestCase):
    @gen_test
    async def test_unreadable_subdirectory_is_skipped_not_fatal(self) -> None:
        real_add = _InotifyWatcher._add_watch

        def add_watch(watcher: _InotifyWatcher, directory: Path) -> None:
            if directory.name == "locked":
                raise PermissionError(errno.EACCES, "denied", str(directory))
            real_add(watcher, directory)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gsd = root / ".gsd"
            (gsd / "locked").mkdir(parents=True)
            (gsd / "open").mkdir()
            hub = StreamHub(root)
            queue = hub.subscribe()
            with mock.patch.object(_InotifyWatcher, "_add_watch", add_watch):
                hub.start()
                try:
                    self.assertEqual(hub.watcher_kind, "inotify")
                    (gsd / "open" / "a.json").write_text("1", encoding="utf-8")
                    await self._drain(queue)
                finally:
                    hub.stop()

    @gen_test
    async def test_directory_that_becomes_readable_gets_watched(self) -> None:
        real_add = _InotifyWatcher._add_watch
        denied = [True]

        def add_watch(watcher: _InotifyWatcher, directory: Path) -> None:
            if denied[0] and directory.name == "locked":
                raise PermissionError(errno.EACCES, "denied", str(directory))
            real_add(watcher, directory)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            locked = root / ".gsd" / "locked"
            locked.mkdir(parents=True)
            hub = StreamHub(root)
            queue = hub.subscribe()
            with mock.patch.object(_InotifyWatcher, "_add_watch", add_watch):
                hub.start()
                try:
                    denied[0] = False
                    os.chmod(locked, 0o700)
                    await self._drain(queue)
                    (locked / "a.json").write_text("1", encoding="utf-8")
                    await self._drain(queue)
                finally:
                    hub.stop()

    def test_sustained_events_do_not_postpone_the_debounced_broadcast(self) -> None:
        hub = StreamHub(None)
        queue = hub.subscribe()
        with mock.patch("core_app.stream.IOLoop.current") as current:
            for _ in range(5):
                hub._on_watch_change()
            call_later = current.return_value.call_later
            call_later.assert_called_once()
            delay, flush = call_later.call_args.args
            self.assertEqual(delay, WATCH_DEBOUNCE_S)
            flush()
            self.assertEqual(queue.qsize(), 1)
            hub._on_watch_change()
            self.assertEqual(call_later.call_count, 2)

    @gen_test
    async def test_watcher_retries_back_off_up_to_the_cap(self) -> None:
        now = [0.0]
        attempts = []

        class Failing(_BrokenWatcher):
            def start(self) -> None:
                attempts.append(now[0])
                super().start()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gsd").mkdir()
            hub = StreamHub(root, watcher_factory=Failing, clock=lambda: now[0],
                            poll_interval_s=1.0)
            hub.start()
            try:
                for second in range(1, 250):
                    now[0] = float(second)
                    hub.scan()
            finally:
                hub.stop()
        self.assertEqual(attempts, [0, 1, 3, 7, 15, 31, 63, 123, 183, 243])
        self.assertEqual(attempts[-1] - attempts[-2], WATCH_RETRY_MAX_S)

    @gen_test
    async def test_late_watcher_upgrade_broadcasts_even_without_a_diff(self) -> None:
        # A write between the polling walk and the new watch raises no event.
        starts = []

        class SecondTry(_BrokenWatcher):
            def start(self) -> None:
                starts.append(1)
                if len(starts) == 1:
                    super().start()

        now = [0.0]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gsd").mkdir()
            hub = StreamHub(root, watcher_factory=SecondTry,
                            clock=lambda: now[0], poll_interval_s=60.0)
            queue = hub.subscribe()
            hub.start()
            try:
                now[0] = 61.0
                hub.scan()
                self.assertEqual(hub.watcher_kind, "inotify")
                self.assertEqual(queue.qsize(), 1)
            finally:
                hub.stop()

    @gen_test
    async def test_polling_walks_the_tree_off_the_ioloop(self) -> None:
        threads = []
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gsd").mkdir()
            hub = StreamHub(root, watcher_factory=_BrokenWatcher,
                            poll_interval_s=0.05)
            queue = hub.subscribe()
            hub.start()
            real_signature = hub.signature

            def signature() -> Optional[Tuple[int, int, int, bool, str]]:
                threads.append(threading.get_ident())
                return real_signature()

            hub.signature = signature  # type: ignore[method-assign]
            try:
                (root / ".gsd" / "a.json").write_text("1", encoding="utf-8")
                await self._drain(queue)
            finally:
                hub.stop()
        self.assertTrue(threads)
        self.assertNotIn(threading.get_ident(), threads)

    async def _drain(self, queue: "asyncio.Queue[Any]", timeout: float=2.0) -> None:
        frame = await asyncio.wait_for(queue.get(), timeout=timeout)
        self.assertTrue(frame.startswith("event: change"), frame)
        await asyncio.sleep(0.12)
        while not queue.empty():
            queue.get_nowait()

    @gen_test
    async def test_inotify_watcher_broadcasts_and_follows_new_subdirectories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gsd = root / ".gsd"
            gsd.mkdir()
            (gsd / "a.json").write_text("1", encoding="utf-8")
            hub = StreamHub(root)
            queue = hub.subscribe()
            hub.start()
            fd = None
            try:
                self.assertEqual(hub.watcher_kind, "inotify")
                fd = hub._watcher._fd
                (gsd / "a.json").write_text("12", encoding="utf-8")
                await self._drain(queue)

                sub = gsd / "sub"
                sub.mkdir()
                await self._drain(queue)
                (sub / "b.json").write_text("x", encoding="utf-8")
                await self._drain(queue)
            finally:
                hub.stop()
                self.assertIsNone(hub.watcher_kind)
                if fd is not None:
                    with self.assertRaises(OSError):
                        os.fstat(fd)

    @gen_test
    async def test_inotify_falls_back_to_poll_when_gsd_is_replaced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gsd = root / ".gsd"
            gsd.mkdir()
            (gsd / "a.json").write_text("1", encoding="utf-8")
            hub = StreamHub(root, poll_interval_s=0.05)
            queue = hub.subscribe()
            hub.start()
            try:
                self.assertEqual(hub.watcher_kind, "inotify")
                shutil.rmtree(gsd)
                await self._drain(queue)
                self.assertEqual(hub.watcher_kind, "poll")
                gsd.mkdir()
                (gsd / "a.json").write_text("1", encoding="utf-8")
                await self._drain(queue)
                (gsd / "a.json").write_text("2", encoding="utf-8")
                await self._drain(queue)
            finally:
                hub.stop()

    @gen_test
    async def test_polling_fallback_when_inotify_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gsd = root / ".gsd"
            gsd.mkdir()
            (gsd / "a.json").write_text("1", encoding="utf-8")
            hub = StreamHub(
                root,
                watcher_factory=_BrokenWatcher,
                poll_interval_s=0.05,
            )
            queue = hub.subscribe()
            hub.start()
            try:
                self.assertEqual(hub.watcher_kind, "poll")
                (gsd / "a.json").write_text("12", encoding="utf-8")
                await self._drain(queue)
            finally:
                hub.stop()
                self.assertIsNone(hub.watcher_kind)


class StreamHttpTests(AsyncHTTPTestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        env = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
        env["CORE_API_TOKEN"] = TOKEN
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmpdir.cleanup)
        super().setUp()

    def get_app(self) -> Application:
        return make_app(Config(
            host="127.0.0.1", port=0, repo_root=Path(self.tmpdir.name)))

    def _ticket(self, token: Optional[str] = TOKEN) -> HTTPResponse:
        headers = {"Authorization": "Bearer " + token} if token is not None else {}
        return self.fetch(
            self.get_url("/stream/ticket"), method="POST", headers=headers,
            body="", raise_error=False)

    def _cookie_from(self, resp: HTTPResponse) -> "Morsel[str]":
        header = resp.headers.get("Set-Cookie")
        self.assertIsNotNone(header)
        assert header is not None
        jar = SimpleCookie()
        jar.load(header)
        self.assertIn(TICKET_COOKIE, jar)
        return jar[TICKET_COOKIE]

    def test_ticket_requires_bearer(self) -> None:
        resp = self._ticket(token=None)
        self.assertEqual(resp.code, 401)
        resp = self._ticket(token="wrong")
        self.assertEqual(resp.code, 401)
        self.assertIsNone(resp.headers.get("Set-Cookie"))

    def test_ticket_cookie_is_httponly_strict_and_body_has_no_ticket(self) -> None:
        resp = self._ticket()
        self.assertEqual(resp.code, 200)
        body = json.loads(resp.body)
        self.assertEqual(set(body), {"ttl_s"})
        self.assertGreater(body["ttl_s"], 0)
        morsel = self._cookie_from(resp)
        self.assertGreaterEqual(len(morsel.value), 32)
        self.assertEqual(morsel["path"], TICKET_COOKIE_PATH)
        self.assertEqual(morsel["samesite"].lower(), "strict")
        self.assertTrue(morsel["httponly"])
        self.assertNotIn(morsel.value, resp.body.decode("utf-8"))
        hub = self._app.settings["stream_hub"]
        self.assertIsInstance(hub, StreamHub)
        self.assertNotIn(morsel.value, hub._tickets)
        self.assertNotIn(TOKEN, resp.body.decode("utf-8"))

    def test_stream_rejects_missing_unknown_query_and_reused_cookie(self) -> None:
        self.assertEqual(self.fetch(self.get_url("/stream"), raise_error=False).code, 401)
        self.assertEqual(
            self.fetch(self.get_url("/stream?ticket=nope"), raise_error=False).code, 401)
        hub = self._app.settings["stream_hub"]
        ticket = hub.mint_ticket()["ticket"]
        # A query-string ticket is never accepted, even when valid.
        self.assertEqual(
            self.fetch(self.get_url("/stream?ticket=" + ticket), raise_error=False).code,
            401,
        )
        # Cookie path: consume once, then reuse fails.
        cookie = hub.mint_ticket()["ticket"]
        headers = {"Cookie": f"{TICKET_COOKIE}={cookie}"}
        # Manually consume via a normal HTTP request path is hard (stream stays
        # open), so prove single-use at the hub/HTTP boundary with close_all.
        loop = IOLoop.current()
        state = {"closed": False}

        def closer() -> None:
            if not state["closed"] and hub.subscriber_count:
                state["closed"] = True
                hub.close_all()
            elif not state["closed"]:
                loop.call_later(0.02, closer)

        loop.call_later(0.02, closer)
        first = self.fetch(
            self.get_url("/stream"),
            headers=headers,
            request_timeout=10,
            raise_error=False,
        )
        self.assertEqual(first.code, 200, first.body)
        second = self.fetch(
            self.get_url("/stream"),
            headers=headers,
            request_timeout=10,
            raise_error=False,
        )
        self.assertEqual(second.code, 401)

    def test_expired_cookie_rejected(self) -> None:
        hub = self._app.settings["stream_hub"]
        hub.ticket_ttl_s = 0.0
        ticket = hub.mint_ticket()["ticket"]
        resp = self.fetch(
            self.get_url("/stream"),
            headers={"Cookie": f"{TICKET_COOKIE}={ticket}"},
            raise_error=False,
        )
        self.assertEqual(resp.code, 401)

    def test_stream_emits_ready_then_change(self) -> None:
        resp_ticket = self._ticket()
        cookie = self._cookie_from(resp_ticket).value
        hub = self._app.settings["stream_hub"]
        gsd = Path(self.tmpdir.name) / ".gsd"
        gsd.mkdir()
        (gsd / "events.jsonl").write_text("a", encoding="utf-8")
        hub.scan()  # baseline
        loop = IOLoop.current()
        state = {"changed": False}

        def tick() -> None:
            if hub.subscriber_count == 0:
                loop.call_later(0.02, tick)
                return
            if not state["changed"]:
                (gsd / "events.jsonl").write_text("ab", encoding="utf-8")
                hub.scan()
                state["changed"] = True
                loop.call_later(0.05, hub.close_all)
            else:
                hub.close_all()

        loop.call_later(0.02, tick)
        resp = self.fetch(
            self.get_url("/stream"),
            headers={"Cookie": f"{TICKET_COOKIE}={cookie}"},
            request_timeout=10,
            raise_error=False,
        )
        self.assertEqual(resp.code, 200, resp.body)
        self.assertEqual(resp.headers["Content-Type"],
                         "text/event-stream; charset=utf-8")
        self.assertEqual(resp.headers["Cache-Control"], "no-store")
        self.assertEqual(resp.headers["X-Accel-Buffering"], "no")
        self.assertEqual(resp.headers["X-Frame-Options"], "DENY")
        self.assertEqual(resp.headers["X-Content-Type-Options"], "nosniff")
        text = resp.body.decode("utf-8")
        self.assertIn("event: ready\n", text)
        self.assertIn("event: change\n", text)
        self.assertEqual(hub.subscriber_count, 0)


if __name__ == "__main__":
    unittest.main()
