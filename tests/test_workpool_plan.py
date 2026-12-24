"""Autonomous workpool planner (v15 phase 62).

REAL planner, runner and fanout_dispatch against fixture registries in temp
repos, plus the shipped registry and Swarm roles file.
Run: python3 -m unittest tests.test_workpool_plan
"""

import copy
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Mapping
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import multiwb_support as sup  # noqa: E402

REPO = sup.REPO_ROOT
SCRIPT = REPO / "omp-plugin" / "scripts" / "workpool_plan.py"
spec = importlib.util.spec_from_file_location("workpool_plan_under_test", SCRIPT)
assert spec is not None and spec.loader is not None
wp = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = wp
spec.loader.exec_module(wp)
fd = wp.fanout


def unit(uid: str, tool: str | None = None, task: str | None = None,
         verify: object = "true") -> dict[str, Any]:
    return {"id": uid, "task": task or f"do {uid}", "tool": tool, "verify": verify}


class FixtureCase(unittest.TestCase):
    def build(self, spec_map: Mapping[str, int],
              shared: Mapping[str, str] | None = None) -> tuple[Path, dict[str, Any]]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo, registry = sup.make_repo(Path(tmp.name), spec_map)
        for name, source in (shared or {}).items():
            tool = next(t for t in registry["tools"] if t["name"] == name)
            tool["verification"]["playbooks"] = list(
                next(t for t in registry["tools"]
                     if t["name"] == source)["verification"]["playbooks"])
        return repo, registry

    def plan(self, repo: Path, registry: dict[str, Any], units: list[dict[str, Any]],
             size: object = 10,
             roles: Mapping[str, str] | None = None) -> tuple[int, dict[str, Any]]:
        result: tuple[int, dict[str, Any]] = wp.plan_pool(
            repo, registry, {"goal": "g", "units": units}, pool_size=size, roles=roles)
        return result


class SchedulingTests(FixtureCase):
    def test_distinct_subcommands_run_side_by_side_in_one_wave(self) -> None:
        repo, reg = self.build({"alpha": 1, "beta": 1, "gamma": 1})
        code, out = self.plan(repo, reg, [unit("u1", "alpha"), unit("u2", "beta"),
                                          unit("u3", "gamma")])
        self.assertEqual(code, 0)
        self.assertEqual(len(out["waves"]), 1)
        self.assertEqual(sorted(out["waves"][0]["tools"]), ["alpha", "beta", "gamma"])
        self.assertEqual(len(set(out["waves"][0]["workers"])), 3)

    def test_second_unit_of_a_subcommand_is_deferred_not_parked(self) -> None:
        repo, reg = self.build({"alpha": 1, "beta": 1})
        code, out = self.plan(repo, reg, [unit("u1", "alpha"), unit("u2", "alpha"),
                                          unit("u3", "beta")])
        self.assertEqual(code, 0)
        by_id = {u["id"]: u for u in out["units"]}
        self.assertEqual((by_id["u1"]["wave"], by_id["u2"]["wave"],
                          by_id["u3"]["wave"]), (1, 2, 1))
        self.assertIn("same-tool", by_id["u2"]["defer_reason"])
        self.assertEqual(out["parked"], 0)

    def test_pool_size_caps_a_wave_and_defers_the_rest(self) -> None:
        names = {f"tool{i}": 1 for i in range(5)}
        repo, reg = self.build(names)
        units = [unit(f"u{i}", f"tool{i}") for i in range(5)]
        _, out = self.plan(repo, reg, units, size=2)
        self.assertEqual([len(w["units"]) for w in out["waves"]], [2, 2, 1])
        by_id = {u["id"]: u for u in out["units"]}
        self.assertIn("pool-full", by_id["u2"]["defer_reason"])
        self.assertTrue(all(len(w["units"]) <= 2 for w in out["waves"]))

    def test_worker_prefers_the_one_that_already_holds_the_workbook(self) -> None:
        repo, reg = self.build({"alpha": 1, "beta": 1, "gamma": 1})
        units = [unit("u1", "alpha"), unit("u2", "beta"), unit("u3", "gamma"),
                 unit("u4", "alpha")]
        _, out = self.plan(repo, reg, units, size=3)
        by_id = {u["id"]: u for u in out["units"]}
        self.assertEqual(by_id["u4"]["wave"], 2)
        self.assertEqual(by_id["u4"]["worker"], by_id["u1"]["worker"])
        self.assertTrue(by_id["u4"]["affinity"])
        self.assertFalse(by_id["u1"]["affinity"])

    def test_affinity_beats_load_balancing(self) -> None:
        repo, reg = self.build({"alpha": 1, "beta": 1})
        units = [unit("u1", "alpha"), unit("u2", "alpha"), unit("u3", "alpha"),
                 unit("u4", "beta")]
        _, out = self.plan(repo, reg, units, size=2)
        workers = {u["id"]: u["worker"] for u in out["units"]}
        self.assertEqual(workers["u1"], workers["u2"])
        self.assertEqual(workers["u2"], workers["u3"])
        self.assertNotEqual(workers["u4"], workers["u1"])

    def test_unseen_workbook_goes_to_the_least_loaded_free_worker(self) -> None:
        waves = [[{"workbooks": ["A"]}], [{"workbooks": ["A"]}],
                 [{"workbooks": ["B"]}]]
        wp._assign_workers(waves, 2)
        self.assertEqual([w[0]["worker"] for w in waves], [1, 1, 2])
        self.assertEqual([w[0]["affinity"] for w in waves], [False, True, False])

    def test_different_subcommands_can_share_one_workbook(self) -> None:
        repo, reg = self.build({"alpha": 1, "beta": 1}, shared={"beta": "alpha"})
        _, out = self.plan(repo, reg, [unit("u1", "alpha"), unit("u2", "beta")])
        self.assertEqual(len(out["waves"]), 1)
        path = reg["tools"][0]["verification"]["playbooks"][0]
        self.assertEqual(out["shared_workbooks"], {path: ["u1", "u2"]})

    def test_multi_workbook_tool_keeps_every_leg_in_order(self) -> None:
        repo, reg = self.build({"alpha": 3, "beta": 1})
        _, out = self.plan(repo, reg, [unit("u1", "alpha", verify=["true"] * 3),
                                       unit("u2", "beta")])
        first = next(u for u in out["units"] if u["id"] == "u1")
        self.assertEqual(first["workbooks"],
                         reg["tools"][0]["verification"]["playbooks"])
        self.assertEqual(len(first["workbooks"]), 3)


