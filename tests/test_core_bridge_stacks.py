"""Phase 48: `stacks`, `stack-plan` and `stack-breaker` over the Core bridge.

Read-only bridge subcommands for workflow stack resources and breaker state,
served by the real Tornado app.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application

from core_app.app import make_app
from core_app.config import Config

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stack_support import build_stack_repo  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
TOKEN = "t0k3n-for-tests"
ENV_KEYS = ("CORE_API_TOKEN", "CORE_CHECKPOINT_TOKEN", "CORE_AUTH_TOKEN")
SUBCOMMANDS = ("stacks", "stack-plan", "stack-breaker", "stack-breakers")
T0 = "2026-12-16T12:00:00Z"


def _build_repo(root: Path) -> None:
    build_stack_repo(root)


class _Base(AsyncHTTPTestCase):
    _tmp: tempfile.TemporaryDirectory[str]
    root: Path

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name)
        _build_repo(cls.root)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()
        super().tearDownClass()

    def setUp(self) -> None:
        shutil.rmtree(self.root / ".gsd", ignore_errors=True)
        env = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
        env["CORE_API_TOKEN"] = TOKEN
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()

    def get_app(self) -> Application:
        return make_app(Config(host="127.0.0.1", port=0, repo_root=self.root))

    def call(
        self,
        name: str,
        args: dict[str, Any] | list[int] | None = None,
        headers: dict[str, str] | str | None = "default",
    ) -> tuple[int, dict[str, Any]]:
        if isinstance(headers, str):
            headers = {"Authorization": "Bearer " + TOKEN}
        body = json.dumps({"subcommand": name, "args": {} if args is None else args})
        resp = self.fetch(
            "/dispatch", method="POST", body=body, headers={"Content-Type": "application/json", **(headers or {})}
        )
        return resp.code, json.loads(resp.body)


class TestAuth(_Base):
    def test_requires_bearer_token(self) -> None:
        bad: tuple[dict[str, str], ...] = (
            {},
            {"Authorization": "Bearer wrong"},
            {"Authorization": "Basic " + TOKEN},
            {"Authorization": TOKEN},
        )
        for name in SUBCOMMANDS:
            args = {"stack": "plan-build-ship"} if name != "stacks" else {}
            for headers in bad:
                code, body = self.call(name, args, headers)
                self.assertEqual(code, 401, (name, headers, body))

    def test_fails_closed_without_configured_token(self) -> None:
        for key in ENV_KEYS:
            os.environ.pop(key, None)
        for name in SUBCOMMANDS:
            code, _ = self.call(name, {"stack": "plan-build-ship"})
            self.assertEqual(code, 401, name)

    def test_help_lists_the_stack_subcommands(self) -> None:
        code, body = self.call("help", {}, None)
        self.assertEqual(code, 200)
        listed = body["result"]["subcommands"]
        for name in SUBCOMMANDS:
            self.assertIn(name, listed)


class TestStacks(_Base):
    def test_stacks_lists_the_shipped_resources(self) -> None:
        code, body = self.call("stacks")
        self.assertEqual(code, 200, body)
        result = body["result"]
        self.assertTrue(result["ok"])
        self.assertEqual(result["count"], 10)
        self.assertEqual(result["errors"], [])
        ids = [row["id"] for row in result["stacks"]]
        self.assertEqual(
            ids,
            [
                "debug-to-proof",
                "migration-wave",
                "milestone-run",
                "parallel-diagnosis",
                "plan-build-ship",
                "release-closeout",
                "review-ladder",
                "security-hardening",
                "superpowers-delivery",
                "ui-deliver",
            ],
        )
        plan_build = next(r for r in result["stacks"] if r["id"] == "plan-build-ship")
        self.assertEqual(plan_build["steps"], ["plan-forge", "execute-wave", "verify-uat", "ci-ship"])
        self.assertEqual(plan_build["breaker"], {"failure_threshold": 2, "cooldown_seconds": 3600})
        for row in result["stacks"]:
            for key in ("id", "title", "when", "steps", "breaker"):
                self.assertIn(key, row)

    def test_stack_plan_exposes_the_lanes_of_a_parallel_step(self) -> None:
        code, body = self.call("stack-plan", {"stack": "parallel-diagnosis"})
        self.assertEqual(code, 200, body)
        first = body["result"]["steps"][0]
        self.assertEqual([lane["tool"] for lane in first["lanes"]], ["trace-forensics", "runtime-forensics"])
        self.assertNotIn("lanes", body["result"]["steps"][1])

    def test_args_must_be_an_object(self) -> None:
        code, body = self.call("stacks", [1, 2])
        self.assertEqual(code, 400)
        self.assertEqual(body["error"], "invalid_request")


class TestStackPlan(_Base):
    def test_plan_for_a_real_stack(self) -> None:
        code, body = self.call("stack-plan", {"stack": "plan-build-ship"})
        self.assertEqual(code, 200, body)
        plan = body["result"]
        self.assertEqual(plan["stack"]["id"], "plan-build-ship")
        self.assertEqual([s["tool"] for s in plan["steps"]], ["plan-forge", "execute-wave", "verify-uat", "ci-ship"])
        self.assertEqual(
            plan["steps"][0]["workbooks"], ["plugins/pstack/skills/poteto-mode/playbooks/multi-phase-plan.md"]
        )
        self.assertEqual(len(plan["resources"]), 6)

    def test_missing_or_malformed_stack_arg(self) -> None:
        for args in ({}, {"stack": None}, {"stack": 7}, {"stack": ""}, {"stack": "x" * 65}):
            with self.subTest(args=args):
                code, body = self.call("stack-plan", args)
                self.assertEqual(code, 400, body)
                self.assertEqual(body["error"], "invalid_request")

    def test_unknown_stack_is_404(self) -> None:
        code, body = self.call("stack-plan", {"stack": "nope"})
        self.assertEqual(code, 404)
        self.assertEqual(body["error"], "stack_not_found")
        self.assertIn("unknown stack 'nope'", body["detail"])


class TestStackBreaker(_Base):
    def state_path(self, stack: str = "plan-build-ship") -> Path:
        return self.root / ".gsd" / "workflow-stacks" / stack / "breaker.json"

    def write_state(self, **overrides: object) -> Path:
        state = {
            "schema_version": 1,
            "stack": "plan-build-ship",
            "state": "open",
            "consecutive_failures": 2,
            "opened_at": T0,
            "trips": 1,
            "closes": 0,
            "last_run_at": T0,
            "last_outcome": "fail",
        }
        state.update(overrides)
        path = self.state_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")
        return path

    def test_initial_closed_state_without_a_file(self) -> None:
        code, body = self.call("stack-breaker", {"stack": "plan-build-ship"})
        self.assertEqual(code, 200, body)
        result = body["result"]
        self.assertEqual(result["state"], "closed")
        self.assertEqual(result["consecutive_failures"], 0)
        self.assertEqual(result["trips"], 0)
        self.assertEqual(result["closes"], 0)
        self.assertIsNone(result["opened_at"])
        self.assertIsNone(result["last_outcome"])
        self.assertFalse(self.state_path().exists())

    def test_check_now_on_closed_and_open(self) -> None:
        code, body = self.call("stack-breaker", {"stack": "plan-build-ship", "now": T0})
        self.assertEqual(code, 200)
        result = body["result"]
        self.assertTrue(result["allowed"])
        self.assertFalse(result["probe"])
        self.assertEqual(result["state"], "closed")
        self.assertIsNone(result["retry_at"])

        self.write_state()
        code, body = self.call("stack-breaker", {"stack": "plan-build-ship"})
        self.assertEqual(code, 200)
        self.assertEqual(body["result"]["state"], "open")
        self.assertEqual(body["result"]["opened_at"], T0)

        code, body = self.call("stack-breaker", {"stack": "plan-build-ship", "now": "2026-12-16T12:59:59Z"})
        self.assertEqual(code, 200)
        result = body["result"]
        self.assertFalse(result["allowed"])
        self.assertEqual(result["state"], "open")
        self.assertEqual(result["retry_at"], "2026-12-16T13:00:00Z")

        code, body = self.call("stack-breaker", {"stack": "plan-build-ship", "now": "2026-12-16T13:00:00Z"})
        self.assertEqual(code, 200)
        result = body["result"]
        self.assertTrue(result["allowed"])
        self.assertTrue(result["probe"])
        self.assertEqual(result["state"], "half_open")
        self.assertIsNone(result["retry_at"])

    def test_bad_now_is_400(self) -> None:
        for bad in ("2026-12-16T12:00:00", "yesterday", "x" * 33, 123):
            with self.subTest(now=bad):
                code, body = self.call("stack-breaker", {"stack": "plan-build-ship", "now": bad})
                self.assertEqual(code, 400, body)
                self.assertEqual(body["error"], "invalid_request")

    def test_unknown_stack_is_404(self) -> None:
        code, body = self.call("stack-breaker", {"stack": "nope"})
        self.assertEqual(code, 404)
        self.assertEqual(body["error"], "stack_not_found")

    def test_corrupt_state_is_503(self) -> None:
        path = self.state_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{broken", encoding="utf-8")
        code, body = self.call("stack-breaker", {"stack": "plan-build-ship"})
        self.assertEqual(code, 503)
        self.assertEqual(body["error"], "bridge_unavailable")
        self.assertIn("not valid JSON", body["detail"])

    def test_bulk_matches_single_breaker_view(self) -> None:
        self.write_state()
        code, body = self.call("stack-breakers")
        self.assertEqual(code, 200, body)
        result = body["result"]
        self.assertEqual(result["count"], 10)
        rows = result["stacks"]
        self.assertEqual(len(rows), 10)
        self.assertEqual([r["stack"] for r in rows], sorted(r["stack"] for r in rows))
        for row in rows:
            code2, body2 = self.call("stack-breaker", {"stack": row["stack"]})
            self.assertEqual(code2, 200, body2)
            self.assertEqual(row, body2["result"])

    def test_bulk_now_matches_admission_and_bad_now_is_400(self) -> None:
        self.write_state()
        code, body = self.call("stack-breakers", {"now": "2026-12-16T12:59:59Z"})
        self.assertEqual(code, 200, body)
        row = next(r for r in body["result"]["stacks"] if r["stack"] == "plan-build-ship")
        self.assertFalse(row["allowed"])
        self.assertEqual(row["state"], "open")
        self.assertEqual(row["retry_at"], "2026-12-16T13:00:00Z")

        code, body = self.call("stack-breakers", {"now": "2026-12-16T13:00:00Z"})
        self.assertEqual(code, 200, body)
        row = next(r for r in body["result"]["stacks"] if r["stack"] == "plan-build-ship")
        self.assertTrue(row["allowed"])
        self.assertTrue(row["probe"])
        self.assertEqual(row["state"], "half_open")
        self.assertIsNone(row["retry_at"])

        for bad in ("2026-12-16T12:00:00", "yesterday", "x" * 33, 123):
            with self.subTest(now=bad):
                code, body = self.call("stack-breakers", {"now": bad})
                self.assertEqual(code, 400, body)
                self.assertEqual(body["error"], "invalid_request")
        code, body = self.call("stack-breakers", [1, 2])
        self.assertEqual(code, 400)
        self.assertEqual(body["error"], "invalid_request")

    def test_bulk_empty_stacks_still_validates_now(self) -> None:
        stacks_dir = self.root / "omp-plugin" / "stacks"
        backup = self.root / "omp-plugin" / "stacks_bak"
        os.rename(stacks_dir, backup)
        stacks_dir.mkdir()
        try:
            code, body = self.call("stack-breakers", {"now": "bad"})
            self.assertEqual(code, 400, body)
            self.assertEqual(body["error"], "invalid_request")
            code, body = self.call("stack-breakers")
            self.assertEqual(code, 200, body)
            self.assertEqual(body["result"]["count"], 0)
            self.assertEqual(body["result"]["stacks"], [])
        finally:
            shutil.rmtree(stacks_dir, ignore_errors=True)
            os.rename(backup, stacks_dir)

    def test_bulk_invalid_stack_file_is_503_and_stacks_reports_errors(self) -> None:
        bad = self.root / "omp-plugin" / "stacks" / "broken.json"
        bad.write_text("{not json", encoding="utf-8")
        self.addCleanup(lambda: bad.unlink() if bad.exists() else None)
        code, body = self.call("stack-breakers")
        self.assertEqual(code, 503, body)
        self.assertEqual(body["error"], "bridge_unavailable")
        code, body = self.call("stacks")
        self.assertEqual(code, 200, body)
        self.assertFalse(body["result"]["ok"])
        self.assertTrue(body["result"]["errors"])

    def test_bulk_corrupt_state_is_503(self) -> None:
        path = self.state_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{broken", encoding="utf-8")
        code, body = self.call("stack-breakers")
        self.assertEqual(code, 503)
        self.assertEqual(body["error"], "bridge_unavailable")
        self.assertIn("not valid JSON", body["detail"])

    def test_symlinked_state_is_503(self) -> None:
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        target = Path(outside.name) / "target.json"
        target.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "stack": "plan-build-ship",
                    "state": "closed",
                    "consecutive_failures": 0,
                    "opened_at": None,
                    "trips": 0,
                    "closes": 0,
                    "last_run_at": None,
                    "last_outcome": None,
                }
            ),
            encoding="utf-8",
        )
        path = self.state_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, path)
        code, body = self.call("stack-breaker", {"stack": "plan-build-ship"})
        self.assertEqual(code, 503)
        self.assertIn("symlink", body["detail"])


class TestReadOnly(_Base):
    def snapshot(self) -> list[tuple[str, int, int]]:
        base = self.root / ".gsd"
        if not base.exists():
            return []
        return sorted((str(p.relative_to(base)), p.lstat().st_size, p.lstat().st_mtime_ns) for p in base.rglob("*"))

    def test_stack_subcommands_write_nothing(self) -> None:
        state_dir = self.root / ".gsd" / "workflow-stacks" / "review-ladder"
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "breaker.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "stack": "review-ladder",
                    "state": "closed",
                    "consecutive_failures": 0,
                    "opened_at": None,
                    "trips": 0,
                    "closes": 0,
                    "last_run_at": None,
                    "last_outcome": None,
                }
            ),
            encoding="utf-8",
        )
        before = self.snapshot()
        calls = [
            ("stacks", {}),
            ("stack-plan", {"stack": "review-ladder"}),
            ("stack-breaker", {"stack": "review-ladder"}),
            ("stack-breaker", {"stack": "review-ladder", "now": T0}),
            ("stack-breakers", {}),
            ("stack-breakers", {"now": T0}),
        ]
        for name, args in calls:
            with self.subTest(name=name, args=args):
                code, body = self.call(name, args)
                self.assertEqual(code, 200, body)
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
