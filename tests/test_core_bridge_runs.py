"""Phase 42 core bridge: the read-only run subcommands over /dispatch.

Covers ``runs``, ``run-tree``, ``events`` and ``trace`` (contract in
``.planning/phases/42-core-bridge/PLAN.md``) against real event logs written
with ``omp-plugin/scripts/dispatch_events.emit``.

Run: python3 -m unittest tests.test_core_bridge_runs
"""

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application

from core_app.app import make_app
from core_app.config import Config

REPO = Path(__file__).resolve().parents[1]
TOKEN = "t0k3n-for-tests"
RUN_A = "fanout-20261216T000000Z-aaaaaa"
RUN_B = "fanout-20261216T000000Z-zzzzzz"
RUN_C = "fanout-20261216T000000Z-cccccc"
MARKER = "SECRET-OUTSIDE-CONTENT"


def _load_events_lib() -> ModuleType:
    path = REPO / "omp-plugin" / "scripts" / "dispatch_events.py"
    spec = importlib.util.spec_from_file_location("p42_runs_test_dispatch_events", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class BridgeRunsTestCase(AsyncHTTPTestCase):
    _tmp: tempfile.TemporaryDirectory[str]
    root: Path
    outside: Path
    lib: ModuleType

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name) / "repo"
        cls.root.mkdir()
        os.symlink(REPO / "omp-plugin", cls.root / "omp-plugin")
        cls.outside = Path(cls._tmp.name) / "outside.jsonl"
        cls.outside.write_text(json.dumps({"seq": 1, "marker": MARKER}) + "\n")
        cls.lib = _load_events_lib()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()
        super().tearDownClass()

    def setUp(self) -> None:
        env = mock.patch.dict(os.environ, {"CORE_API_TOKEN": TOKEN})
        env.start()
        self.addCleanup(env.stop)
        for name in ("CORE_CHECKPOINT_TOKEN", "CORE_AUTH_TOKEN"):
            os.environ.pop(name, None)
        shutil.rmtree(self.root / ".gsd", ignore_errors=True)
        super().setUp()

    def get_app(self) -> Application:
        return make_app(Config(host="127.0.0.1", port=0, repo_root=self.root))

    # -- helpers ---------------------------------------------------------

    def call(self, name: str, args: dict[str, Any] | None = None) -> tuple[int, dict[str, Any], bytes]:
        body: dict[str, Any] = {"subcommand": name}
        if args is not None:
            body["args"] = args
        response = self.fetch(
            "/dispatch",
            method="POST",
            body=json.dumps(body),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN},
            raise_error=False,
        )
        return response.code, json.loads(response.body.decode("utf-8")), response.body

    def ok(self, name: str, args: dict[str, Any] | None = None) -> Any:
        code, body, _ = self.call(name, args)
        self.assertEqual(code, 200, body)
        self.assertEqual(body["subcommand"], name)
        return body["result"]

    def emit(self, run_id: str, type_: str, **fields: object) -> None:
        self.assertTrue(self.lib.emit(self.root, run_id, type_, **fields), (type_, fields))

    def emit_run(self, run_id: str, units: int = 3) -> int:
        """run.started + one bound/started/finish triple per unit (the last fails) + run.finished.

        Returns the number of events written.
        """
        self.emit(run_id, "run.started", detail={"units": units})
        for i in range(1, units + 1):
            unit = "u%d" % i
            self.emit(run_id, "unit.bound", unit_id=unit, subcommand="plan")
            self.emit(run_id, "unit.started", unit_id=unit)
            if i == units:
                self.emit(run_id, "unit.failed", unit_id=unit, error={"code": "unit-failed", "summary": "boom"})
            else:
                self.emit(run_id, "unit.succeeded", unit_id=unit, duration_ms=5)
        self.emit(run_id, "run.finished", detail={"succeeded": units - 1, "failed": 1, "parked": 0, "pending": 0})
        return 3 * units + 2

    def touch(self, run_id: str, seconds: int) -> None:
        path = self.root / ".gsd" / "_events" / (run_id + ".jsonl")
        os.utime(path, ns=(seconds * 10**9, seconds * 10**9))

    def symlink_run(self, run_id: str) -> None:
        directory = self.root / ".gsd" / "_events"
        directory.mkdir(parents=True, exist_ok=True)
        os.symlink(self.outside, directory / (run_id + ".jsonl"))


