"""Phase 42 addendum lane E2: `fanout-plan` over the Core bridge (read-only)."""

import importlib.util
import json
import os
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application

from core_app.app import make_app
from core_app.config import Config

REPO_ROOT = Path(__file__).resolve().parents[1]
TOKEN = "t0k3n-for-tests"
ENV_KEYS = ("CORE_API_TOKEN", "CORE_CHECKPOINT_TOKEN", "CORE_AUTH_TOKEN")


def _load_fanout() -> ModuleType:
    path = REPO_ROOT / "omp-plugin" / "scripts" / "fanout_dispatch.py"
    spec = importlib.util.spec_from_file_location("test_bridge_fanout", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _gsd_snapshot() -> list[tuple[str, int, int]]:
    """Sorted (relpath, size, mtime_ns) of every entry under REPO_ROOT/.gsd ([] if absent)."""
    base = REPO_ROOT / ".gsd"
    if not base.exists():
        return []
    entries = []
    for path in base.rglob("*"):
        st = path.lstat()
        entries.append((str(path.relative_to(base)), st.st_size, st.st_mtime_ns))
    return sorted(entries)


def _assignment(units: object, goal: str="exercise the fanout plan") -> dict[str, Any]:
    return {"goal": goal, "units": units}


class FanoutPlanTests(AsyncHTTPTestCase):
    root: Path
    fanout: ModuleType
    registry: dict[str, Any]
    bindable: list[str]

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.root = REPO_ROOT
        cls.fanout = _load_fanout()
        cls.registry = cls.fanout.load_registry(cls.fanout.DEFAULT_REGISTRY)
        # Real bindable tools: distinct names with distinct single workbooks.
        cls.bindable = []
        seen: set[str] = set()
        for tool in cls.registry["tools"]:
            probe = _assignment([{"id": "probe", "task": "do the work", "tool": tool["name"]}])
            try:
                _, payload = cls.fanout.plan(REPO_ROOT, cls.registry, probe)
            except cls.fanout.FanoutError:
                continue
            unit = payload["units"][0]
            if unit["status"] == "bound" and unit["workbook"] not in seen:
                seen.add(unit["workbook"])
                cls.bindable.append(tool["name"])
        if len(cls.bindable) < 3:
            raise AssertionError("need >=3 bindable registry tools, found %r" % cls.bindable)

    def setUp(self) -> None:
        env = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
        env["CORE_API_TOKEN"] = TOKEN
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()

    def get_app(self) -> Application:
        return make_app(Config(host="127.0.0.1", port=0, repo_root=REPO_ROOT))

    def call(self, args: object,
             headers: Mapping[str, str] | None = None) -> tuple[int, dict[str, Any]]:
        if headers is None:
            headers = {"Authorization": "Bearer " + TOKEN}
        body = json.dumps({"subcommand": "fanout-plan", "args": args})
        resp = self.fetch(
            "/dispatch",
            method="POST",
            body=body,
            headers={"Content-Type": "application/json", **headers},
        )
        return resp.code, json.loads(resp.body)

    def units(self, n: int, **extra: object) -> list[dict[str, object]]:
        return [
            {"id": "u%d" % i, "task": "do part %d" % i, "tool": self.bindable[i], **extra}
            for i in range(n)
        ]

    # (1) auth ---------------------------------------------------------
    def test_requires_bearer_token(self) -> None:
        args = {"assignment": _assignment(self.units(1))}
        for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": TOKEN}):
            code, body = self.call(args, headers)
            self.assertEqual(code, 401, (headers, body))

    def test_fails_closed_without_configured_token(self) -> None:
        for key in ENV_KEYS:
            os.environ.pop(key, None)
        code, _ = self.call({"assignment": _assignment(self.units(1))})
        self.assertEqual(code, 401)

    # (2) bound plan ---------------------------------------------------
    def test_three_units_bind(self) -> None:
        assignment = _assignment(self.units(3))
        before = _gsd_snapshot()
        code, body = self.call({"assignment": assignment})
        self.assertEqual(code, 200, body)
        self.assertEqual(_gsd_snapshot(), before)
        result = body["result"]
        self.assertEqual(result["exit_code"], 0, result)
        plan = result["plan"]
        self.assertEqual(plan["bound"], 3)
        self.assertEqual(plan["parked"], 0)
        self.assertIs(plan["would_persist"], False)
        self.assertEqual(len({u["tool"] for u in plan["units"]}), 3)
        self.assertEqual(len({u["workbook"] for u in plan["units"]}), 3)
        exit_code, direct = self.fanout.plan(REPO_ROOT, self.registry, assignment)
        self.assertEqual(result, {"exit_code": exit_code, "plan": direct})

    # (3) collision ----------------------------------------------------
    def test_same_tool_collision_parks_second_unit(self) -> None:
        tool = self.bindable[0]
        units = [
            {"id": "first", "task": "do part one", "tool": tool},
            {"id": "second", "task": "do part two", "tool": tool},
        ]
        code, body = self.call({"assignment": _assignment(units)})
        self.assertEqual(code, 200, body)
        result = body["result"]
        self.assertEqual(result["exit_code"], 1)
        first, second = result["plan"]["units"]
        self.assertEqual(first["status"], "bound")
        self.assertEqual(second["status"], "parked")
        self.assertIn("collision", second["reason"])
        self.assertEqual((result["plan"]["bound"], result["plan"]["parked"]), (1, 1))

    # (4) invalid ------------------------------------------------------
    def assert_invalid(self, args: object, *needles: str) -> None:
        code, body = self.call(args)
        self.assertEqual(code, 400, (args if len(json.dumps(args)) < 300 else "<big>", body))
        self.assertEqual(body["error"], "invalid_request")
        detail = body.get("detail", "").lower()
        self.assertTrue(
            any(n in detail for n in needles), "detail %r names none of %r" % (detail, needles)
        )

    def test_invalid_assignments(self) -> None:
        good = self.units(1)
        cases: tuple[tuple[object, tuple[str, ...]], ...] = (
            ({"assignment": "text"}, ("object",)),
            ({"assignment": 7}, ("object",)),
            ({"assignment": None}, ("assignment", "object")),
            ({"assignment": [good[0]]}, ("object",)),
            ({}, ("assignment",)),
            ({"assignment": {"units": good}}, ("goal",)),
            ({"assignment": {"goal": "  ", "units": good}}, ("goal",)),
            ({"assignment": _assignment([])}, ("units",)),
            ({"assignment": {"goal": "g"}}, ("units",)),
            ({"assignment": _assignment(good + good)}, ("duplicate",)),
            ({"assignment": _assignment([{"id": "Bad Id", "task": "x"}])}, ("id",)),
            ({"assignment": _assignment([{"id": "ok", "task": " "}])}, ("task",)),
            ({"assignment": _assignment([{"id": "ok"}])}, ("task",)),
        )
        for args, needles in cases:
            with self.subTest(args=args):
                self.assert_invalid(args, *needles)

    def test_too_many_units(self) -> None:
        units = [{"id": "u%d" % i, "task": "t"} for i in range(101)]
        self.assert_invalid({"assignment": _assignment(units)}, "100", "units", "many")

    def test_oversized_assignment(self) -> None:
        big = _assignment([{"id": "u", "task": "x" * (64 * 1024 + 1)}])
        self.assert_invalid({"assignment": big}, "64", "size", "large", "big", "bytes")

    # (5) read-only ----------------------------------------------------
    def test_verify_is_never_executed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "pwned"
            units = self.units(1, verify="touch %s" % marker)
            before = _gsd_snapshot()
            code, body = self.call({"assignment": _assignment(units)})
            self.assertEqual(code, 200, body)
            self.assertEqual(body["result"]["exit_code"], 0)
            self.assertFalse(marker.exists())
            self.assertEqual(_gsd_snapshot(), before)


if __name__ == "__main__":
    unittest.main()
