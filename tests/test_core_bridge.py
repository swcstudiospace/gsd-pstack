"""Phase 42 lane B1: auth, `tools`, `route` and validation for the Core bridge."""

import importlib.util
import json
import os
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any, ClassVar
from unittest import mock

from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application

from core_app.app import make_app
from core_app.config import Config

REPO_ROOT = Path(__file__).resolve().parents[1]
TOKEN = "t0k3n-for-tests"
BRIDGE = ("tools", "route", "runs", "run-tree", "events", "trace")
ENV_KEYS = ("CORE_API_TOKEN", "CORE_CHECKPOINT_TOKEN", "CORE_AUTH_TOKEN")


def _load_runner() -> ModuleType:
    path = REPO_ROOT / "omp-plugin" / "scripts" / "runner.py"
    spec = importlib.util.spec_from_file_location("test_bridge_runner", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Base(AsyncHTTPTestCase):
    root: str  # repo root handed to make_app; set by subclasses

    def setUp(self) -> None:
        env = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
        env["CORE_API_TOKEN"] = TOKEN
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()

    def get_app(self) -> Application:
        return make_app(Config(host="127.0.0.1", port=0, repo_root=Path(self.root)))

    def call(self, name: str, args: Mapping[str, object] | None = None, headers: dict[str, str] | str | None="default") -> tuple[int, dict[str, Any]]:
        if isinstance(headers, str):
            headers = {"Authorization": "Bearer " + TOKEN}
        body = json.dumps({"subcommand": name, "args": {} if args is None else args})
        resp = self.fetch(
            "/dispatch",
            method="POST",
            body=body,
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        return resp.code, json.loads(resp.body)


class BridgeTests(_Base):
    _tmp: ClassVar[tempfile.TemporaryDirectory[str]]
    runner: ClassVar[ModuleType]
    registry: ClassVar[dict[str, Any]]

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = cls._tmp.name
        os.symlink(REPO_ROOT / "omp-plugin", Path(cls.root) / "omp-plugin")
        cls.runner = _load_runner()
        cls.registry = cls.runner.tool_registry.load_registry(
            cls.runner.tool_registry.default_registry_path(REPO_ROOT)
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()
        super().tearDownClass()

    # (1) auth ---------------------------------------------------------
    def test_requires_bearer_token(self) -> None:
        bad: tuple[dict[str, str], ...] = (
            {},
            {"Authorization": "Bearer wrong"},
            {"Authorization": "Basic " + TOKEN},
            {"Authorization": TOKEN},
        )
        for name in BRIDGE:
            for headers in bad:
                code, body = self.call(name, {}, headers)
                self.assertEqual(code, 401, (name, headers, body))

    def test_fails_closed_without_configured_token(self) -> None:
        for key in ENV_KEYS:
            os.environ.pop(key, None)
        for name in BRIDGE:
            code, _ = self.call(name, {})
            self.assertEqual(code, 401, name)

    def test_help_and_version_stay_open(self) -> None:
        code, body = self.call("version", {}, None)
        self.assertEqual(code, 200)
        code, body = self.call("help", {}, None)
        self.assertEqual(code, 200)
        listed = body["result"]["subcommands"]
        for name in BRIDGE:
            self.assertIn(name, listed)

    # (2) tools --------------------------------------------------------
    def test_tools_lists_registry(self) -> None:
        code, body = self.call("tools")
        self.assertEqual(code, 200)
        self.assertEqual(body["subcommand"], "tools")
        result = body["result"]
        rows = result["tools"]
        self.assertEqual(result["count"], len(self.registry["tools"]))
        self.assertEqual(len(rows), len(self.registry["tools"]))
        names = [r["name"] for r in rows]
        self.assertEqual(names, sorted(names))
        for row in rows:
            for key in ("name", "suite_entry", "kind", "coverage", "workflow", "playbooks"):
                self.assertIn(key, row)
            self.assertIsInstance(row["playbooks"], int)

    def test_tools_kind_filter(self) -> None:
        kinds = {t.get("kind") for t in self.registry["tools"]}
        self.assertTrue(kinds)
        for kind in kinds & {"gsd", "swarm", "task"}:
            code, body = self.call("tools", {"kind": kind})
            self.assertEqual(code, 200)
            rows = body["result"]["tools"]
            expected = [t for t in self.registry["tools"] if t.get("kind") == kind]
            self.assertEqual(len(rows), len(expected))
            self.assertEqual({r["kind"] for r in rows}, {kind})

    def test_tools_invalid_kind(self) -> None:
        for kind in ("bogus", 7, ["gsd"]):
            code, body = self.call("tools", {"kind": kind})
            self.assertEqual(code, 400, kind)
            self.assertEqual(body["error"], "invalid_request")

    # (3) route --------------------------------------------------------
    def _expected(self, prompt: str, tool: str | None = None) -> dict[str, Any]:
        selected: dict[str, Any] = self.runner.select_tool(self.registry, prompt, tool)
        return selected

    def test_route_matches_runner(self) -> None:
        prompts = (
            "CI failed on my pull request, fix the failing checks and ship it",
            "refactor the dispatch module to remove duplicated code",
            "tell me something interesting about the weather today",
        )
        for prompt in prompts:
            try:
                expected = self._expected(prompt)
            except self.runner.RunnerError:
                code, body = self.call("route", {"prompt": prompt})
                self.assertEqual(code, 400, prompt)
                continue
            code, body = self.call("route", {"prompt": prompt})
            self.assertEqual(code, 200, (prompt, body))
            selection = body["result"]["selection"]
            self.assertEqual(selection["tool"], expected["tool"], prompt)
            self.assertEqual(selection["mode"], expected["mode"], prompt)
            self.assertIsInstance(body["result"]["warnings"], list)
        self.assertFalse((Path(self.root) / ".gsd").exists())

    def test_route_explicit_tool(self) -> None:
        code, body = self.call("route", {"prompt": "anything at all", "tool": "refactor"})
        self.assertEqual(code, 200, body)
        selection = body["result"]["selection"]
        self.assertEqual(selection["tool"], "refactor")
        self.assertEqual(selection["mode"], "explicit")
        code, body = self.call("route", {"prompt": "anything", "tool": "no-such-tool"})
        self.assertEqual(code, 400)
        self.assertEqual(body["error"], "invalid_request")

    def test_route_near_miss_first_token(self) -> None:
        prompt = "ci_ship something"
        code, body = self.call("route", {"prompt": prompt, "strict_first_token": True})
        self.assertEqual(code, 400, body)
        self.assertEqual(body["error"], "invalid_request")
        code, body = self.call("route", {"prompt": prompt})
        self.assertEqual(code, 200, body)
        self.assertTrue(body["result"]["warnings"])
        self.assertTrue(all(isinstance(w, str) and w for w in body["result"]["warnings"]))
        self.assertFalse((Path(self.root) / ".gsd").exists())

    def test_route_exact_first_token_has_no_warnings(self) -> None:
        for strict in (False, True):
            code, body = self.call(
                "route", {"prompt": "ci-ship something", "strict_first_token": strict}
            )
            self.assertEqual(code, 200, body)
            self.assertEqual(body["result"]["warnings"], [])
            self.assertEqual(body["result"]["selection"]["tool"], "ci-ship")

    # (4) validation ---------------------------------------------------
    def test_route_validation(self) -> None:
        cases: tuple[dict[str, object], ...] = (
            {},
            {"prompt": ""},
            {"prompt": 42},
            {"prompt": ["x"]},
            {"prompt": "x" * 8001},
            {"prompt": "ok", "tool": 5},
            {"prompt": "ok", "strict_first_token": "yes"},
        )
        for args in cases:
            code, body = self.call("route", args)
            self.assertEqual(code, 400, args)
            self.assertEqual(body["error"], "invalid_request", args)
        code, _ = self.call("route", {"prompt": "x" * 8000, "tool": "refactor"})
        self.assertEqual(code, 200)

    # (6) unknown ------------------------------------------------------
    def test_unknown_subcommand(self) -> None:
        code, body = self.call("nope-not-real")
        self.assertEqual(code, 404)
        self.assertEqual(body["error"], "unknown_subcommand")


class BridgeUnavailableTests(_Base):
    _tmp: ClassVar[tempfile.TemporaryDirectory[str]]

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = cls._tmp.name

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()
        super().tearDownClass()

    def test_empty_root_is_503(self) -> None:
        resp = self.fetch(
            "/dispatch",
            method="POST",
            body=json.dumps({"subcommand": "tools", "args": {}}),
            headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"},
        )
        self.assertEqual(resp.code, 503)
        self.assertEqual(json.loads(resp.body)["error"], "bridge_unavailable")
        self.assertNotIn("Traceback", resp.body.decode())


if __name__ == "__main__":
    unittest.main()
