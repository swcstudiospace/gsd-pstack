"""Phase 65: pool, fabric and steering subcommands over the Core bridge.

Read-only bridge subcommands served by the real Tornado app against a temp
repo (real registry + roles + stacks, stub playbooks, linked scripts).
Run: python3 -m unittest tests.test_core_bridge_pool
"""

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tornado.testing import AsyncHTTPTestCase

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stack_support import build_stack_repo  # noqa: E402

from core_app.app import make_app  # noqa: E402
from core_app.config import Config  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"
TOKEN = "t0k3n-for-tests"
ENV_KEYS = ("CORE_API_TOKEN", "CORE_CHECKPOINT_TOKEN", "CORE_AUTH_TOKEN")
SUBCOMMANDS = ("pools", "pool", "workpool-plan", "fabric", "fabric-brief",
               "steer", "steer-history", "superpowers")


def load(name):
    spec = importlib.util.spec_from_file_location(f"bp_{name}", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


wp = load("workpool_plan")
mf = load("memory_fabric")
ss = load("session_steer")


def unit(uid, tool, task=None):
    return {"id": uid, "task": task or f"{tool} subtask", "tool": tool, "verify": "true"}


ASSIGNMENT = {"goal": "ship", "units": [
    unit("a", "perf-issue"), unit("b", "refactor"), unit("c", "perf-issue"),
    unit("d", "secure-gate")]}


class _Base(AsyncHTTPTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name)
        build_stack_repo(cls.root)
        shutil.copy(REPO_ROOT / "omp-plugin" / "registry" / "swarm-roles.json",
                    cls.root / "omp-plugin" / "registry" / "swarm-roles.json")
        registry = wp.fanout.load_registry(cls.root / "omp-plugin" / "registry" / "tools.json")
        cls.registry = registry

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()
        super().tearDownClass()

    def setUp(self):
        shutil.rmtree(self.root / ".gsd", ignore_errors=True)
        env = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
        env["CORE_API_TOKEN"] = TOKEN
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()

    def get_app(self):
        return make_app(Config(host="127.0.0.1", port=0, repo_root=self.root))

    def call(self, name, args=None, headers="default"):
        if headers == "default":
            headers = {"Authorization": "Bearer " + TOKEN}
        body = json.dumps({"subcommand": name, "args": {} if args is None else args})
        resp = self.fetch("/dispatch", method="POST", body=body,
                          headers={"Content-Type": "application/json", **(headers or {})})
        return resp.code, json.loads(resp.body)

    def ok(self, name, args=None):
        code, body = self.call(name, args)
        self.assertEqual(code, 200, body)
        return body["result"]

    def persisted_pool(self, assignment=ASSIGNMENT, size=10):
        roles = wp.load_roles(self.root / "omp-plugin/registry/swarm-roles.json",
                              set(wp.fanout.tool_registry.tools_by_name(self.registry)))
        _, plan = wp.plan_pool(self.root, self.registry, assignment, size, roles)
        wp.persist(self.root, plan)
        return plan

    def tree(self):
        gsd = self.root / ".gsd"
        return sorted(str(p.relative_to(gsd)) for p in gsd.rglob("*")) if gsd.exists() else []


class TestAuth(_Base):
    def test_every_subcommand_requires_the_bearer_token(self):
        bad = ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic " + TOKEN},
               {"Authorization": TOKEN})
        for name in SUBCOMMANDS:
            for headers in bad:
                code, body = self.call(name, {"scope": "s"}, headers)
                self.assertEqual(code, 401, (name, headers, body))

    def test_fails_closed_without_a_configured_token(self):
        for key in ENV_KEYS:
            os.environ.pop(key, None)
        for name in SUBCOMMANDS:
            self.assertEqual(self.call(name, {"scope": "s"})[0], 401, name)

    def test_help_lists_the_pool_subcommands(self):
        code, body = self.call("help", {}, None)
        self.assertEqual(code, 200)
        for name in SUBCOMMANDS:
            self.assertIn(name, body["result"]["subcommands"])


