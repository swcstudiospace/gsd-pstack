"""Stdlib unittest suite for the Core to Substrate client (Substrate 40 Phase 6 joint items).

Covers omp-plugin/scripts/substrate_client.py: the wire (plain and SSE replies), the failure modes (HTTP, transport, tool error, wrong id), the degrade
contract (a Substrate outage never raises into a loop) and bearer resolution. No socket is opened: the opener is injected.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "omp-plugin" / "scripts" / "substrate_client.py"


def _load():
    spec = importlib.util.spec_from_file_location("substrate_client_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


sc = _load()


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def _opener(content, *, is_error=False, sse=False, rpc_id=1, seen=None):
    message = {"jsonrpc": "2.0", "id": rpc_id, "result": {"content": [{"type": "text", "text": json.dumps(content)}], "isError": is_error}}
    raw = (f"event: message\ndata: {json.dumps(message)}\n\n" if sse else json.dumps(message)).encode()

    def opener(request, timeout):
        if seen is not None:
            seen.update(auth=request.get_header("Authorization"), body=json.loads(request.data), timeout=timeout)
        return _Response(raw)

    return opener


class CallTests(unittest.TestCase):
    def test_a_tool_call_is_one_json_rpc_post_with_the_bearer(self):
        seen = {}
        client = sc.SubstrateClient("http://s.invalid/mcp", "tok-1", opener=_opener({"ok": True}, seen=seen))
        self.assertEqual(client.call("loop_health", {"graph_id": "g"}), {"ok": True})
        self.assertEqual(seen["auth"], "Bearer tok-1")
        self.assertEqual(seen["body"]["params"], {"name": "loop_health", "arguments": {"graph_id": "g"}})

    def test_sse_framed_and_non_json_replies_are_read(self):
        self.assertEqual(sc.SubstrateClient("http://s/mcp", "t", opener=_opener({"a": 1}, sse=True)).call("t"), {"a": 1})

    def test_a_tool_error_raises_with_the_tools_own_payload(self):
        client = sc.SubstrateClient("http://s/mcp", "t", opener=_opener({"ok": False, "error": "loop-health.disabled"}, is_error=True))
        with self.assertRaises(sc.SubstrateError) as caught:
            client.call("loop_health")
        self.assertEqual(caught.exception.payload["error"], "loop-health.disabled")

    def test_an_unconfigured_client_never_calls(self):
        for client in (sc.SubstrateClient("", "t"), sc.SubstrateClient("http://s/mcp", None), sc.SubstrateClient("file:///etc/passwd", "t")):
            self.assertFalse(client.configured)
            with self.assertRaises(sc.SubstrateError):
                client.call("t")


class DegradeTests(unittest.TestCase):
    def test_a_real_answer_is_ok(self):
        self.assertEqual(sc.SubstrateClient("http://s/mcp", "t", opener=_opener({"v": 2})).degrade("t"), sc.Answer(True, {"v": 2}, False, None))

    def test_a_tool_that_is_off_degrades_with_its_code_and_never_raises(self):
        answer = sc.SubstrateClient("http://s/mcp", "t", opener=_opener({"ok": False, "error": "loop-health.disabled"}, is_error=True)).degrade("t")
        self.assertEqual((answer.ok, answer.degraded, answer.reason), (False, True, "loop-health.disabled"))

    def test_transport_and_http_failures_degrade_without_leaking_the_bearer_or_the_url_userinfo(self):
        def refused(_request, _timeout):
            raise urllib.error.URLError("refused http://user:hunter2@s")

        answer = sc.SubstrateClient("http://s/mcp", "tok-secret", opener=refused).degrade("t")
        self.assertTrue(answer.degraded)
        self.assertNotIn("tok-secret", str(answer.reason))
        self.assertNotIn("hunter2", str(answer.reason))

        def http_500(_request, _timeout):
            raise urllib.error.HTTPError("http://s", 500, "boom", {}, None)

        self.assertEqual(sc.SubstrateClient("http://s/mcp", "t", opener=http_500).degrade("t").reason, "t: HTTP 500")

    def test_a_reply_for_another_request_is_no_reply(self):
        self.assertTrue(sc.SubstrateClient("http://s/mcp", "t", opener=_opener({"a": 1}, rpc_id=99)).degrade("t").degraded)

    def test_not_configured_says_so(self):
        self.assertEqual(sc.SubstrateClient("", None).degrade("t").reason, "substrate-not-configured")


class BearerTests(unittest.TestCase):
    def test_order_is_named_then_direct_then_file_then_surface_file(self):
        self.assertEqual(sc.resolve_bearer({"SUBSTRATE_TOKEN_OMP": "a", "SUBSTRATE_TOKEN": "b"}), "a")
        self.assertEqual(sc.resolve_bearer({"SUBSTRATE_TOKEN": "b"}), "b")
        self.assertEqual(sc.resolve_bearer({"SUBSTRATE_TOKEN_FILE": "/f"}, lambda path: "c" if path == "/f" else None), "c")
        self.assertEqual(sc.resolve_bearer({"SUBSTRATE_SURFACE": "muse", "SUBSTRATE_TOKENS_DIR": "/d"}, lambda path: "d" if path == "/d/muse" else None), "d")
        self.assertIsNone(sc.resolve_bearer({}, lambda _path: None))

    def test_from_env_uses_the_default_url_and_the_bearer(self):
        client = sc.SubstrateClient.from_env({"SUBSTRATE_TOKEN": "t"})
        self.assertEqual(client.url, sc.DEFAULT_URL)
        self.assertTrue(client.configured)


if __name__ == "__main__":
    unittest.main()
