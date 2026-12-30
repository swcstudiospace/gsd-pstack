#!/usr/bin/env python3
"""Substrate client for Core (Substrate 40 Phase 6 joint items, stdlib only).

Core runs the loops; the Substrate stores what they produce and serves the read models. Until now the two met only through the host-routed memory
fabric outbox. The Phase 6 consumers (loop health, budgets, replay, provenance, precedent, ...) need to ask the Substrate a question at a decision
point, so this module is the one place that speaks to it: a stateless MCP-over-HTTP client (one JSON-RPC POST per tool call, the same wire the
Substrate's own dispatcher uses) built on ``urllib`` because Core's only pinned dependency is Tornado.

Data shape (named first)
------------------------
``SubstrateClient.call(tool, arguments) -> reply``: ``reply`` is the tool's JSON object (or its text when it is not JSON). Any failure -- transport,
HTTP status, JSON-RPC error, a tool result flagged ``isError`` -- raises ``SubstrateError``; its ``.payload`` carries the tool's own error object
when it sent one (``{"ok": false, "error": "...", "problem": "..."}``), so a caller can tell *disabled* from *unavailable* from *refused*.

``degrade(tool, arguments)`` is the consumer-side contract: Core never lets a Substrate outage stop a loop. It returns ``Answer(ok, reply,
degraded, reason)``: ``degraded`` is true when the Substrate could not answer (not configured, unreachable, tool off, refused) and ``reason``
says why; ``ok`` is true only for a real answer. A consumer treats a degraded answer as "no opinion" and says so in its evidence; it never invents one.

Configuration (all optional; no URL and no token means the client is *unconfigured* and every call degrades)
-------------------------------------------------------------------------------------------------------------
``SUBSTRATE_MCP_URL``      the ``/mcp`` endpoint (default ``http://127.0.0.1:7410/mcp``); ``https`` unless the host is loopback
``SUBSTRATE_SURFACE``      the surface Core calls as (default ``omp``; the token must belong to it)
``SUBSTRATE_TOKEN``, ``SUBSTRATE_TOKEN_<SURFACE>``, ``SUBSTRATE_TOKEN_FILE``, ``SUBSTRATE_TOKENS_DIR/<surface>``   bearer, first found wins
The bearer is never logged, echoed in an error, or written anywhere. It goes only to the configured endpoint: redirects are refused (they would
carry it to another host) and a loopback endpoint is reached directly, never through an environment proxy.

Usage:
    substrate_client.py call TOOL [--args JSON]     one tool call, prints the reply as JSON (exit 0 answered, 1 degraded/failed, 2 usage)
    substrate_client.py --self-test
"""

from __future__ import annotations

import argparse
import http.client
import ipaddress
import itertools
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, cast

DEFAULT_URL = "http://127.0.0.1:7410/mcp"
DEFAULT_SURFACE = "omp"
DEFAULT_TOKENS_DIR = "/etc/substrate/tokens"
ACCEPT = "application/json, text/event-stream"
DEFAULT_TIMEOUT_S = 15.0
MAX_BODY_BYTES = 4 * 1024 * 1024


class SubstrateError(RuntimeError):
    """A call failed. ``payload`` is the tool's own error object when it sent one, else None."""

    def __init__(self, message: str, payload: Any = None) -> None:
        super().__init__(message)
        self.payload = payload


@dataclass(frozen=True)
class Answer:
    """What a consumer gets back: a real reply, or a degraded one that says why it is not."""

    ok: bool
    reply: Any
    degraded: bool
    reason: str | None