class ParkingTests(FixtureCase):
    def test_unbindable_and_misshaped_units_are_parked_with_a_reason(self) -> None:
        repo, reg = self.build({"alpha": 1, "multi": 2})
        reg["tools"].append(sup.fixture_tool("bare", []))
        units = [unit("u1", "alpha"), unit("u2", "bare"),
                 unit("u3", "multi", verify="true")]
        code, out = self.plan(repo, reg, units)
        self.assertEqual(code, 1)
        by_id = {u["id"]: u for u in out["units"]}
        self.assertEqual(by_id["u2"]["status"], "parked")
        self.assertIn("no single steps-playbook leg", by_id["u2"]["reason"])
        self.assertEqual(by_id["u3"]["status"], "parked")
        self.assertIn("verify must be a list of 2", by_id["u3"]["reason"])
        for parked in ("u2", "u3"):
            self.assertIsNone(by_id[parked]["wave"])
            self.assertIsNone(by_id[parked]["worker"])
        self.assertEqual([u["id"] for w in out["assignments"]
                          for u in w["assignment"]["units"]], ["u1"])

    def test_low_confidence_free_text_is_parked_not_guessed(self) -> None:
        repo, reg = self.build({"alpha": 1})
        code, out = self.plan(repo, reg, [unit("u1", None, task="zzz qqq")])
        self.assertEqual(code, 1)
        self.assertEqual(out["units"][0]["status"], "parked")

    def test_unknown_explicit_tool_is_a_usage_error(self) -> None:
        repo, reg = self.build({"alpha": 1})
        with self.assertRaises(wp.PoolError):
            self.plan(repo, reg, [unit("u1", "nope")])

    def test_pool_size_must_be_a_bounded_integer(self) -> None:
        repo, reg = self.build({"alpha": 1})
        for bad in (0, -1, wp.POOL_MAX + 1, True, "10", 2.5):
            with self.subTest(size=bad), self.assertRaises(wp.PoolError):
                self.plan(repo, reg, [unit("u1", "alpha")], size=bad)


