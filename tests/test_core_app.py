"""Stdlib unittest suite for the Tornado "Core" app (milestone v5, phase 18).

Proves AC-APP-1..6 (``.planning/phases/16-core-v5/REQUIREMENTS.md``)
against the frozen ``core_app`` contract:

- ``core_app.__version__ == "5.0.0"``, ``__display_name__ == "Core"``
- ``core_app.config.Config.from_env()`` — fields ``host``, ``port``,
  ``app_name``, ``version``, ``shutdown_timeout_s`` sourced only from
  ``CORE_HOST``, ``CORE_PORT``, ``CORE_APP_NAME``, ``CORE_VERSION``,
  ``CORE_SHUTDOWN_TIMEOUT_S`` (defaults 127.0.0.1 / 8080 / "Core" /
  "5.0.0" / 5.0)
- ``core_app.app.make_app(config) -> tornado.web.Application``
- ``core_app.dispatch.register_subcommand(name, handler)`` with
  ``handler(args: dict) -> JSON-serializable``; ``version`` and ``help``
  pre-registered
- ``python3 -m core_app.server [--host H] [--port N]`` (flags override env)

HTTP shape: ``GET /health`` 200 healthy body; ``GET /version`` 200
``{app, version}``; ``POST /dispatch {"subcommand": str, "args": {...}}``
-> 200 ``{"subcommand": name, "result": ...}``; unknown subcommand ->
404 ``{"error": "unknown_subcommand", "subcommand": name}``;
missing/malformed -> 400 ``{"error": ...}``.

Run: python3 -m unittest discover -s tests
"""

import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable
from unittest import mock

from tornado.testing import AsyncHTTPTestCase

import core_app
from core_app.app import make_app
from core_app.config import Config
from core_app.dispatch import register_subcommand

if TYPE_CHECKING:
    from tornado.httpclient import HTTPResponse
    from tornado.web import Application

REPO_ROOT = Path(__file__).resolve().parents[1]

_REGISTERED: set[str] = set()
SPY_CALLS: list[dict[str, Any]] = []


def _register_once(name: str, handler: Callable[[dict[str, Any]], object]) -> None:
    """Register a test subcommand once per process (registry is global)."""
    if name in _REGISTERED:
        return
    register_subcommand(name, handler)
    _REGISTERED.add(name)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


class CoreAppTestCase(AsyncHTTPTestCase):
    """AsyncHTTPTestCase building the app from a patched environment."""

    env_overrides: dict[str, str] = {}

    def get_app(self) -> "Application":
        with mock.patch.dict(os.environ, self.env_overrides, clear=True):
            config = Config.from_env()
        return make_app(config)

    def fetch_json(
        self,
        method: str,
        path: str,
        payload: object = None,
        raw_body: str | bytes | None = None,
    ) -> "tuple[HTTPResponse, Any]":
        body = raw_body
        if payload is not None:
            body = json.dumps(payload)
        if isinstance(body, str):
            body = body.encode("utf-8")
        response = self.fetch(
            path,
            method=method,
            body=body,
            headers={"Content-Type": "application/json"},
            raise_error=False,
        )
        parsed = json.loads(response.body.decode("utf-8")) if response.body else None
        return response, parsed


class TestPackageExports(unittest.TestCase):
    def test_version_and_display_name_exports(self) -> None:
        self.assertEqual(core_app.__version__, "5.0.0")
        self.assertEqual(core_app.__display_name__, "Core")