def resolve_bearer(
    environ: dict[str, str] | None = None, read: Callable[[str], str | None] | None = None
) -> str | None:
    """The bearer for ``SUBSTRATE_SURFACE``: ``SUBSTRATE_TOKEN_<SURFACE>``, ``SUBSTRATE_TOKEN``, ``SUBSTRATE_TOKEN_FILE``, then the per-surface file in the tokens directory."""
    env = environ if environ is not None else dict(os.environ)

    def first_line(path: str) -> str | None:
        try:
            with open(path, encoding="utf-8") as handle:
                line = handle.readline().strip()
        except OSError:
            return None
        return line or None

    reader = read or first_line
    surface = (env.get("SUBSTRATE_SURFACE") or DEFAULT_SURFACE).strip() or DEFAULT_SURFACE
    named = (env.get("SUBSTRATE_TOKEN_" + surface.upper().replace("-", "_")) or "").strip()
    if named:
        return named
    direct = (env.get("SUBSTRATE_TOKEN") or "").strip()
    if direct:
        return direct
    token_file = (env.get("SUBSTRATE_TOKEN_FILE") or "").strip()
    if token_file:
        via_file = reader(token_file)
        if via_file:
            return via_file
    tokens_dir = (env.get("SUBSTRATE_TOKENS_DIR") or "").strip() or DEFAULT_TOKENS_DIR
    return reader(f"{tokens_dir}/{surface}")


def _sse_messages(text: str) -> list[Any]:
    """JSON payloads of every SSE event; multi-line ``data:`` fields are joined per the SSE spec."""
    messages: list[Any] = []
    lines: list[str] = []

    def flush() -> None:
        if lines:
            payload = "\n".join(lines)
            lines.clear()
            try:
                messages.append(json.loads(payload))
            except ValueError:
                raise SubstrateError("unparseable SSE data") from None

    for line in text.splitlines():
        if line == "":
            flush()
        elif line.startswith("data:"):
            value = line[5:]
            lines.append(value[1:] if value.startswith(" ") else value)
    flush()
    return messages


Opener = Callable[[urllib.request.Request, float], Any]


def _is_loopback(host: str) -> bool:
    # Fail closed: only `localhost` and IP literals `ipaddress` parses. Resolver-dependent spellings (`localhost.`, `127.1`) need https.
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class _RefuseRedirects(urllib.request.HTTPRedirectHandler):
    """urllib copies ``Authorization`` to wherever a redirect points; declining turns the 3xx into an ``HTTPError``."""

    def redirect_request(
        self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> None:
        return None


def _urlopen(request: urllib.request.Request, timeout: float) -> Any:
    handlers: list[urllib.request.BaseHandler] = [_RefuseRedirects()]
    if _is_loopback(urllib.parse.urlsplit(request.full_url).hostname or ""):
        handlers.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers).open(request, timeout=timeout)  # noqa: S310 - operator configuration, scheme-checked by `configured`