class PlanContractTests(FixtureCase):
    def test_plan_is_pure_and_deterministic(self) -> None:
        repo, reg = self.build({"alpha": 1, "beta": 1})
        units = [unit("u1", "alpha"), unit("u2", "beta"), unit("u3", "alpha")]
        _, first = self.plan(repo, reg, units)
        _, second = self.plan(repo, reg, copy.deepcopy(units))
        self.assertEqual(json.dumps(first, sort_keys=True),
                         json.dumps(second, sort_keys=True))
        self.assertFalse((repo / ".gsd").exists())
        self.assertIs(first["would_persist"], False)

    def test_pool_id_tracks_content(self) -> None:
        repo, reg = self.build({"alpha": 1})
        _, a = self.plan(repo, reg, [unit("u1", "alpha", task="one")])
        _, b = self.plan(repo, reg, [unit("u1", "alpha", task="two")])
        _, c = self.plan(repo, reg, [unit("u1", "alpha", task="one")], size=3)
        self.assertEqual(len({a["pool_id"], b["pool_id"], c["pool_id"]}), 3)

    def test_persist_refuses_symlinked_state_directories(self) -> None:
        repo, reg = self.build({"alpha": 1})
        _, out = self.plan(repo, reg, [unit("u1", "alpha")])
        elsewhere = repo / "outside"
        elsewhere.mkdir()
        (repo / ".gsd").symlink_to(elsewhere)
        with self.assertRaises(wp.PoolError):
            wp.persist(repo, out)
        self.assertEqual(list(elsewhere.iterdir()), [])
        (repo / ".gsd").unlink()
        (repo / ".gsd").mkdir()
        (repo / ".gsd" / wp.POOL_SUBDIR).symlink_to(elsewhere)
        with self.assertRaises(wp.PoolError):
            wp.persist(repo, out)
        (repo / ".gsd" / wp.POOL_SUBDIR).unlink()
        (repo / ".gsd" / wp.POOL_SUBDIR).mkdir()
        (repo / ".gsd" / wp.POOL_SUBDIR / out["pool_id"]).symlink_to(elsewhere)
        with self.assertRaises(wp.PoolError):
            wp.persist(repo, out)
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_each_wave_assignment_dispatches_exactly_what_was_planned(self) -> None:
        repo, reg = self.build({"alpha": 1, "beta": 2, "gamma": 1})
        units = [unit("u1", "alpha"), unit("u2", "beta", verify=["true", "true"]),
                 unit("u3", "gamma"), unit("u4", "alpha")]
        _, out = self.plan(repo, reg, units, size=2)
        planned = {u["id"]: u for u in out["units"]}
        self.assertGreaterEqual(len(out["assignments"]), 2)
        for row in out["assignments"]:
            code, fanout_plan = fd.plan(repo, reg, row["assignment"])
            self.assertEqual(code, 0, fanout_plan)
            for bound, pinned in zip(fanout_plan["units"],
                                     row["assignment"]["units"]):
                self.assertEqual(pinned["verify"], planned[pinned["id"]]["verify"])
                self.assertEqual(bound["tool"], planned[bound["id"]]["tool"])
                self.assertEqual(fd.unit_workbooks(bound),
                                 planned[bound["id"]]["workbooks"])

    def test_persist_is_idempotent_and_writes_a_file_per_wave(self) -> None:
        repo, reg = self.build({"alpha": 1})
        _, out = self.plan(repo, reg, [unit("u1", "alpha"), unit("u2", "alpha")])
        directory = wp.persist(repo, out)
        before = {p.name: p.read_bytes() for p in directory.iterdir()}
        wp.persist(repo, out)
        after = {p.name: p.read_bytes() for p in directory.iterdir()}
        self.assertEqual(before, after)
        self.assertEqual(sorted(after), ["plan.json", "wave-1.assignment.json",
                                         "wave-2.assignment.json"])
        stored = json.loads(after["plan.json"])
        self.assertIs(stored["would_persist"], True)
        self.assertEqual(stored["pool_id"], out["pool_id"])