BAD_RUN_IDS = ["../x", "/etc/passwd", "a\x00b", "", "x" * 300, "..", "a/b"]


class TestRuns(BridgeRunsTestCase):
    def test_empty_repo(self) -> None:
        self.assertEqual(self.ok("runs"), {"runs": [], "latest": None})

    def test_newest_first_by_mtime_and_limit(self) -> None:
        self.emit_run(RUN_B, units=1)  # name sorts after RUN_A but is older
        self.emit_run(RUN_A, units=1)
        self.touch(RUN_B, 1000)
        self.touch(RUN_A, 2000)
        result = self.ok("runs")
        self.assertEqual([r["run_id"] for r in result["runs"]], [RUN_A, RUN_B])
        self.assertEqual(result["latest"], RUN_A)
        limited = self.ok("runs", {"limit": 1})
        self.assertEqual([r["run_id"] for r in limited["runs"]], [RUN_A])
        self.assertEqual(limited["latest"], RUN_A)

    def test_invalid_limit_is_400(self) -> None:
        for limit in (0, 201, True, "5", -1, 1.5):
            code, body, _ = self.call("runs", {"limit": limit})
            self.assertEqual(code, 400, limit)
            self.assertEqual(body["error"], "invalid_request")

    def test_symlinked_log_is_not_listed(self) -> None:
        self.emit_run(RUN_A, units=1)
        self.symlink_run(RUN_B)
        self.touch(RUN_A, 1000)
        self.assertEqual([r["run_id"] for r in self.ok("runs")["runs"]], [RUN_A])


class TestRunTree(BridgeRunsTestCase):
    def test_latest_when_run_id_omitted(self) -> None:
        self.emit_run(RUN_A, units=2)
        self.emit_run(RUN_C, units=3)
        self.touch(RUN_A, 1000)
        self.touch(RUN_C, 2000)
        result = self.ok("run-tree")
        self.assertEqual(result["run_id"], RUN_C)
        self.assertEqual(result, self.ok("run-tree", {"run_id": RUN_C}))

    def test_model_matches_emitted_events(self) -> None:
        self.emit_run(RUN_A, units=3)
        result = self.ok("run-tree", {"run_id": RUN_A})
        self.assertEqual({"run_id", "state", "model", "tree"} - set(result), set())
        model = result["model"]
        self.assertEqual(result["state"], model["state"])
        self.assertIn(model["state"], self.lib.STATES)
        self.assertNotEqual(model["state"], "empty")
        self.assertEqual(model["run_id"], RUN_A)
        self.assertEqual(model["events_seen"], 11)
        self.assertEqual(model["counts"]["succeeded"], 2)
        self.assertEqual(model["counts"]["failed"], 1)
        self.assertEqual(model["counts"]["running"], 0)
        self.assertEqual(len(model["units"]), 3)
        self.assertEqual(
            {u["unit_id"]: u["status"] for u in model["units"]}, {"u1": "succeeded", "u2": "succeeded", "u3": "failed"}
        )
        self.assertTrue(result["tree"])

    def test_no_runs_and_unknown_run_are_404(self) -> None:
        code, body, _ = self.call("run-tree")
        self.assertEqual((code, body["error"]), (404, "run_not_found"))
        self.emit_run(RUN_A, units=1)
        code, body, _ = self.call("run-tree", {"run_id": RUN_C})
        self.assertEqual((code, body["error"]), (404, "run_not_found"))

    def test_malformed_ids_never_succeed(self) -> None:
        for sub in ("run-tree", "events"):
            for bad in BAD_RUN_IDS + [5, ["a"], {"a": 1}]:
                code, body, _ = self.call(sub, {"run_id": bad})
                self.assertIn(code, (400, 404), (sub, bad))
                self.assertIn("error", body)

    def test_symlinked_log_is_404_and_never_read(self) -> None:
        self.symlink_run(RUN_A)
        for sub in ("run-tree", "events"):
            code, body, raw = self.call(sub, {"run_id": RUN_A})
            self.assertEqual((code, body["error"]), (404, "run_not_found"), sub)
            self.assertNotIn(MARKER.encode(), raw)