class TestWorkpoolPlan(_Base):
    def test_plans_waves_roles_and_parks_without_writing(self):
        result = self.ok("workpool-plan", {"assignment": ASSIGNMENT, "pool_size": 3})
        plan = result["plan"]
        self.assertEqual(result["exit_code"], 1)
        by_id = {u["id"]: u for u in plan["units"]}
        self.assertEqual((by_id["a"]["wave"], by_id["c"]["wave"]), (1, 2))
        self.assertEqual(by_id["a"]["agent"], "a13-observability")
        self.assertEqual(by_id["b"]["agent"], "a14-maintenance")
        self.assertEqual(by_id["d"]["status"], "parked")
        self.assertEqual(plan["pool_size"], 3)
        self.assertEqual(self.tree(), [])

    def test_invalid_requests_are_400(self):
        cases = [
            {}, {"assignment": []}, {"assignment": "x"},
            {"assignment": ASSIGNMENT, "pool_size": 0},
            {"assignment": ASSIGNMENT, "pool_size": 33},
            {"assignment": ASSIGNMENT, "pool_size": True},
            {"assignment": {"goal": "g", "units": [unit("a", "no-such-tool")]}},
            {"assignment": {"goal": "g", "units": [unit(f"u{i}", "perf-issue")
                                                   for i in range(101)]}},
            {"assignment": {"goal": "g", "units": []}},
        ]
        for args in cases:
            with self.subTest(args=str(args)[:60]):
                code, body = self.call("workpool-plan", args)
                self.assertEqual(code, 400, body)
                self.assertEqual(body["error"], "invalid_request")

    def test_oversized_assignment_is_400(self):
        big = {"goal": "g" * 70000, "units": [unit("a", "perf-issue")]}
        self.assertEqual(self.call("workpool-plan", {"assignment": big})[0], 400)


class TestPools(_Base):
    def test_lists_and_reads_persisted_pools(self):
        self.assertEqual(self.ok("pools"), {"count": 0, "invalid": 0, "pools": []})
        plan = self.persisted_pool()
        listed = self.ok("pools")
        self.assertEqual(listed["count"], 1)
        row = listed["pools"][0]
        self.assertEqual((row["pool_id"], row["units"], row["waves"], row["parked"]),
                         (plan["pool_id"], 4, 2, 1))
        got = self.ok("pool", {"pool_id": plan["pool_id"]})["plan"]
        self.assertEqual(got["pool_id"], plan["pool_id"])
        self.assertEqual([u["id"] for u in got["units"]], ["a", "b", "c", "d"])

    def test_bad_missing_and_corrupt_pools(self):
        for bad in ({}, {"pool_id": "../x"}, {"pool_id": "pool-XYZ"},
                    {"pool_id": "pool-0123456789ab "}, {"pool_id": 5}):
            self.assertEqual(self.call("pool", bad)[0], 400, bad)
        code, body = self.call("pool", {"pool_id": "pool-0123456789ab"})
        self.assertEqual((code, body["error"]), (404, "pool_not_found"))
        corrupt = self.root / ".gsd" / "_pool" / "pool-aaaaaaaaaaaa"
        corrupt.mkdir(parents=True)
        (corrupt / "plan.json").write_text("{bad", encoding="utf-8")
        code, body = self.call("pool", {"pool_id": "pool-aaaaaaaaaaaa"})
        self.assertEqual((code, body["error"]), (503, "bridge_unavailable"))
        self.assertEqual(self.ok("pools")["invalid"], 1)

    def test_a_symlinked_plan_is_not_followed(self):
        plan = self.persisted_pool()
        target = self.root / "elsewhere.json"
        shutil.copy(self.root / ".gsd/_pool" / plan["pool_id"] / "plan.json", target)
        link_dir = self.root / ".gsd/_pool/pool-bbbbbbbbbbbb"
        link_dir.mkdir()
        (link_dir / "plan.json").symlink_to(target)
        self.assertEqual(self.call("pool", {"pool_id": "pool-bbbbbbbbbbbb"})[0], 404)

    def test_limit_validation(self):
        for bad in (0, 201, "x", True):
            self.assertEqual(self.call("pools", {"limit": bad})[0], 400, bad)

    def test_newest_pool_first_and_goals_are_clipped(self):
        older = self.persisted_pool({"goal": "g" * 500, "units": [unit("a", "perf-issue")]})
        newer = self.persisted_pool({"goal": "newer", "units": [unit("a", "refactor")]})
        base = (self.root / ".gsd/_pool" / older["pool_id"] / "plan.json").stat().st_mtime
        os.utime(self.root / ".gsd/_pool" / older["pool_id"] / "plan.json",
                 (base - 100, base - 100))
        rows = self.ok("pools")["pools"]
        self.assertEqual([r["pool_id"] for r in rows],
                         [newer["pool_id"], older["pool_id"]])
        self.assertEqual(len(rows[1]["goal"]), 200)
        self.assertEqual(len(self.ok("pools", {"limit": 1})["pools"]), 1)

    def test_a_plan_filed_under_the_wrong_pool_id_is_refused(self):
        plan = self.persisted_pool()
        wrong = self.root / ".gsd/_pool/pool-cccccccccccc"
        wrong.mkdir()
        shutil.copy(self.root / ".gsd/_pool" / plan["pool_id"] / "plan.json",
                    wrong / "plan.json")
        code, body = self.call("pool", {"pool_id": "pool-cccccccccccc"})
        self.assertEqual((code, body["error"]), (503, "bridge_unavailable"))


