"""Phase 59: shared security headers, JSON no-store, body cap, cookie flag."""

import asyncio
import hmac
import json
import os
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

from tornado.httpclient import HTTPResponse
from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application, RequestHandler

from core_app import bridge
from core_app.adapters import DatabendAdapter
from core_app.app import Lifecycle, _is_authorized, _run_checkpoint_job, make_app
from core_app.config import Config
from core_app.dispatch import SubcommandError
from core_app.ledger import SolanaAnchor

TOKEN = "hardening-test-token-59"
ENV_KEYS = ("CORE_API_TOKEN", "CORE_CHECKPOINT_TOKEN", "CORE_AUTH_TOKEN")


class ConfigHardeningTests(unittest.TestCase):
    def test_defaults_and_valid_overrides(self) -> None:
        config = Config.from_env({})
        self.assertEqual(config.max_body_bytes, 1_048_576)
        self.assertFalse(config.cookie_secure)
        config = Config.from_env(
            {
                "CORE_MAX_BODY_BYTES": "2048",
                "CORE_COOKIE_SECURE": "true",
            }
        )
        self.assertEqual(config.max_body_bytes, 2048)
        self.assertTrue(config.cookie_secure)
        for truthy in ("1", "yes", "on", "TRUE"):
            self.assertTrue(Config.from_env({"CORE_COOKIE_SECURE": truthy}).cookie_secure, truthy)
        for falsy in ("0", "false", "no", "off"):
            self.assertFalse(Config.from_env({"CORE_COOKIE_SECURE": falsy}).cookie_secure, falsy)

    def test_invalid_values_raise(self) -> None:
        for bad in ("0", "-1", "abc", "1.5"):
            with self.subTest(max_body=bad):
                with self.assertRaises(ValueError):
                    Config.from_env({"CORE_MAX_BODY_BYTES": bad})
        for bad in ("maybe", "2"):
            with self.subTest(cookie_secure=bad):
                with self.assertRaises(ValueError):
                    Config.from_env({"CORE_COOKIE_SECURE": bad})
        for bad in ("nan", "inf", "-inf", "-1", "abc"):
            with self.subTest(shutdown=bad):
                with self.assertRaises(ValueError):
                    Config.from_env({"CORE_SHUTDOWN_TIMEOUT_S": bad})

    def test_blank_numeric_env_values_default(self) -> None:
        config = Config.from_env(
            {
                "CORE_PORT": " ",
                "CORE_SHUTDOWN_TIMEOUT_S": "",
                "CORE_MAX_BODY_BYTES": "  ",
                "CORE_COOKIE_SECURE": "  ",
            }
        )
        self.assertEqual(config.port, 8080)
        self.assertEqual(config.shutdown_timeout_s, 5.0)
        self.assertEqual(config.max_body_bytes, 1_048_576)
        self.assertFalse(config.cookie_secure)