class TestConfigFromEnv(unittest.TestCase):
    """AC-APP-3: configuration only via the env surface, with defaults."""

    def test_defaults_with_no_environment(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            config = Config.from_env()
        self.assertEqual(config.host, "127.0.0.1")
        self.assertEqual(config.port, 8080)
        self.assertIsInstance(config.port, int)
        self.assertEqual(config.app_name, "Core")
        self.assertEqual(config.version, "5.0.0")
        self.assertEqual(config.shutdown_timeout_s, 5.0)

    def test_environment_overrides_every_field(self) -> None:
        env = {
            "CORE_HOST": "0.0.0.0",
            "CORE_PORT": "18099",
            "CORE_APP_NAME": "CustomCore",
            "CORE_VERSION": "9.9.9-test",
            "CORE_SHUTDOWN_TIMEOUT_S": "2.5",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            config = Config.from_env()
        self.assertEqual(config.host, "0.0.0.0")
        self.assertEqual(config.port, 18099)
        self.assertIsInstance(config.port, int)
        self.assertEqual(config.app_name, "CustomCore")
        self.assertEqual(config.version, "9.9.9-test")
        self.assertEqual(config.shutdown_timeout_s, 2.5)

    def test_configured_port_is_bound_from_env(self) -> None:
        # AC-APP-3 (assert-field leg): a non-default port from the
        # environment is the value the config carries.
        with mock.patch.dict(os.environ, {"CORE_PORT": "18077"}, clear=True):
            config = Config.from_env()
        self.assertEqual(config.port, 18077)
        self.assertNotEqual(config.port, 8080)


class TestHealthAndVersion(CoreAppTestCase):
    """AC-APP-1 and AC-APP-2."""

    def test_health_200_status_ok(self) -> None:
        response, body = self.fetch_json("GET", "/health")
        self.assertEqual(response.code, 200)
        self.assertIsInstance(body, dict)
        self.assertEqual(body.get("status"), "ok")

    def test_version_200_app_core_version_str(self) -> None:
        response, body = self.fetch_json("GET", "/version")
        self.assertEqual(response.code, 200)
        self.assertIsInstance(body, dict)
        self.assertEqual(body.get("app"), "Core")
        self.assertIsInstance(body.get("version"), str)
        self.assertTrue(body["version"])
        self.assertEqual(body["version"], core_app.__version__)


class TestConfigReflectsInApp(CoreAppTestCase):
    """AC-APP-3: make_app(config-from-env) reflects the configured values."""

    env_overrides = {
        "CORE_PORT": "18099",
        "CORE_APP_NAME": "CustomCore",
        "CORE_VERSION": "9.9.9-test",
    }

    def test_version_reflects_env_app_name_and_version(self) -> None:
        response, body = self.fetch_json("GET", "/version")
        self.assertEqual(response.code, 200)
        self.assertEqual(body.get("app"), "CustomCore")
        self.assertEqual(body.get("version"), "9.9.9-test")


class TestDispatchUnknown(CoreAppTestCase):
    """AC-APP-5: unknown subcommand -> explicit error, no handler runs."""

    def setUp(self) -> None:
        SPY_CALLS.clear()
        _register_once("test_spy_ac5", lambda args: SPY_CALLS.append(args))
        super().setUp()

    def _post(self, payload: object) -> "tuple[HTTPResponse, Any]":
        return self.fetch_json("POST", "/dispatch", payload)

    def test_unknown_subcommand_404_frozen_shape(self) -> None:
        response, body = self._post(
            {"subcommand": "no_such_subcommand_ac5", "args": {}}
        )
        self.assertEqual(response.code, 404)
        self.assertIsInstance(body, dict)
        self.assertEqual(body.get("error"), "unknown_subcommand")
        self.assertEqual(body.get("subcommand"), "no_such_subcommand_ac5")

    def test_unknown_subcommand_runs_no_handler(self) -> None:
        response, _ = self._post({"subcommand": "no_such_subcommand_ac5", "args": {}})
        self.assertEqual(response.code, 404)
        self.assertEqual(SPY_CALLS, [])


class TestDispatchRegistered(CoreAppTestCase):
    """AC-APP-6: registered subcommand handler runs, result returned."""

    def setUp(self) -> None:
        _register_once(
            "test_echo_ac6",
            lambda args: {"echoed": args},
        )
        _register_once(
            "test_boom_ac6",
            lambda args: (_ for _ in ()).throw(RuntimeError("handler exploded")),
        )
        super().setUp()

    def _post(self, payload: object) -> "tuple[HTTPResponse, Any]":
        return self.fetch_json("POST", "/dispatch", payload)

    def test_registered_subcommand_result_returned(self) -> None:
        response, body = self._post(
            {"subcommand": "test_echo_ac6", "args": {"a": 1, "b": "x"}}
        )
        self.assertEqual(response.code, 200)
        self.assertEqual(body.get("subcommand"), "test_echo_ac6")
        self.assertEqual(body.get("result"), {"echoed": {"a": 1, "b": "x"}})

    def test_preregistered_version_subcommand(self) -> None:
        response, body = self._post({"subcommand": "version", "args": {}})
        self.assertEqual(response.code, 200)
        self.assertEqual(body.get("subcommand"), "version")
        result = body.get("result")
        self.assertIsInstance(result, dict)
        self.assertEqual(result.get("app"), "Core")
        self.assertIsInstance(result.get("version"), str)
        self.assertTrue(result["version"])

    def test_preregistered_help_subcommand_lists_sorted(self) -> None:
        response, body = self._post({"subcommand": "help", "args": {}})
        self.assertEqual(response.code, 200)
        self.assertEqual(body.get("subcommand"), "help")
        result = body.get("result")
        self.assertIsInstance(result, dict)
        subcommands = result.get("subcommands")
        self.assertIsInstance(subcommands, list)
        self.assertIn("version", subcommands)
        self.assertIn("help", subcommands)
        self.assertEqual(subcommands, sorted(subcommands))

    def test_missing_subcommand_400(self) -> None:
        response, body = self._post({"args": {}})
        self.assertEqual(response.code, 400)
        self.assertIsInstance(body, dict)
        self.assertIn("error", body)

    def test_non_object_body_400(self) -> None:
        response, body = self._post(["version"])
        self.assertEqual(response.code, 400)
        self.assertIsInstance(body, dict)
        self.assertIn("error", body)

    def test_non_object_args_400(self) -> None:
        response, body = self._post({"subcommand": "version", "args": [1, 2]})
        self.assertEqual(response.code, 400)
        self.assertIsInstance(body, dict)
        self.assertIn("error", body)

    def test_invalid_json_body_400(self) -> None:
        response, body = self.fetch_json(
            "POST", "/dispatch", raw_body=b"{not json"
        )
        self.assertEqual(response.code, 400)
        self.assertIsInstance(body, dict)
        self.assertIn("error", body)

    def test_handler_exception_is_error_and_server_survives(self) -> None:
        with self.assertLogs("tornado.application", level="ERROR"):
            response, body = self._post({"subcommand": "test_boom_ac6", "args": {}})
        self.assertEqual(response.code, 500)
        self.assertEqual(body, {"error": "handler_error",
                                "request_id": response.headers["X-Request-Id"]})
        health, health_body = self.fetch_json("GET", "/health")
        self.assertEqual(health.code, 200)
        self.assertEqual(health_body.get("status"), "ok")


class TestGracefulShutdown(unittest.TestCase):
    """AC-APP-4: SIGTERM/SIGINT -> clean exit 0, port released."""

    STARTUP_TIMEOUT_S = 15
    EXIT_TIMEOUT_S = 20

    def _start_server(
        self, port: int, use_cli_flags: bool = False
    ) -> subprocess.Popen[str]:
        env = dict(os.environ)
        env["CORE_SHUTDOWN_TIMEOUT_S"] = "3"
        if not use_cli_flags:
            env["CORE_PORT"] = str(port)
        args = [sys.executable, "-m", "core_app.server"]
        if use_cli_flags:
            args += ["--host", "127.0.0.1", "--port", str(port)]
        proc = subprocess.Popen(
            args,
            cwd=str(REPO_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.addCleanup(self._ensure_stopped, proc)
        deadline = time.monotonic() + self.STARTUP_TIMEOUT_S
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                output = proc.stdout.read() if proc.stdout else ""
                self.fail(
                    f"server exited early rc={proc.returncode} output={output!r}"
                )
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                conn.request("GET", "/health")
                resp = conn.getresponse()
                resp.read()
                conn.close()
            except OSError:
                time.sleep(0.1)
                continue
            if resp.status == 200:
                return proc
            time.sleep(0.1)
        self.fail(f"server did not become healthy on port {port} in time")

    @staticmethod
    def _ensure_stopped(proc: subprocess.Popen[str]) -> None:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)

    def _assert_port_released(self, port: int) -> None:
        with socket.socket() as sock:
            sock.settimeout(2)
            self.assertNotEqual(
                sock.connect_ex(("127.0.0.1", port)),
                0,
                f"port {port} still accepting connections after shutdown",
            )

    def _signal_and_assert_clean_exit(
        self, proc: subprocess.Popen[str], port: int, sig: signal.Signals
    ) -> None:
        start = time.monotonic()
        proc.send_signal(sig)
        rc = proc.wait(timeout=self.EXIT_TIMEOUT_S)
        elapsed = time.monotonic() - start
        self.assertEqual(rc, 0, f"expected clean exit 0 on {sig}, got {rc}")
        self.assertLess(
            elapsed,
            self.EXIT_TIMEOUT_S,
            "shutdown exceeded the documented timeout budget",
        )
        self._assert_port_released(port)

    def test_sigterm_clean_exit_and_port_released_via_env_port(self) -> None:
        port = _free_port()
        proc = self._start_server(port)
        self._signal_and_assert_clean_exit(proc, port, signal.SIGTERM)

    def test_sigint_clean_exit_and_port_released_via_cli_flags(self) -> None:
        port = _free_port()
        proc = self._start_server(port, use_cli_flags=True)
        self._signal_and_assert_clean_exit(proc, port, signal.SIGINT)

    def test_a_signal_arriving_as_the_port_opens_still_drains(self) -> None:
        script = (
            "import os, signal\n"
            "from tornado.httpserver import HTTPServer\n"
            "from core_app.server import main\n"
            "listen = HTTPServer.listen\n"
            "def listen_then_signal(self, *args, **kwargs):\n"
            "    listen(self, *args, **kwargs)\n"
            "    os.kill(os.getpid(), signal.SIGTERM)\n"
            "HTTPServer.listen = listen_then_signal\n"
            "raise SystemExit(main(['--host', '127.0.0.1', '--port', '0']))\n"
        )
        done = subprocess.run(
            [sys.executable, "-c", script], cwd=str(REPO_ROOT),
            capture_output=True, text=True, timeout=self.EXIT_TIMEOUT_S)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_sigterm_with_inflight_request_still_exits_cleanly(self) -> None:
        port = _free_port()
        proc = self._start_server(port)
        # An in-flight, incomplete HTTP request held open across the signal.
        inflight = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.addCleanup(inflight.close)
        inflight.sendall(b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\n")
        time.sleep(0.3)
        proc.send_signal(signal.SIGTERM)
        time.sleep(0.3)
        inflight.sendall(b"Connection: close\r\n\r\n")
        response = http.client.HTTPResponse(inflight)
        response.begin()
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(response.read())["status"], "ok")
        self.assertEqual(proc.wait(timeout=self.EXIT_TIMEOUT_S), 0)
        self._assert_port_released(port)

    def test_a_huge_declared_body_is_refused_before_it_is_read(self) -> None:
        port = _free_port()
        self._start_server(port)
        with socket.create_connection(("127.0.0.1", port), timeout=5) as client:
            client.sendall(b"POST /dispatch HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                           b"Content-Length: 50000000\r\n\r\n")
            self.assertTrue(client.recv(64).startswith(b"HTTP/1.1 400"))


if __name__ == "__main__":
    unittest.main()