class TestFabric(_Base):
    def setUp(self):
        super().setUp()
        mf.publish(self.root, "run1", "result", "alpha failed: exit 1", unit="u1",
                   tool="perf-issue", workbooks=["pb/a.md"], status="failed")
        mf.publish(self.root, "run1", "learning", "pin the clock")
        mf.publish(self.root, "run2", "result", "refactor ok", unit="u2",
                   tool="refactor", status="ok")
        self.before = self.tree()

    def test_query_filters_and_never_writes(self):
        out = self.ok("fabric", {"scope": "run1", "tool": "perf-issue"})
        self.assertEqual([e["text"] for e in out["entries"]], ["alpha failed: exit 1"])
        self.assertEqual(self.ok("fabric", {"scope": "run1", "since": 1})["total"], 1)
        self.assertEqual(self.ok("fabric", {"scope": "run1", "limit": 1})["entries"][0]["seq"], 1)
        self.assertEqual(self.ok("fabric", {"scope": "nothing"})["total"], 0)
        self.assertEqual(self.tree(), self.before)

    def test_invalid_fabric_requests_are_400(self):
        for args in ({}, {"scope": "../x"}, {"scope": "run1", "limit": 0},
                     {"scope": "run1", "limit": 1001}, {"scope": "run1", "since": -1},
                     {"scope": "run1", "kind": 5}, {"scope": "x" * 82}):
            self.assertEqual(self.call("fabric", args)[0], 400, args)

    def test_brief_ranks_failures_for_the_tool_and_merges_scopes(self):
        out = self.ok("fabric-brief", {"scopes": ["run2", "run1"], "tool": "perf-issue",
                                         "workbooks": ["pb/a.md"]})
        self.assertEqual(out["entries"][0]["text"], "alpha failed: exit 1")
        self.assertIn("result/failed #1", out["markdown"])
        self.assertIn("refactor ok", self.ok("fabric-brief", {
            "scopes": ["run2"], "tool": "refactor"})["markdown"])
        self.assertEqual(self.tree(), self.before)

    def test_invalid_brief_requests_are_400(self):
        for args in ({}, {"scopes": []}, {"scopes": "run1"}, {"scopes": [1]},
                     {"scopes": ["s"] * 6}, {"scopes": ["../x"]},
                     {"scopes": ["run1"], "workbooks": ["/abs"]},
                     {"scopes": ["run1"], "limit": 51}):
            self.assertEqual(self.call("fabric-brief", args)[0], 400, args)


class TestSteer(_Base):
    def test_steers_a_persisted_pool_and_never_records(self):
        plan = self.persisted_pool()
        results = {"a": {"status": "failed", "attempts": 1, "reason": "exit 1"},
                   "b": {"status": "ok"}}
        before = self.tree()
        out = self.ok("steer", {"scope": "run1", "pool_id": plan["pool_id"],
                                "results": results})
        decisions = {d["unit"]: d for d in out["decisions"]}
        self.assertEqual(decisions["a"]["action"], "retry")
        self.assertTrue(decisions["a"]["fresh_worker"])
        self.assertNotEqual(decisions["a"]["worker"], 1)
        self.assertEqual(decisions["b"]["action"], "accept")
        self.assertEqual(decisions["d"]["action"], "escalate")
        self.assertEqual(out["session"]["verdict"], "continue")
        self.assertEqual(self.tree(), before)

    def test_inline_plan_overrides_and_breaker(self):
        plan = self.persisted_pool()
        out = self.ok("steer", {"scope": "run1", "plan": plan, "breaker": {"state": "open"},
                                "overrides": [{"action": "resume"}]})
        self.assertEqual(out["session"]["verdict"], "halt")
        self.assertTrue(any(d["action"] == "refused" for d in out["decisions"]))
        pin = self.ok("steer", {"scope": "run1", "plan": plan, "overrides": [
            {"action": "pin", "unit": "d", "tool": "ci-ship"},
            {"action": "pin", "unit": "a", "tool": "no-such-tool"}]})
        by = [(d["unit"], d["action"]) for d in pin["decisions"]]
        self.assertIn(("d", "repin"), by)
        self.assertIn(("a", "refused"), by)

    def test_invalid_steer_requests_are_400(self):
        plan = self.persisted_pool()
        cases = [
            {}, {"scope": "run1"}, {"scope": "run1", "pool_id": "pool-0123456789ab"},
            {"scope": "run1", "plan": plan, "pool_id": plan["pool_id"]},
            {"scope": "run1", "plan": "x"}, {"scope": "run1", "plan": []},
            {"scope": "run1", "plan": {"units": "x"}},
            {"scope": "run1", "plan": plan, "results": {"zz": {"status": "ok"}}},
            {"scope": "run1", "plan": plan, "results": []},
            {"scope": "run1", "plan": plan, "overrides": [{"action": "explode"}]},
            {"scope": "run1", "plan": plan, "policy": {"max_retries": 99}},
            {"scope": "../x", "plan": plan},
        ]
        for args in cases:
            code, body = self.call("steer", args)
            self.assertIn(code, (400, 404), (str(args)[:80], body))
            if "pool_id" in args and args["pool_id"] == "pool-0123456789ab":
                self.assertEqual(code, 404)

    def test_history_reads_recorded_decisions(self):
        plan = self.persisted_pool()
        results = {"a": {"status": "failed", "attempts": 1, "reason": "exit 1"}}
        decided = ss.steer(plan, results, scope="run9")
        ss.record(self.root, "run9", decided)
        before = self.tree()
        out = self.ok("steer-history", {"scope": "run9"})
        self.assertGreaterEqual(out["total"], 1)
        self.assertTrue(any(r["unit"] == "a" and r["data"]["action"] == "retry"
                            for r in out["decisions"]))
        self.assertEqual(self.ok("steer-history", {"scope": "run9", "unit": "zz"})["total"], 0)
        self.assertEqual(self.tree(), before)
        for args in ({}, {"scope": "../x"}, {"scope": "run9", "limit": 0}):
            self.assertEqual(self.call("steer-history", args)[0], 400, args)