class RolesTests(unittest.TestCase):
    def test_shipped_roles_validate_against_the_shipped_registry(self) -> None:
        registry = fd.load_registry(fd.DEFAULT_REGISTRY)
        names = set(fd.tool_registry.tools_by_name(registry))
        mapping = wp.load_roles(wp.DEFAULT_ROLES, names)
        self.assertTrue(mapping)
        self.assertTrue(set(mapping.values()) <= set(wp.ROSTER))

    def test_roles_reject_bad_documents(self) -> None:
        names = {"alpha"}
        good = {"schema_version": 1, "default_agent": "task",
                "tools": {"alpha": "a05-backend"}}
        self.assertEqual(wp.validate_roles(good, names), {"alpha": "a05-backend"})
        bad = [
            [],
            dict(good, extra=1),
            dict(good, schema_version=2),
            dict(good, schema_version=True),
            dict(good, default_agent="a05-backend"),
            dict(good, tools=[]),
            dict(good, tools={"ghost": "a05-backend"}),
            dict(good, tools={"alpha": "a99-nobody"}),
        ]
        for document in bad:
            with self.subTest(document=document), self.assertRaises(wp.PoolError):
                wp.validate_roles(document, names)

    def test_non_string_agent_values_are_a_pool_error_not_a_crash(self) -> None:
        base = {"schema_version": 1, "default_agent": "task"}
        for value in (["a05-backend"], {"a": 1}, 5, None, True, 1.5):
            with self.subTest(value=value), self.assertRaises(wp.PoolError):
                wp.validate_roles(dict(base, tools={"alpha": value}), {"alpha"})

    def test_agent_hint_follows_roles_and_defaults_to_task(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo, reg = sup.make_repo(Path(tmp.name), {"alpha": 1, "beta": 1})
        _, out = wp.plan_pool(repo, reg, {"goal": "g", "units": [
            unit("u1", "alpha"), unit("u2", "beta")]},
            roles={"alpha": "a09-reviewer"})
        agents = {u["id"]: u["agent"] for u in out["units"]}
        self.assertEqual(agents, {"u1": "a09-reviewer", "u2": "task"})


class RealRegistryTests(unittest.TestCase):
    def test_ten_subagents_use_ten_different_subcommands_and_workbooks(self) -> None:
        tools = ["investigate", "perf-issue", "refactor", "ralph-debug",
                 "trace-forensics", "runtime-forensics", "watch-pr", "ci-ship",
                 "design-eval", "visual-parity"]
        units = [unit(f"w{i}", t, task=f"{t} subtask") for i, t in enumerate(tools)]
        units += [unit("w10", "perf-issue"), unit("w11", "refactor")]
        registry = fd.load_registry(fd.DEFAULT_REGISTRY)
        roles = wp.load_roles(wp.DEFAULT_ROLES,
                              set(fd.tool_registry.tools_by_name(registry)))
        code, out = wp.plan_pool(REPO, registry, {"goal": "g", "units": units},
                                 roles=roles)
        self.assertEqual(code, 0, out["units"])
        self.assertEqual([len(w["units"]) for w in out["waves"]], [10, 2])
        first = [u for u in out["units"] if u["wave"] == 1]
        self.assertEqual(len({u["tool"] for u in first}), 10)
        self.assertEqual(len({tuple(u["workbooks"]) for u in first}), 10)
        self.assertEqual(len({u["worker"] for u in first}), 10)
        repeat = {u["id"]: u for u in out["units"]}
        self.assertTrue(repeat["w10"]["affinity"] and repeat["w11"]["affinity"])
        self.assertEqual(repeat["w10"]["worker"], repeat["w1"]["worker"])
        self.assertEqual(repeat["w0"]["agent"], "a03-architect")


class CliTests(unittest.TestCase):
    def run_cli(self, *argv: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPT), *argv], cwd=REPO,
                              input=stdin, capture_output=True, text=True)

    def test_plan_from_stdin_exit_codes_and_persist(self) -> None:
        body = json.dumps({"goal": "g", "units": [
            unit("a", "perf-issue"), unit("b", "refactor")]})
        proc = self.run_cli("plan", "--assignment", "-", stdin=body)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["bound"], 2)
        parked = json.dumps({"goal": "g", "units": [unit("a", "secure-gate")]})
        self.assertEqual(self.run_cli("plan", "--assignment", "-",
                                      stdin=parked).returncode, 1)
        for argv in (("plan", "--assignment", "-", "--pool-size", "0"),
                     ("plan", "--assignment", "/no/such/file"), ()):
            self.assertEqual(self.run_cli(*argv, stdin=body).returncode, 2, argv)
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "plugins").symlink_to(REPO / "plugins")
            proc = self.run_cli("plan", "--assignment", "-", "--repo", str(repo),
                                "--persist", stdin=body)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            pool_id = json.loads(proc.stdout)["pool_id"]
            self.assertTrue((repo / ".gsd" / "_pool" / pool_id / "plan.json").is_file())

    def test_a_malformed_roles_file_exits_2(self) -> None:
        body = json.dumps({"goal": "g", "units": [unit("a", "perf-issue")]})
        with tempfile.TemporaryDirectory() as tmp:
            roles = Path(tmp) / "roles.json"
            roles.write_text(json.dumps({"schema_version": 1, "default_agent": "task",
                                         "tools": {"perf-issue": ["a05-backend"]}}),
                             encoding="utf-8")
            proc = self.run_cli("plan", "--assignment", "-", "--roles", str(roles),
                                stdin=body)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("error", proc.stderr)

    def test_self_test_passes(self) -> None:
        buffer, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(buffer), redirect_stderr(errors):
            self.assertEqual(wp.self_test(), 0)
        self.assertIn("self-test OK", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