class SubstrateClient:
    """One Substrate endpoint. ``opener`` is injectable so tests never open a socket."""

    def __init__(
        self,
        url: str | None = None,
        bearer: str | None = None,
        *,
        timeout: float = DEFAULT_TIMEOUT_S,
        opener: Opener | None = None,
    ) -> None:
        self.url = (url or "").strip()
        self._bearer = (bearer or "").strip() or None
        self.timeout = timeout
        self._opener = opener or _urlopen
        self._ids = itertools.count(1)

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None, opener: Opener | None = None) -> "SubstrateClient":
        env = environ if environ is not None else dict(os.environ)
        url = (env.get("SUBSTRATE_MCP_URL") or "").strip() or DEFAULT_URL
        return cls(url, resolve_bearer(env), opener=opener)

    @property
    def configured(self) -> bool:
        """An https URL (http for a loopback host only) and a bearer. Without a bearer the server refuses anonymous calls, so the client does not try."""
        if self._bearer is None:
            return False
        try:
            parts = urllib.parse.urlsplit(self.url)
            host = parts.hostname
        except ValueError:
            return False
        if not host:
            return False
        return parts.scheme == "https" or (parts.scheme == "http" and _is_loopback(host))

    def call(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        if not self.configured:
            raise SubstrateError(
                f"{tool}: the Substrate client is not configured (SUBSTRATE_MCP_URL, https unless loopback, and a bearer)"
            )
        rpc_id = next(self._ids)
        body = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "method": "tools/call",
                "params": {"name": tool, "arguments": arguments or {}},
            }
        ).encode("utf-8")
        # Request() only stores the headers; http.client validates them when the opener sends, inside the try below.
        request = urllib.request.Request(
            self.url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json", "Accept": ACCEPT, "Authorization": f"Bearer {self._bearer}"},
        )
        try:
            with self._opener(request, self.timeout) as response:
                text = response.read(MAX_BODY_BYTES + 1).decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            raise SubstrateError(f"{tool}: HTTP {exc.code}") from None
        except (OSError, http.client.HTTPException, ValueError) as exc:
            # HTTPException: a garbled status line or cut-off chunk. ValueError: a URL or bearer http.client will not send, quoting it.
            # The reason names the class only: a connection error can quote the URL, and the URL is not a secret but the bearer must never ride along.
            raise SubstrateError(f"{tool}: transport error ({type(exc).__name__})") from None
        if len(text) > MAX_BODY_BYTES:
            raise SubstrateError(f"{tool}: reply is larger than {MAX_BODY_BYTES} bytes")
        if text.lstrip().startswith("{"):
            try:
                messages = [json.loads(text)]
            except ValueError:
                raise SubstrateError(f"{tool}: unparseable JSON body") from None
        else:
            messages = _sse_messages(text)
        reply = next((m for m in messages if isinstance(m, dict) and m.get("id") == rpc_id), None)
        if reply is None:
            raise SubstrateError(f"{tool}: no JSON-RPC reply with id {rpc_id}")
        if "error" in reply:
            err = reply["error"] or {}
            raise SubstrateError(f"{tool}: JSON-RPC error {err.get('code')}: {str(err.get('message'))[:200]}")
        result = reply.get("result") or {}
        content = result.get("content") or []
        first = content[0].get("text", "") if content and isinstance(content[0], dict) else ""
        parsed: Any
        try:
            parsed = json.loads(first)
        except (TypeError, ValueError):
            parsed = first
        if result.get("isError"):
            message = parsed.get("error") if isinstance(parsed, dict) else str(parsed)[:200]
            raise SubstrateError(f"{tool}: tool error: {message}", parsed if isinstance(parsed, dict) else None)
        return parsed

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Answer:
        """``call`` that never raises: the consumer-side contract (a Substrate outage never stops a loop)."""
        if not self.configured:
            return Answer(False, None, True, "substrate-not-configured")
        try:
            return Answer(True, self.call(tool, arguments), False, None)
        except SubstrateError as exc:
            payload = exc.payload if isinstance(exc.payload, dict) else {}
            code = payload.get("error")
            return Answer(False, payload or None, True, str(code) if isinstance(code, str) and code else str(exc)[:200])