class _AppBase(AsyncHTTPTestCase):
    max_body_bytes = 64
    cookie_secure = False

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
        return make_app(
            Config(
                host="127.0.0.1",
                port=0,
                repo_root=Path(self.tmpdir.name),
                max_body_bytes=self.max_body_bytes,
                cookie_secure=self.cookie_secure,
            )
        )

    def assert_security_headers(self, response: HTTPResponse, cache_no_store: bool = True) -> None:
        self.assertEqual(response.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(response.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(response.headers.get("Referrer-Policy"), "no-referrer")
        self.assertIn("Permissions-Policy", response.headers)
        self.assertEqual(response.headers.get("Cross-Origin-Opener-Policy"), "same-origin")
        if cache_no_store:
            self.assertEqual(response.headers.get("Cache-Control"), "no-store")


class SecurityHeadersTests(_AppBase):
    def test_health_version_dispatch_and_ui_headers(self) -> None:
        for path in ("/health", "/version"):
            resp = self.fetch(path, raise_error=False)
            self.assertEqual(resp.code, 200, path)
            self.assert_security_headers(resp)
            self.assertIsInstance(json.loads(resp.body), dict)

        resp = self.fetch(
            "/dispatch", method="POST", body="{}", headers={"Content-Type": "application/json"}, raise_error=False
        )
        self.assertEqual(resp.code, 400)
        self.assertEqual(json.loads(resp.body)["error"], "invalid_request")
        self.assert_security_headers(resp)

        ok = self.fetch(
            "/dispatch",
            method="POST",
            body=json.dumps({"subcommand": "version"}),
            headers={"Content-Type": "application/json"},
            raise_error=False,
        )
        self.assertEqual(ok.code, 200, ok.body)
        self.assert_security_headers(ok)

        resp = self.fetch("/ui", raise_error=False)
        self.assertEqual(resp.code, 200)
        self.assert_security_headers(resp)
        self.assertIn("Content-Security-Policy", resp.headers)

    def test_dispatch_body_limit(self) -> None:
        big = json.dumps({"subcommand": "help", "padding": "x" * 200})
        self.assertGreater(len(big), self.max_body_bytes)
        resp = self.fetch(
            "/dispatch", method="POST", body=big, headers={"Content-Type": "application/json"}, raise_error=False
        )
        self.assertEqual(resp.code, 413)
        self.assertEqual(json.loads(resp.body)["error"], "request_too_large")
        self.assert_security_headers(resp)

        small = "{}"
        self.assertLessEqual(len(small), self.max_body_bytes)
        ok = self.fetch(
            "/dispatch", method="POST", body=small, headers={"Content-Type": "application/json"}, raise_error=False
        )
        self.assertEqual(ok.code, 400)

        ticket_big = self.fetch(
            "/stream/ticket",
            method="POST",
            body="x" * 200,
            headers={"Authorization": "Bearer " + TOKEN},
            raise_error=False,
        )
        self.assertEqual(ticket_big.code, 413)
        self.assertEqual(json.loads(ticket_big.body)["error"], "request_too_large")

    def test_checkpoint_body_limit(self) -> None:
        big = json.dumps({"trigger_pr": {"repo": "x/y", "number": 1}, "padding": "x" * 200})
        auth = {"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"}
        for path in ("/checkpoints/capture", "/checkpoints/rollback"):
            with self.subTest(path=path):
                resp = self.fetch(path, method="POST", body=big, headers=auth, raise_error=False)
                self.assertEqual(resp.code, 413)
                self.assertEqual(json.loads(resp.body)["error"], "request_too_large")
                self.assert_security_headers(resp)
                unauth = self.fetch(
                    path, method="POST", body=big, headers={"Content-Type": "application/json"}, raise_error=False
                )
                self.assertEqual(unauth.code, 401)
                small = self.fetch(path, method="POST", body="{}", headers=auth, raise_error=False)
                self.assertEqual(small.code, 400)


class SubprocessSecrecyTests(unittest.TestCase):
    def test_databend_dsn_reaches_bendsql_through_the_environment(self) -> None:
        dsn = "databend://user:" + "pw" * 4 + "@localhost/db"
        calls: list[tuple[list[str], dict[str, str]]] = []
        digest: str

        def run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            calls.append((argv, kwargs["env"]))
            return subprocess.CompletedProcess(argv, 0, stdout=digest, stderr="")

        digest = DatabendAdapter().capture({})["digest"]
        with (
            mock.patch.dict(
                os.environ, {"CORE_DATABEND_LIVE": "1", "DATABEND_DSN": dsn, "CORE_API_TOKEN": "unrelated"}
            ),
            mock.patch("shutil.which", return_value="/usr/bin/bendsql"),
            mock.patch("subprocess.run", run),
        ):
            self.assertEqual(DatabendAdapter().capture({})["status"], "live")
        self.assertEqual(len(calls), 2)
        for argv, env in calls:
            self.assertNotIn(dsn, argv)
            self.assertEqual(env["BENDSQL_DSN"], dsn)
            self.assertNotIn("CORE_API_TOKEN", env)
            self.assertNotIn("DATABEND_DSN", env)

    def test_solana_rpc_url_never_reaches_argv(self) -> None:
        url = "https://rpc.example.invalid/?api-key=" + "k" * 16
        argvs: list[list[str]] = []
        configs: list[dict[str, Any]] = []

        def run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            argvs.append(argv)
            if "--config" in argv:
                path = argv[argv.index("--config") + 1]
                configs.append(json.loads(Path(path).read_text(encoding="utf-8")))
            out = {"address": "Pubkey111", "transfer": "Signature: sig123", "confirm": '{"slot": 7}'}[argv[1]]
            return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")

        with (
            tempfile.NamedTemporaryFile() as keypair,
            mock.patch.dict(
                os.environ, {"CORE_SOLANA_KEYPAIR": keypair.name, "SOLANA_PRIVATE_KEY_PATH": "", "SOLANA_RPC_URL": url}
            ),
            mock.patch("shutil.which", return_value="/usr/bin/solana"),
            mock.patch("subprocess.run", run),
        ):
            result = SolanaAnchor().anchor("d" * 64, "ckpt-1")
        self.assertEqual(result["status"], "live")
        self.assertFalse(any(url in part for argv in argvs for part in argv))
        self.assertEqual([c["json_rpc_url"] for c in configs], [url, url])


class DatabendFileTests(unittest.TestCase):
    def setUp(self) -> None:
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.path = Path(tmpdir.name) / "databend.sqlite3"

    def test_an_existing_readable_database_is_tightened(self) -> None:
        self.path.touch()
        self.path.chmod(0o644)
        DatabendAdapter(self.path).capture({})
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_a_file_swapped_in_before_sqlite_opens_it_is_refused(self) -> None:
        other = self.path.with_name("other.sqlite3")
        other.touch()
        connect = sqlite3.connect

        def swap_then_connect(path: str) -> sqlite3.Connection:
            self.path.unlink()
            self.path.symlink_to(other)
            return connect(path)

        with mock.patch("sqlite3.connect", swap_then_connect):
            with self.assertRaises(PermissionError):
                DatabendAdapter(self.path).capture({})
        self.assertEqual(other.read_bytes(), b"")

    def test_a_file_removed_while_sqlite_opens_it_is_refused(self) -> None:
        connect = sqlite3.connect

        def connect_then_remove(path: str) -> sqlite3.Connection:
            conn = connect(path)
            self.path.unlink()
            return conn

        with mock.patch("sqlite3.connect", connect_then_remove):
            with self.assertRaises(PermissionError):
                DatabendAdapter(self.path).capture({})


class AuthTimingTests(unittest.TestCase):
    def test_every_accepted_token_is_compared_even_after_a_match(self) -> None:
        handler = SimpleNamespace(request=SimpleNamespace(headers={"Authorization": "Bearer first"}))
        with (
            mock.patch.dict(os.environ, {"CORE_API_TOKEN": "first", "CORE_CHECKPOINT_TOKEN": "second"}),
            mock.patch("hmac.compare_digest", wraps=hmac.compare_digest) as compare,
        ):
            self.assertTrue(_is_authorized(cast(RequestHandler, handler)))
        self.assertEqual(compare.call_count, 2)


class TaskCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelling_the_request_task_is_not_swallowed(self) -> None:
        lifecycle = Lifecycle()
        self.addCleanup(lifecycle.drain)
        started, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def job() -> dict[str, Any]:
            started.set()
            release.wait(10)
            return {}

        # No response methods: writing a 503 here would raise AttributeError.
        handler = SimpleNamespace(settings={"lifecycle": lifecycle})
        task = asyncio.ensure_future(_run_checkpoint_job(cast(RequestHandler, handler), job))
        while not started.is_set():
            await asyncio.sleep(0.01)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task


class WorkerStopIterationTests(_AppBase):
    max_body_bytes = 1024

    def test_a_handler_raising_stop_iteration_is_answered_500(self) -> None:
        def handler(args: dict[str, Any]) -> Any:
            return next(iter(()))

        with mock.patch("core_app.dispatch.get_handler", return_value=handler):
            response = self.fetch("/dispatch", method="POST", body='{"subcommand": "boom"}', request_timeout=5)
        self.assertEqual(response.code, 500)
        self.assertEqual(json.loads(response.body)["error"], "handler_error")


class BridgeLoadLoggingTests(unittest.TestCase):
    def test_a_script_that_fails_to_load_is_logged_with_its_cause(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp) / "omp-plugin" / "scripts"
            scripts.mkdir(parents=True)
            (scripts / "tool_registry.py").write_text("raise RuntimeError('broken on purpose')\n", encoding="utf-8")
            config = Config(repo_root=Path(tmp))
            with self.assertLogs("core_app.bridge", level="ERROR") as logs:
                with self.assertRaises(SubcommandError):
                    bridge._libs(config, ("tool_registry",))
        self.assertIn("broken on purpose", logs.output[0])


class ResolvedRepoRootTests(unittest.TestCase):
    def test_make_app_uses_resolved_repo_root_when_none(self) -> None:
        app = make_app(Config(host="127.0.0.1", port=0, repo_root=None))
        self.assertEqual(app.settings["stream_hub"].repo_root, Path.cwd())


class SecureCookieTests(_AppBase):
    cookie_secure = True

    def test_ticket_cookie_secure_flag_when_configured(self) -> None:
        resp = self.fetch(
            "/stream/ticket", method="POST", body="", headers={"Authorization": "Bearer " + TOKEN}, raise_error=False
        )
        self.assertEqual(resp.code, 200)
        cookie = resp.headers.get("Set-Cookie")
        assert cookie is not None
        self.assertIn("Secure", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertIn("Path=/stream", cookie)
        self.assertEqual(json.loads(resp.body), {"ttl_s": 30.0})


if __name__ == "__main__":
    unittest.main()
