"""Phase 43 lane U4: the Core `/ui` shell is served safely and the bridge stays gated."""

import builtins
import json
import os
import pathlib
import unittest
from collections.abc import Callable
from html.parser import HTMLParser
from typing import Any
from unittest import mock

from tornado.httpclient import HTTPResponse
from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application

from core_app import ui
from core_app.app import make_app
from core_app.config import Config

TOKEN = "t0k3n-for-tests"
ENV_KEYS = ("CORE_API_TOKEN", "CORE_CHECKPOINT_TOKEN", "CORE_AUTH_TOKEN")
ASSETS = (
    ("/ui", "text/html; charset=utf-8"),
    ("/ui/", "text/html; charset=utf-8"),
    ("/ui/app.js", "application/javascript; charset=utf-8"),
    ("/ui/app.css", "text/css; charset=utf-8"),
)
FIXED_HEADERS = {
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "cache-control": "no-store",
    "cross-origin-resource-policy": "same-origin",
}


def parse_csp(value: str) -> dict[str, list[str]]:
    out = {}
    for part in value.split(";"):
        words = part.split()
        if words:
            out[words[0]] = words[1:]
    return out


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str]]] = []  # (tag, attrs dict)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, {k: (v or "") for k, v in attrs}))

    handle_startendtag = handle_starttag


class _Base(AsyncHTTPTestCase):
    def setUp(self) -> None:
        env = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
        env["CORE_API_TOKEN"] = TOKEN
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()

    def get_app(self) -> Application:
        return make_app(Config(host="127.0.0.1", port=0))


class UiServingTests(_Base):
    def test_assets_content_type_and_security_headers(self) -> None:
        for path, ctype in ASSETS:
            resp = self.fetch(path)
            self.assertEqual(resp.code, 200, path)
            self.assertEqual(resp.headers["Content-Type"], ctype, path)
            for name, value in FIXED_HEADERS.items():
                self.assertEqual(resp.headers.get(name), value, (path, name))
            csp = parse_csp(resp.headers["Content-Security-Policy"])
            self.assertEqual(csp["default-src"], ["'none'"], path)
            self.assertEqual(csp["script-src"], ["'self'"], path)
            self.assertEqual(csp["style-src"], ["'self'"], path)
            self.assertEqual(csp["frame-ancestors"], ["'none'"], path)
            for sources in csp.values():
                for src in sources:
                    self.assertNotIn(src, ("'unsafe-inline'", "'unsafe-eval'", "*"), path)

    def test_index_structure(self) -> None:
        page = _Page()
        page.feed(self.fetch("/ui").body.decode("utf-8"))
        by_id = {a["id"]: (t, a) for t, a in page.tags if "id" in a}
        for tag, attrs in page.tags:
            self.assertNotEqual(tag, "style")
            if tag == "script":
                self.assertIn("src", attrs)
            for key, value in attrs.items():
                self.assertFalse(key.startswith("on"), (tag, key))
                if key in ("src", "href"):
                    self.assertTrue(value.startswith("/ui/"), (tag, key, value))
        for name in ("connect", "run", "status-filter", "search", "refresh",
                     "status", "summary", "tree", "detail"):
            self.assertIn(name, by_id, name)
        self.assertEqual(by_id["tree"][1].get("role"), "tree")
        self.assertEqual(by_id["status"][1].get("role"), "status")
        tokens = [a for t, a in page.tags if t == "input" and a.get("id") == "token"]
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0].get("type"), "password")
        self.assertEqual(tokens[0].get("autocomplete"), "off")

    def test_public_and_carries_no_token(self) -> None:
        for path, _ in ASSETS:
            resp = self.fetch(path)  # no Authorization header
            self.assertEqual(resp.code, 200, path)
            self.assertNotIn(TOKEN, resp.body.decode("utf-8"), path)

    def test_other_paths_404_and_non_get_405(self) -> None:
        for path in ("/ui/other.js", "/ui/..%2F..%2Fpyproject.toml",
                     "/ui/app.js/extra", "/ui/%2e%2e/x"):
            resp = self.fetch(path)
            self.assertEqual(resp.code, 404, path)
            text = resp.body.decode("utf-8", "replace")
            self.assertNotIn("[project]", text, path)
            self.assertNotIn("setuptools", text, path)
        for path in ("/ui", "/ui/app.js"):
            resp = self.fetch(path, method="POST", body="")
            self.assertEqual(resp.code, 405, path)

    def test_dispatch_auth_unchanged(self) -> None:
        def call(name: str, headers: dict[str, str] | None = None) -> HTTPResponse:
            return self.fetch(
                "/dispatch",
                method="POST",
                body=json.dumps({"subcommand": name, "args": {}}),
                headers={"Content-Type": "application/json", **(headers or {})},
            )

        self.assertEqual(call("runs").code, 401)
        self.assertEqual(call("help").code, 200)


class UiMissingAssetTests(_Base):
    """The static files are absent: the shell answers a JSON 503, never a traceback."""

    @staticmethod
    def _blocked(path: object) -> bool:
        return "/static/" in str(path).replace(os.sep, "/")

    def setUp(self) -> None:
        blocked = self._blocked
        real_open = builtins.open

        def guard(orig: Callable[..., Any]) -> Callable[..., Any]:
            def wrapper(target: object, *args: Any, **kwargs: Any) -> Any:
                if blocked(target):
                    raise FileNotFoundError(str(target))
                return orig(target, *args, **kwargs)
            return wrapper

        def guard_path(orig: Callable[..., Any]) -> Callable[..., Any]:
            def wrapper(self: object, *args: Any, **kwargs: Any) -> Any:
                if blocked(self):
                    raise FileNotFoundError(str(self))
                return orig(self, *args, **kwargs)
            return wrapper

        targets: tuple[
            tuple[object, str, Callable[..., Any], Callable[[Callable[..., Any]], Callable[..., Any]]], ...
        ] = (
            (builtins, "open", real_open, guard),
            (pathlib.Path, "open", pathlib.Path.open, guard_path),
            (pathlib.Path, "read_bytes", pathlib.Path.read_bytes, guard_path),
            (pathlib.Path, "read_text", pathlib.Path.read_text, guard_path),
        )
        for target, name, orig, wrap in targets:
            patcher = mock.patch.object(target, name, wrap(orig))
            patcher.start()
            self.addCleanup(patcher.stop)
        cache = mock.patch.dict(ui._cache, clear=True)  # assets are read once and cached
        cache.start()
        self.addCleanup(cache.stop)
        super().setUp()

    def test_missing_asset_is_json_503(self) -> None:
        for path, _ in ASSETS:
            resp = self.fetch(path)
            self.assertEqual(resp.code, 503, path)
            self.assertIn("application/json", resp.headers["Content-Type"], path)
            self.assertEqual(json.loads(resp.body)["error"], "ui_asset_missing", path)
            self.assertNotIn("Traceback", resp.body.decode("utf-8", "replace"), path)


if __name__ == "__main__":
    unittest.main()