def _self_test() -> int:
    """Exercises the wire, the failure modes and the degrade contract with an injected opener; no socket is opened."""
    import io

    failures: list[str] = []

    def check(name: str, condition: bool) -> None:
        if not condition:
            failures.append(name)

    class Response(io.BytesIO):
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *_: Any) -> None:
            self.close()

    def reply_with(content: Any, is_error: bool = False, rpc_id: int = 1, sse: bool = False) -> Opener:
        message = {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {"content": [{"type": "text", "text": json.dumps(content)}], "isError": is_error},
        }
        raw = (f"event: message\ndata: {json.dumps(message)}\n\n" if sse else json.dumps(message)).encode("utf-8")
        return lambda _request, _timeout: Response(raw)

    seen: dict[str, Any] = {}

    def recording(request: urllib.request.Request, timeout: float) -> Any:
        seen["auth"] = request.get_header("Authorization")
        seen["body"] = json.loads(cast(bytes, request.data or b"{}"))
        seen["timeout"] = timeout
        return reply_with({"ok": True, "n": 1})(request, timeout)

    client = SubstrateClient("https://substrate.invalid/mcp", "tok-123", opener=recording)
    check("plain reply parsed", client.call("loop_health", {"graph_id": "g"}) == {"ok": True, "n": 1})
    check(
        "bearer and method sent",
        seen["auth"] == "Bearer tok-123"
        and seen["body"]["method"] == "tools/call"
        and seen["body"]["params"] == {"name": "loop_health", "arguments": {"graph_id": "g"}},
    )
    check(
        "sse reply parsed",
        SubstrateClient("https://x/mcp", "t", opener=reply_with({"a": 1}, sse=True)).call("t") == {"a": 1},
    )
    check(
        "not configured degrades",
        SubstrateClient("", None).degrade("t") == Answer(False, None, True, "substrate-not-configured"),
    )
    check("no bearer is not configured", not SubstrateClient("https://x/mcp", None).configured)
    check("non-http url is not configured", not SubstrateClient("file:///etc/passwd", "t").configured)
    check(
        "plaintext is loopback only",
        not SubstrateClient("http://x/mcp", "t").configured and SubstrateClient(DEFAULT_URL, "t").configured,
    )
    tool_error = SubstrateClient(
        "https://x/mcp",
        "t",
        opener=reply_with({"ok": False, "error": "loop-health.disabled", "problem": "off"}, is_error=True),
    )
    try:
        tool_error.call("loop_health")
        check("tool error raises", False)
    except SubstrateError as exc:
        check(
            "tool error carries its payload",
            isinstance(exc.payload, dict) and exc.payload.get("error") == "loop-health.disabled",
        )
    degraded = SubstrateClient(
        "https://x/mcp",
        "t",
        opener=reply_with({"ok": False, "error": "loop-health.disabled", "problem": "off"}, is_error=True),
    ).degrade("loop_health")
    check(
        "tool off degrades with its code",
        degraded.degraded and not degraded.ok and degraded.reason == "loop-health.disabled",
    )
    check(
        "real answer is ok",
        SubstrateClient("https://x/mcp", "t", opener=reply_with({"v": 2})).degrade("t")
        == Answer(True, {"v": 2}, False, None),
    )

    def http_500(_request: Any, _timeout: float) -> Any:
        raise urllib.error.HTTPError("http://x", 500, "boom", {}, None)  # type: ignore[arg-type]

    def refused(_request: Any, _timeout: float) -> Any:
        raise urllib.error.URLError("connection refused to http://user:secret@x")

    check(
        "http error degrades",
        SubstrateClient("https://x/mcp", "t", opener=http_500).degrade("t").reason == "t: HTTP 500",
    )
    transport = SubstrateClient("https://x/mcp", "tok-secret", opener=refused).degrade("t")
    check(
        "transport error degrades without leaking",
        transport.degraded and "secret" not in str(transport.reason) and "tok-secret" not in str(transport.reason),
    )
    check(
        "wrong rpc id is no reply",
        SubstrateClient("https://x/mcp", "t", opener=reply_with({"a": 1}, rpc_id=99)).degrade("t").degraded,
    )
    check(
        "bearer: named, then direct, then file",
        resolve_bearer({"SUBSTRATE_TOKEN_OMP": "a", "SUBSTRATE_TOKEN": "b"}) == "a"
        and resolve_bearer({"SUBSTRATE_TOKEN": "b"}) == "b"
        and resolve_bearer({"SUBSTRATE_TOKEN_FILE": "/f"}, lambda path: "c" if path == "/f" else None) == "c",
    )
    check(
        "bearer: per-surface file",
        resolve_bearer(
            {"SUBSTRATE_SURFACE": "muse", "SUBSTRATE_TOKENS_DIR": "/d"}, lambda path: "d" if path == "/d/muse" else None
        )
        == "d",
    )
    check("bearer: nothing", resolve_bearer({}, lambda _path: None) is None)
    for name in failures:
        print(f"FAIL {name}", file=sys.stderr)
    print("substrate_client self-test: " + ("OK" if not failures else f"{len(failures)} FAILED"))
    return 0 if not failures else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Substrate client for Core")
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    call = sub.add_parser("call", help="one tool call")
    call.add_argument("tool")
    call.add_argument("--args", default="{}", help="the tool arguments as a JSON object")
    options = parser.parse_args(argv)
    if options.self_test:
        return _self_test()
    if options.command != "call":
        parser.print_usage(sys.stderr)
        return 2
    try:
        arguments = json.loads(options.args)
    except ValueError:
        print("--args is not JSON", file=sys.stderr)
        return 2
    if not isinstance(arguments, dict):
        print("--args must be a JSON object", file=sys.stderr)
        return 2
    answer = SubstrateClient.from_env().degrade(options.tool, arguments)
    print(
        json.dumps(
            {"ok": answer.ok, "degraded": answer.degraded, "reason": answer.reason, "reply": answer.reply},
            sort_keys=True,
        )
    )
    return 0 if answer.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