class TestEvents(BridgeRunsTestCase):
    def test_run_id_required(self) -> None:
        code, body, _ = self.call("events")
        self.assertEqual((code, body["error"]), (400, "invalid_request"))
        code, _, _ = self.call("events", {"run_id": None, "limit": 5})
        self.assertEqual(code, 400)

    def test_unknown_run_is_404(self) -> None:
        code, body, _ = self.call("events", {"run_id": RUN_A})
        self.assertEqual((code, body["error"]), (404, "run_not_found"))

    def test_paging_reconstructs_full_ordered_log(self) -> None:
        total = self.emit_run(RUN_A, units=3)
        full = self.ok("events", {"run_id": RUN_A, "limit": 500})
        self.assertEqual([e["seq"] for e in full["events"]], list(range(1, total + 1)))
        self.assertFalse(full["truncated"])
        self.assertEqual(full["next_since"], total)
        seen, since, pages = [], 0, 0
        while True:
            page = self.ok("events", {"run_id": RUN_A, "since": since, "limit": 4})
            pages += 1
            self.assertLessEqual(len(page["events"]), 4)
            self.assertTrue(all(e["seq"] > since for e in page["events"]))
            seen.extend(page["events"])
            if not page["truncated"]:
                break
            self.assertEqual(len(page["events"]), 4)
            self.assertGreater(page["next_since"], since)
            since = page["next_since"]
            self.assertLess(pages, 20)
        self.assertEqual(pages, 3)
        self.assertEqual(seen, full["events"])
        self.assertEqual(len({e["event_id"] for e in seen}), total)

    def test_truncated_only_when_more_remain(self) -> None:
        total = self.emit_run(RUN_A, units=1)
        exact = self.ok("events", {"run_id": RUN_A, "limit": total})
        self.assertFalse(exact["truncated"])
        short = self.ok("events", {"run_id": RUN_A, "limit": total - 1})
        self.assertTrue(short["truncated"])
        self.assertEqual(short["next_since"], total - 1)

    def test_since_beyond_last_seq_is_empty(self) -> None:
        total = self.emit_run(RUN_A, units=1)
        for since in (total, total + 100):
            page = self.ok("events", {"run_id": RUN_A, "since": since})
            self.assertEqual(page["events"], [])
            self.assertEqual(page["next_since"], since)
            self.assertFalse(page["truncated"])

    def test_invalid_limit_and_since_are_400(self) -> None:
        self.emit_run(RUN_A, units=1)
        for key, value in (
            ("limit", 0),
            ("limit", 501),
            ("limit", True),
            ("limit", "5"),
            ("since", -1),
            ("since", True),
            ("since", "1"),
            ("since", 1.5),
        ):
            code, body, _ = self.call("events", {"run_id": RUN_A, key: value})
            self.assertEqual(code, 400, (key, value))
            self.assertEqual(body["error"], "invalid_request")


class TestTrace(BridgeRunsTestCase):
    def test_trace_returns_schema_versioned_object(self) -> None:
        result = self.ok("trace")
        self.assertIsInstance(result, dict)
        self.assertIn("schema_version", result)
        self.assertIsInstance(self.ok("trace", {}), dict)

    def test_limit_bounds(self) -> None:
        for limit in (0, 201, True, "5", -1):
            code, body, _ = self.call("trace", {"limit": limit})
            self.assertEqual(code, 400, limit)
            self.assertEqual(body["error"], "invalid_request")
        for limit in (1, 200):
            self.assertIn("schema_version", self.ok("trace", {"limit": limit}))

    def test_caller_paths_are_ignored(self) -> None:
        plain = self.ok("trace")
        for extra in (
            {"manifests": ["/etc/passwd"]},
            {"manifest": "/etc/passwd"},
            {"repo": "/etc", "path": "/etc/passwd"},
        ):
            code, body, raw = self.call("trace", extra)
            self.assertEqual(code, 200, extra)
            self.assertEqual(body["result"], plain)
            self.assertNotIn(b"root:", raw)


if __name__ == "__main__":
    unittest.main()
