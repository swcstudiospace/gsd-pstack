"""Stdlib unittest suite for the Core to Substrate client (Substrate 40 Phase 6 joint items).

Covers omp-plugin/scripts/substrate_client.py: the wire (plain and SSE replies), the failure modes (HTTP, transport, tool error, wrong id), the degrade
contract (a Substrate outage never raises into a loop) and bearer resolution. No socket is opened: the opener is injected.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import io
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, cast
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "omp-plugin" / "scripts" / "substrate_client.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("substrate_client_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import substrate_client as sc
else:
    sc = _load()


class _Response(io.BytesIO):
    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def _opener(
    content: object, *, is_error: bool = False, sse: bool = False, rpc_id: int = 1, seen: dict[str, Any] | None = None
) -> Callable[[urllib.request.Request, float], _Response]:
    message = {
        "jsonrpc": "2.0",
        "id": rpc_id,
        "result": {"content": [{"type": "text", "text": json.dumps(content)}], "isError": is_error},
    }
    raw = (f"event: message\ndata: {json.dumps(message)}\n\n" if sse else json.dumps(message)).encode()

    def opener(request: urllib.request.Request, timeout: float) -> _Response:
        if seen is not None:
            seen.update(
                auth=request.get_header("Authorization"), body=json.loads(cast(bytes, request.data)), timeout=timeout
            )
        return _Response(raw)

    return opener


class CallTests(unittest.TestCase):
    def test_a_tool_call_is_one_json_rpc_post_with_the_bearer(self) -> None:
        seen: dict[str, Any] = {}
        client = sc.SubstrateClient("https://s.invalid/mcp", "tok-1", opener=_opener({"ok": True}, seen=seen))
        self.assertEqual(client.call("loop_health", {"graph_id": "g"}), {"ok": True})
        self.assertEqual(seen["auth"], "Bearer tok-1")
        self.assertEqual(seen["body"]["params"], {"name": "loop_health", "arguments": {"graph_id": "g"}})

    def test_sse_framed_and_non_json_replies_are_read(self) -> None:
        self.assertEqual(
            sc.SubstrateClient("https://s/mcp", "t", opener=_opener({"a": 1}, sse=True)).call("t"), {"a": 1}
        )

    def test_a_tool_error_raises_with_the_tools_own_payload(self) -> None:
        client = sc.SubstrateClient(
            "https://s/mcp", "t", opener=_opener({"ok": False, "error": "loop-health.disabled"}, is_error=True)
        )
        with self.assertRaises(sc.SubstrateError) as caught:
            client.call("loop_health")
        self.assertEqual(caught.exception.payload["error"], "loop-health.disabled")

    def test_an_unconfigured_client_never_calls(self) -> None:
        for client in (
            sc.SubstrateClient("", "t"),
            sc.SubstrateClient("https://s/mcp", None),
            sc.SubstrateClient("file:///etc/passwd", "t"),
        ):
            self.assertFalse(client.configured)
            with self.assertRaises(sc.SubstrateError):
                client.call("t")


class DegradeTests(unittest.TestCase):
    def test_a_real_answer_is_ok(self) -> None:
        self.assertEqual(
            sc.SubstrateClient("https://s/mcp", "t", opener=_opener({"v": 2})).degrade("t"),
            sc.Answer(True, {"v": 2}, False, None),
        )

    def test_a_tool_that_is_off_degrades_with_its_code_and_never_raises(self) -> None:
        answer = sc.SubstrateClient(
            "https://s/mcp", "t", opener=_opener({"ok": False, "error": "loop-health.disabled"}, is_error=True)
        ).degrade("t")
        self.assertEqual((answer.ok, answer.degraded, answer.reason), (False, True, "loop-health.disabled"))

    def test_transport_and_http_failures_degrade_without_leaking_the_bearer_or_the_url_userinfo(self) -> None:
        def refused(_request: urllib.request.Request, _timeout: float) -> None:
            raise urllib.error.URLError("refused http://user:hunter2@s")

        answer = sc.SubstrateClient("https://s/mcp", "tok-secret", opener=refused).degrade("t")
        self.assertTrue(answer.degraded)
        self.assertNotIn("tok-secret", str(answer.reason))
        self.assertNotIn("hunter2", str(answer.reason))

        def http_500(_request: urllib.request.Request, _timeout: float) -> None:
            raise urllib.error.HTTPError("http://s", 500, "boom", {}, None)  # type: ignore[arg-type]

        self.assertEqual(sc.SubstrateClient("https://s/mcp", "t", opener=http_500).degrade("t").reason, "t: HTTP 500")

    def test_a_reply_for_another_request_is_no_reply(self) -> None:
        self.assertTrue(
            sc.SubstrateClient("https://s/mcp", "t", opener=_opener({"a": 1}, rpc_id=99)).degrade("t").degraded
        )

    def test_not_configured_says_so(self) -> None:
        self.assertEqual(sc.SubstrateClient("", None).degrade("t").reason, "substrate-not-configured")


class TransportTests(unittest.TestCase):
    """The real opener against loopback servers: where the bearer is allowed to travel."""

    def serve(self, handle: Callable[[BaseHTTPRequestHandler], object]) -> str:
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                handle(self)

            do_GET = do_POST

            def log_message(self, *_: object) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_address[1]}/mcp"

    @staticmethod
    def answer(handler: BaseHTTPRequestHandler) -> None:
        raw = json.dumps(
            {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": '{"ok": true}'}]}}
        ).encode()
        handler.send_response(200)
        handler.send_header("Content-Length", str(len(raw)))
        handler.end_headers()
        handler.wfile.write(raw)

    def test_a_redirect_is_refused_and_the_bearer_is_not_forwarded(self) -> None:
        hits: list[str | None] = []

        def record(handler: BaseHTTPRequestHandler) -> None:
            hits.append(handler.headers.get("Authorization"))
            self.answer(handler)

        elsewhere = self.serve(record)
        for status in (302, 307):

            def redirect(handler: BaseHTTPRequestHandler, status: int = status) -> None:
                handler.send_response(status)
                handler.send_header("Location", elsewhere)
                handler.send_header("Content-Length", "0")
                handler.end_headers()

            answer = sc.SubstrateClient(self.serve(redirect), "tok-1").degrade("t")
            self.assertEqual(answer.reason, f"t: HTTP {status}")
        self.assertEqual(hits, [])

    def test_a_garbled_reply_or_unsendable_request_degrades_without_quoting_it(self) -> None:
        garbled = self.serve(lambda handler: handler.wfile.write(b"not http\r\n\r\n"))
        for url, bearer in (
            (garbled, "tok-1"),
            ("http://user:hunter2@127.0.0.1/mcp", "tok-1"),
            (self.serve(self.answer), "tok-secret\nsecond"),
        ):
            answer = sc.SubstrateClient(url, bearer).degrade("t")
            self.assertTrue(answer.degraded, url)
            assert answer.reason is not None
            self.assertIn("transport error", answer.reason)
            self.assertNotIn("hunter2", answer.reason)
            self.assertNotIn("tok-secret", answer.reason)

    def test_an_unsendable_bearer_is_rejected_at_send_time_inside_call(self) -> None:
        client = sc.SubstrateClient(self.serve(self.answer), "tok-secret\nsecond")
        with self.assertRaises(sc.SubstrateError) as caught:
            client.call("t")
        self.assertEqual(str(caught.exception), "t: transport error (ValueError)")

    def test_a_loopback_endpoint_ignores_environment_proxies(self) -> None:
        url = self.serve(self.answer)
        with mock.patch.dict(os.environ, {"http_proxy": "http://127.0.0.1:1", "no_proxy": "", "NO_PROXY": ""}):
            self.assertEqual(sc.SubstrateClient(url, "tok-1").call("t"), {"ok": True})

    def test_plaintext_http_is_allowed_for_loopback_hosts_only(self) -> None:
        for url in (
            "http://localhost:7410/mcp",
            "http://127.0.0.1/mcp",
            "http://[::1]:7410/mcp",
            "https://substrate.example/mcp",
        ):
            self.assertTrue(sc.SubstrateClient(url, "t").configured, url)
        for url in (
            "http://substrate.example/mcp",
            "http://10.0.0.5/mcp",
            "http://127.0.0.1.example/mcp",
            "http://localhost./mcp",
            "http://127.1/mcp",
        ):
            self.assertFalse(sc.SubstrateClient(url, "t").configured, url)


class BearerTests(unittest.TestCase):
    def test_order_is_named_then_direct_then_file_then_surface_file(self) -> None:
        self.assertEqual(sc.resolve_bearer({"SUBSTRATE_TOKEN_OMP": "a", "SUBSTRATE_TOKEN": "b"}), "a")
        self.assertEqual(sc.resolve_bearer({"SUBSTRATE_TOKEN": "b"}), "b")
        self.assertEqual(
            sc.resolve_bearer({"SUBSTRATE_TOKEN_FILE": "/f"}, lambda path: "c" if path == "/f" else None), "c"
        )
        self.assertEqual(
            sc.resolve_bearer(
                {"SUBSTRATE_SURFACE": "muse", "SUBSTRATE_TOKENS_DIR": "/d"},
                lambda path: "d" if path == "/d/muse" else None,
            ),
            "d",
        )
        self.assertIsNone(sc.resolve_bearer({}, lambda _path: None))

    def test_from_env_uses_the_default_url_and_the_bearer(self) -> None:
        client = sc.SubstrateClient.from_env({"SUBSTRATE_TOKEN": "t"})
        self.assertEqual(client.url, sc.DEFAULT_URL)
        self.assertTrue(client.configured)


if __name__ == "__main__":
    unittest.main()
