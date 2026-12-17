"""Phase 55: Tornado SSE live push for the Core UI.

Covers the ticket broker (single-use, expiry, cap, hashed storage), the
``.gsd`` signature scanner and broadcast, ``close_all`` wake-ups, HTTP ticket
auth and a real streaming ``GET /stream?ticket=...`` exchange that emits
``event: ready`` then ``event: change`` after a ``.gsd`` write.
"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tornado.ioloop import IOLoop
from tornado.testing import AsyncHTTPTestCase

from core_app.app import make_app
from core_app.config import Config
from core_app.stream import StreamHub

TOKEN = "stream-test-token-55"
ENV_KEYS = ("CORE_API_TOKEN", "CORE_CHECKPOINT_TOKEN", "CORE_AUTH_TOKEN")


class HubTicketTests(unittest.TestCase):
    def test_ticket_is_single_use_and_expires(self):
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

    def test_ticket_cap_drops_oldest(self):
        hub = StreamHub(None, max_tickets=3)
        tickets = [hub.mint_ticket()["ticket"] for _ in range(5)]
        self.assertLessEqual(len(hub._tickets), 3)
        self.assertEqual(
            [hub.consume_ticket(t) for t in tickets],
            [False, False, True, True, True],
        )

    def test_bad_tokens_rejected(self):
        hub = StreamHub(None)
        for bad in (None, "", "   ", "x" * 300, 5, ["x"]):
            self.assertFalse(hub.consume_ticket(bad))


class HubScanTests(unittest.TestCase):
    def test_scan_broadcasts_only_on_change(self):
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
            self.assertTrue(frame.startswith("event: change\ndata: "), frame)
            self.assertTrue(frame.endswith("\n\n"))
            self.assertEqual(json.loads(frame.split("data: ", 1)[1])["at"] > 0, True)
            self.assertFalse(hub.scan())

    def test_scan_without_gsd_is_stable_and_detects_creation(self):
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

    def test_queue_full_drops_oldest(self):
        hub = StreamHub(None)
        queue = hub.subscribe()
        for i in range(40):
            hub.broadcast(f"frame-{i}\n\n")
        items = [queue.get_nowait() for _ in range(queue.qsize())]
        self.assertEqual(len(items), 32)
        self.assertEqual(items[0], "frame-8\n\n")
        self.assertEqual(items[-1], "frame-39\n\n")

    def test_close_all_wakes_and_clears_subscribers(self):
        hub = StreamHub(None)
        queue = hub.subscribe()
        self.assertEqual(hub.subscriber_count, 1)
        hub.close_all()
        self.assertIsNone(queue.get_nowait())
        self.assertEqual(hub.subscriber_count, 0)


class StreamHttpTests(AsyncHTTPTestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        env = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
        env["CORE_API_TOKEN"] = TOKEN
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmpdir.cleanup)
        super().setUp()

    def get_app(self):
        return make_app(Config(
            host="127.0.0.1", port=0, repo_root=Path(self.tmpdir.name)))

    def _ticket(self, token=TOKEN):
        headers = {"Authorization": "Bearer " + token} if token is not None else {}
        return self.fetch(
            self.get_url("/stream/ticket"), method="POST", headers=headers,
            body="", raise_error=False)

    def test_ticket_requires_bearer(self):
        resp = self._ticket(token=None)
        self.assertEqual(resp.code, 401)
        resp = self._ticket(token="wrong")
        self.assertEqual(resp.code, 401)

    def test_ticket_endpoint_mints_hashed_single_use_ticket(self):
        resp = self._ticket()
        self.assertEqual(resp.code, 200)
        body = json.loads(resp.body)
        self.assertEqual(set(body), {"ticket", "ttl_s"})
        self.assertGreaterEqual(len(body["ticket"]), 32)
        hub = self._app.settings["stream_hub"]
        self.assertIsInstance(hub, StreamHub)
        self.assertNotIn(body["ticket"], hub._tickets)
        self.assertNotIn(TOKEN, resp.body.decode("utf-8"))

    def test_stream_rejects_missing_unknown_and_reused_ticket(self):
        self.assertEqual(self.fetch(self.get_url("/stream"), raise_error=False).code, 401)
        self.assertEqual(
            self.fetch(self.get_url("/stream?ticket=nope"), raise_error=False).code, 401)
        hub = self._app.settings["stream_hub"]
        ticket = hub.mint_ticket()["ticket"]
        self.assertTrue(hub.consume_ticket(ticket))
        self.assertEqual(
            self.fetch(self.get_url("/stream?ticket=" + ticket), raise_error=False).code,
            401,
        )

    def test_stream_emits_ready_then_change(self):
        ticket = json.loads(self._ticket().body)["ticket"]
        hub = self._app.settings["stream_hub"]
        gsd = Path(self.tmpdir.name) / ".gsd"
        gsd.mkdir()
        (gsd / "events.jsonl").write_text("a", encoding="utf-8")
        hub.scan()  # baseline
        loop = IOLoop.current()
        state = {"changed": False}

        def tick():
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
        resp = self.fetch(self.get_url("/stream?ticket=" + ticket),
                          request_timeout=10, raise_error=False)
        self.assertEqual(resp.code, 200, resp.body)
        self.assertEqual(resp.headers["Content-Type"],
                         "text/event-stream; charset=utf-8")
        self.assertEqual(resp.headers["Cache-Control"], "no-store")
        self.assertEqual(resp.headers["X-Accel-Buffering"], "no")
        text = resp.body.decode("utf-8")
        self.assertIn("event: ready\n", text)
        self.assertIn("event: change\n", text)
        self.assertEqual(hub.subscriber_count, 0)


if __name__ == "__main__":
    unittest.main()
