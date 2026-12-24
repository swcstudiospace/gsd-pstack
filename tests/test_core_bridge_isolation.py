"""Phase 51: per-subcommand script isolation in the Core bridge.

A missing or broken ``omp-plugin/scripts`` module returns 503 (naming the
script) only for the bridge subcommands that need it; other subcommands keep
working. Failures are not cached, so fixing the file recovers on the next
request.

Run: python3 -m unittest tests.test_core_bridge_isolation
"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application

from core_app.app import make_app
from core_app.config import Config

REPO_ROOT = Path(__file__).resolve().parents[1]
TOKEN = "t0k3n-for-tests"
ENV_KEYS = ("CORE_API_TOKEN", "CORE_CHECKPOINT_TOKEN", "CORE_AUTH_TOKEN")
BROKEN_SOURCE = "def broken(:\n"


class _IsolationBase(AsyncHTTPTestCase):
    """Temp repo with symlinked scripts; per-test unique root avoids cache hits."""

    BROKEN: tuple[str, ...] = ()
    MISSING: tuple[str, ...] = ()
    EMPTY = False

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.root.mkdir()
        if not self.EMPTY:
            self._build_repo()
        env = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
        env["CORE_API_TOKEN"] = TOKEN
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()

    def _build_repo(self) -> None:
        real_scripts = REPO_ROOT / "omp-plugin" / "scripts"
        scripts = self.root / "omp-plugin" / "scripts"
        scripts.mkdir(parents=True)
        for src in sorted(real_scripts.glob("*.py")):
            target = scripts / src.name
            if src.name in self.BROKEN:
                target.write_text(BROKEN_SOURCE, encoding="utf-8")
            elif src.name not in self.MISSING:
                os.symlink(src, target)
        registry = self.root / "omp-plugin" / "registry"
        registry.mkdir(parents=True)
        os.symlink(REPO_ROOT / "omp-plugin" / "registry" / "tools.json",
                   registry / "tools.json")

    def get_app(self) -> Application:
        return make_app(Config(host="127.0.0.1", port=0,
                               repo_root=self.root))

    def call(self, name: str, args: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
        body: dict[str, Any] = {"subcommand": name}
        if args is not None:
            body["args"] = args
        response = self.fetch(
            "/dispatch", method="POST", body=json.dumps(body),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + TOKEN},
            raise_error=False)
        payload = json.loads(response.body.decode("utf-8"))
        return response.code, payload

    def ok(self, name: str, args: dict[str, Any] | None = None) -> Any:
        code, body = self.call(name, args)
        self.assertEqual(code, 200, body)
        return body["result"]

    def unavailable(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        code, body = self.call(name, args)
        self.assertEqual(code, 503, body)
        self.assertEqual(body.get("error"), "bridge_unavailable")
        return body


class BrokenTraceTest(_IsolationBase):
    BROKEN = ("dispatch_trace.py",)

    def test_trace_is_503_naming_the_script(self) -> None:
        body = self.unavailable("trace")
        self.assertIn("dispatch_trace.py", body.get("detail", ""))

    def test_other_subcommands_keep_working(self) -> None:
        tools = self.ok("tools")
        self.assertEqual(tools["count"], 79)
        runs = self.ok("runs")
        self.assertEqual(runs["runs"], [])


class BrokenWorkflowStackTest(_IsolationBase):
    BROKEN = ("workflow_stack.py",)

    def test_stacks_is_503_naming_the_script(self) -> None:
        body = self.unavailable("stacks")
        self.assertIn("workflow_stack.py", body.get("detail", ""))

    def test_tools_still_works(self) -> None:
        self.assertEqual(self.ok("tools")["count"], 79)


ASSIGNMENT = {"goal": "g", "units": [{"id": "a", "task": "t", "tool": "perf-issue",
                                      "verify": "true"}]}


class BrokenWorkpoolPlanTest(_IsolationBase):
    BROKEN = ("workpool_plan.py",)

    def test_pool_subcommands_are_503_naming_the_script(self) -> None:
        for name, args in (("pools", {}), ("pool", {"pool_id": "pool-0123456789ab"}),
                           ("workpool-plan", {"assignment": ASSIGNMENT})):
            with self.subTest(name):
                body = self.unavailable(name, args)
                self.assertIn("workpool_plan.py", body.get("detail", ""))

    def test_fabric_and_tools_keep_working(self) -> None:
        self.assertEqual(self.ok("fabric", {"scope": "s"})["total"], 0)
        self.assertEqual(self.ok("tools")["count"], 79)


class BrokenMemoryFabricTest(_IsolationBase):
    BROKEN = ("memory_fabric.py",)

    def test_fabric_subcommands_are_503_naming_the_script(self) -> None:
        for name, args in (("fabric", {"scope": "s"}), ("fabric-brief", {"scopes": ["s"]})):
            with self.subTest(name):
                body = self.unavailable(name, args)
                self.assertIn("memory_fabric.py", body.get("detail", ""))

    def test_other_subcommands_keep_working(self) -> None:
        self.assertEqual(self.ok("pools")["count"], 0)
        self.assertEqual(self.ok("tools")["count"], 79)


class BrokenSessionSteerTest(_IsolationBase):
    BROKEN = ("session_steer.py",)

    def test_steering_is_503_naming_the_script(self) -> None:
        for name, args in (("steer", {"scope": "s", "plan": {"units": []}}),
                           ("steer-history", {"scope": "s"})):
            with self.subTest(name):
                body = self.unavailable(name, args)
                self.assertIn("session_steer.py", body.get("detail", ""))

    def test_fabric_and_pools_keep_working(self) -> None:
        self.assertEqual(self.ok("fabric", {"scope": "s"})["total"], 0)
        self.assertEqual(self.ok("pools")["count"], 0)


class MissingEventsTest(_IsolationBase):
    MISSING = ("dispatch_events.py",)

    def test_runs_is_503_naming_the_script(self) -> None:
        body = self.unavailable("runs")
        self.assertIn("dispatch_events.py", body.get("detail", ""))

    def test_trace_still_works_without_the_events_sibling(self) -> None:
        result = self.ok("trace")
        self.assertIn("fanouts", result)


class EmptyRootTest(_IsolationBase):
    EMPTY = True

    def test_tools_503_when_scripts_dir_is_missing(self) -> None:
        body = self.unavailable("tools")
        self.assertIn("omp-plugin/scripts", body.get("detail", ""))


class RecoveryTest(_IsolationBase):
    BROKEN = ("workflow_stack.py", "dispatch_trace.py")

    def _restore(self, name: str) -> None:
        target = self.root / "omp-plugin" / "scripts" / name
        target.unlink()
        os.symlink(REPO_ROOT / "omp-plugin" / "scripts" / name, target)

    def test_failure_is_not_cached_and_other_subcommands_survive(self) -> None:
        body = self.unavailable("stacks")
        self.assertIn("workflow_stack.py", body.get("detail", ""))

        # Fixing the broken script recovers without a restart.
        self._restore("workflow_stack.py")
        result = self.ok("stacks")
        self.assertIn("stacks", result)

        # A still-broken sibling keeps its 503 while the fixed one stays up.
        trace_body = self.unavailable("trace")
        self.assertIn("dispatch_trace.py", trace_body.get("detail", ""))
        self.assertIn("stacks", self.ok("stacks"))


if __name__ == "__main__":
    unittest.main()