class TestSuperpowers(_Base):
    OVERLAY = {
        "schema_version": 1, "enabled": True, "pack": "superpowers",
        "precedence": ["p"], "excluded": {},
        "skills": {"verify": {"audience": "worker", "iron_law": None, "directives": ["d"]},
                   "tdd": {"audience": "worker", "iron_law": None, "directives": ["d"]}},
        "always": ["verify"], "attach": {"refactor": ["tdd"]},
        "flow": [{"step": "execute", "tool": "refactor", "skills": ["tdd"]}],
    }

    def install(self, data):
        path = self.root / "omp-plugin" / "registry" / "superpowers.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        self.addCleanup(lambda: path.unlink() if path.exists() else None)

    def test_without_an_overlay_it_reports_inactive_with_a_finding(self):
        out = self.ok("superpowers")
        self.assertEqual((out["active"], out["flow"]), (False, []))
        self.assertTrue(any("missing" in f for f in out["findings"]))

    def test_missing_mapped_skills_are_dropped_with_warnings_and_nothing_is_written(self):
        self.install(self.OVERLAY)
        before = self.tree()
        out = self.ok("superpowers", {"tool": "refactor"})
        self.assertEqual(self.tree(), before)
        self.assertEqual((out["tool"], out["skills"]), ("refactor", []))
        self.assertEqual(len(out["warnings"]), 2)
        self.assertTrue(any("'tdd'" in w for w in out["warnings"]))
        self.assertTrue(any("not in the pack" in f for f in out["findings"]))

    def test_an_installed_pack_activates_it(self):
        self.install(self.OVERLAY)
        for name in ("verify", "tdd"):
            d = self.root / "superpowers" / "skills" / name
            d.mkdir(parents=True, exist_ok=True)
            (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Use when {name}\n---\n",
                                        encoding="utf-8")
            self.addCleanup(lambda p=d: shutil.rmtree(p, ignore_errors=True))
        out = self.ok("superpowers", {"tool": "refactor"})
        self.assertTrue(out["active"])
        self.assertEqual(out["skills"], ["tdd", "verify"])
        self.assertEqual(out["flow"][0]["skills"][0]["name"], "tdd")
        self.assertEqual(self.ok("superpowers", {"tool": "other"})["skills"], ["verify"])

    def test_a_malformed_overlay_is_503_overlay_invalid(self):
        self.install(dict(self.OVERLAY, enabled="yes"))
        code, body = self.call("superpowers")
        self.assertEqual((code, body["error"]), (503, "overlay_invalid"))
        self.assertIn("enabled", body.get("detail", "") + json.dumps(body))

    def test_bad_arguments_are_400(self):
        for args in ({"tool": 5}, {"tool": "x" * 60}, []):
            self.assertEqual(self.call("superpowers", args)[0], 400, args)


if __name__ == "__main__":
    unittest.main()
