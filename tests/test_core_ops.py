"""Phase 65: Tornado core upgrades — request ids, JSON errors, access log,
metrics and readiness.

Run: python3 -m unittest tests.test_core_ops
"""

import ast
import json
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tornado import web
from tornado.httpclient import HTTPResponse
from tornado.testing import AsyncHTTPTestCase

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stack_support import build_stack_repo  # noqa: E402

from core_app import ops  # noqa: E402
from core_app.app import make_app  # noqa: E402
from core_app.config import Config  # noqa: E402
from core_app.metrics import Metrics  # noqa: E402
from core_app.web import CoreHandler, NotFoundHandler, log_request  # noqa: E402

TOKEN = "t0k3n-for-tests"
ENV_KEYS = ("CORE_API_TOKEN", "CORE_CHECKPOINT_TOKEN", "CORE_AUTH_TOKEN")


class Boom(CoreHandler):
    def get(self) -> None:
        raise RuntimeError("secret internal detail")


class Teapot(CoreHandler):
    def get(self) -> None:
        raise web.HTTPError(418)


class _EnvCase(AsyncHTTPTestCase):
    token = True

    def setUp(self) -> None:
        env = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
        if self.token:
            env["CORE_API_TOKEN"] = TOKEN
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()


class RequestIdAndErrorTests(_EnvCase):
    def get_app(self) -> web.Application:
        return web.Application(
            [(r"/health", ops.ReadyHandler), (r"/boom", Boom), (r"/teapot", Teapot)],
            config=Config(host="127.0.0.1", port=0, repo_root=Path("/nonexistent-x")),
            metrics=Metrics(), log_function=log_request,
            default_handler_class=NotFoundHandler)

    def test_incoming_safe_id_is_echoed_and_unsafe_ids_are_replaced(self) -> None:
        ok = self.fetch("/health", headers={"X-Request-Id": "trace-1.A_b"})
        self.assertEqual(ok.headers["X-Request-Id"], "trace-1.A_b")
        for bad in ("a b", "x" * 65, "a/b", "a;b", "é"):
            resp = self.fetch("/health", headers={"X-Request-Id": bad})
            rid = resp.headers["X-Request-Id"]
            self.assertRegex(rid, r"^[0-9a-f]{16}$", bad)
        first = self.fetch("/health").headers["X-Request-Id"]
        second = self.fetch("/health").headers["X-Request-Id"]
        self.assertNotEqual(first, second)

    def test_unknown_routes_are_json_404_with_the_security_contract(self) -> None:
        resp = self.fetch("/nope/at/all", headers={"X-Request-Id": "rid-404"})
        self.assertEqual(resp.code, 404)
        self.assertEqual(json.loads(resp.body), {"error": "not_found",
                                                 "request_id": "rid-404"})
        self.assertEqual(resp.headers["Content-Type"], "application/json")
        self.assertEqual(resp.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(resp.headers["X-Request-Id"], "rid-404")
        post = self.fetch("/nope", method="POST", body="x")
        self.assertEqual((post.code, json.loads(post.body)["error"]), (404, "not_found"))

    def test_unhandled_errors_are_json_and_leak_nothing(self) -> None:
        with self.assertLogs("tornado.application", level="ERROR"):
            resp = self.fetch("/boom")
        self.assertEqual(resp.code, 500)
        body = json.loads(resp.body)
        self.assertEqual(body["error"], "internal_error")
        self.assertNotIn("secret internal detail", resp.body.decode())
        self.assertEqual(body["request_id"], resp.headers["X-Request-Id"])
        other = self.fetch("/teapot")
        self.assertEqual((other.code, json.loads(other.body)["error"]), (418, "http_error"))


class FullAppTests(_EnvCase):
    def get_app(self) -> web.Application:
        return make_app(Config(host="127.0.0.1", port=0, repo_root=Path("/nonexistent-x")))

    def test_wrong_method_is_a_json_405(self) -> None:
        resp = self.fetch("/dispatch")
        self.assertEqual(resp.code, 405)
        self.assertEqual(json.loads(resp.body)["error"], "method_not_allowed")

    def test_every_response_carries_a_request_id(self) -> None:
        for path, method in (("/health", "GET"), ("/version", "GET"), ("/ready", "GET"),
                             ("/metrics", "GET"), ("/missing", "GET")):
            resp = self.fetch(path, method=method)
            self.assertRegex(resp.headers["X-Request-Id"], r"^[0-9A-Za-z._-]{1,64}$", path)

    def test_access_log_is_one_json_line_without_the_query_string(self) -> None:
        with self.assertLogs("core.access", level="INFO") as logs:
            self.fetch("/health?token=very-secret&x=1", headers={"X-Request-Id": "rid-9"})
        self.assertEqual(len(logs.records), 1)
        line = json.loads(logs.records[0].getMessage())
        self.assertEqual((line["method"], line["path"], line["status"], line["route"]),
                         ("GET", "/health", 200, "HealthHandler"))
        self.assertEqual(line["request_id"], "rid-9")
        self.assertEqual(line["remote_ip"], "127.0.0.1")
        self.assertIsInstance(line["ms"], float)
        self.assertNotIn("very-secret", logs.output[0])

    def test_access_log_levels_follow_the_status(self) -> None:
        with self.assertLogs("core.access", level="INFO") as logs:
            self.fetch("/health")
            self.fetch("/missing")
        self.assertEqual([r.levelno for r in logs.records],
                         [logging.INFO, logging.WARNING])


class MetricsTests(_EnvCase):
    def get_app(self) -> web.Application:
        return make_app(Config(host="127.0.0.1", port=0, repo_root=Path("/nonexistent-x")))

    def metrics(self, token: str | None = TOKEN) -> HTTPResponse:
        headers = {"Authorization": "Bearer " + token} if token else {}
        return self.fetch("/metrics", headers=headers)

    def test_requires_the_bearer_token(self) -> None:
        for token in (None, "wrong"):
            self.assertEqual(self.metrics(token).code, 401)

    def test_counts_are_bounded_by_route_method_and_status(self) -> None:
        for _ in range(2):
            self.fetch("/health")
        self.fetch("/missing/one")
        self.fetch("/missing/two?q=1")
        resp = self.metrics()
        self.assertEqual(resp.code, 200)
        self.assertTrue(resp.headers["Content-Type"].startswith("text/plain"))
        text = resp.body.decode()
        self.assertIn('core_http_requests_total{route="HealthHandler",method="GET",'
                      'status="200"} 2', text)
        self.assertIn('core_http_requests_total{route="NotFoundHandler",method="GET",'
                      'status="404"} 2', text)
        self.assertNotIn("/missing", text)
        self.assertIn('core_http_request_duration_seconds_count{route="HealthHandler"} 2', text)
        self.assertIn("# TYPE core_http_requests_total counter", text)
        self.assertRegex(text, r"core_uptime_seconds \d+\.\d{3}")

    def test_arbitrary_methods_share_one_series(self) -> None:
        metrics = Metrics()
        for method in ("PROPFIND", "AAAA", "BBBB"):
            metrics.observe("Ok", method, 405, 0.0)
        self.assertEqual(metrics.snapshot()["count"], {("Ok", "OTHER", 405): 3})

    def test_unsafe_labels_collapse_to_a_fixed_value(self) -> None:
        metrics = Metrics()
        metrics.observe('Bad"Route\n', "GET", 200, 0.1)
        metrics.observe("Ok", "get-ish", 200, -5)
        text = metrics.render()
        self.assertIn('route="other",method="GET",status="200"} 1', text)
        self.assertIn('route="Ok",method="OTHER"', text)
        self.assertIn('core_http_request_duration_seconds_sum{route="Ok"} 0.000000', text)
        self.assertNotIn("Bad", text)


class ReadinessTests(_EnvCase):
    def get_app(self) -> web.Application:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        build_stack_repo(self.root)
        return make_app(Config(host="127.0.0.1", port=0, repo_root=self.root))

    def test_ready_when_the_bridge_can_serve_and_needs_no_token(self) -> None:
        resp = self.fetch("/ready")
        self.assertEqual(resp.code, 200)
        body = json.loads(resp.body)
        self.assertEqual(body, {"status": "ready", "auth_configured": True,
                                "checks": {"repo_root": True, "registry": True,
                                           "scripts": True}})
        self.assertNotIn(str(self.root), resp.body.decode())

    def test_each_failing_check_makes_it_503(self) -> None:
        registry = self.root / "omp-plugin" / "registry" / "tools.json"
        original = registry.read_text(encoding="utf-8")
        for broken in ("{bad", "[]", '{"tools": []}', '{"tools": 5}'):
            registry.write_text(broken, encoding="utf-8")
            resp = self.fetch("/ready")
            self.assertEqual(resp.code, 503, broken)
            body = json.loads(resp.body)
            self.assertEqual((body["status"], body["checks"]["registry"]),
                             ("not_ready", False))
        registry.write_text(original, encoding="utf-8")
        self.assertEqual(self.fetch("/ready").code, 200)

    def test_missing_scripts_or_root_are_reported(self) -> None:
        report = ops.readiness(Config(host="127.0.0.1", port=0,
                                      repo_root=Path(self._tmp.name) / "absent"))
        self.assertEqual(report["checks"], {"repo_root": False, "registry": False,
                                            "scripts": False})
        self.assertFalse(report["ready"])
        link = self.root / "omp-plugin" / "scripts"
        target = os.readlink(link)
        link.unlink()
        link.mkdir()
        os.symlink(Path(target) / "tool_registry.py", link / "tool_registry.py")
        try:
            resp = self.fetch("/ready")
            self.assertEqual(resp.code, 503)
            self.assertIs(json.loads(resp.body)["checks"]["scripts"], False)
        finally:
            (link / "tool_registry.py").unlink()
            link.rmdir()
            os.symlink(target, link)

    def test_auth_configured_reflects_the_environment(self) -> None:
        for key in ENV_KEYS:
            os.environ.pop(key, None)
        self.assertIs(json.loads(self.fetch("/ready").body)["auth_configured"], False)
        self.assertEqual(self.fetch("/ready").code, 200)

    def test_readiness_covers_every_script_the_bridge_loads(self) -> None:
        package = Path(ops.__file__).parent
        loaded: set[object] = set()
        for source, loader in (("bridge.py", "_libs"), ("bridge_pool.py", "_mods")):
            tree = ast.parse((package / source).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                        and node.func.id == loader):
                    continue
                for arg in node.args[1:]:
                    names = arg.elts if isinstance(arg, ast.Tuple) else [arg]
                    loaded.update(n.value for n in names if isinstance(n, ast.Constant))
        self.assertIn("pr_merge", loaded)
        self.assertLessEqual(loaded, set(ops.BRIDGE_SCRIPTS))

    def test_every_bridge_script_the_readiness_probe_names_exists(self) -> None:
        scripts = Path(__file__).resolve().parents[1] / "omp-plugin" / "scripts"
        for name in ops.BRIDGE_SCRIPTS:
            self.assertTrue((scripts / (name + ".py")).is_file(), name)


if __name__ == "__main__":
    unittest.main()
