"""Stdlib unittest suite for omp-plugin/scripts/ralph_milestone.py.

Import by path via importlib. All state lives in TemporaryDirectory;
no network, no writes outside temp dirs.
Run: python3 -m unittest discover -s tests
"""

import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "ralph_milestone.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ralph_milestone_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ralph = _load()


class RalphCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)

    def repo(self, name: str = "repo") -> str:
        return str(self.base / name)


class TestInitStepCompleteSequence(RalphCase):
    def test_full_sequence_to_complete(self) -> None:
        repo = self.repo()
        code, state = ralph.init_state(repo, "m1", "ship v1", ["a", "b", "c"])
        self.assertEqual(code, ralph.EXIT_OK)
        expected_hash = hashlib.sha256("m1ship v1".encode("utf-8")).hexdigest()[:12]
        self.assertEqual(state["plan_hash"], expected_hash)
        self.assertEqual(state["max_total"], 50)
        self.assertEqual(state["stall_limit"], 2)
        self.assertEqual(state["pointer"], 0)
        self.assertEqual(state["iteration"], 1)

        code, payload = ralph.step_state(repo)
        self.assertEqual((code, payload["next_unit"], payload["remaining"]), (0, "a", 3))
        self.assertEqual(payload["status"], "NEXT")

        code, payload = ralph.complete_state(repo)
        self.assertEqual(code, 0)
        self.assertEqual(payload["completed_unit"], "a")
        self.assertEqual(payload["iteration"], 2)
        self.assertEqual(payload["stall"], 0)

        code, payload = ralph.step_state(repo)
        self.assertEqual((code, payload["next_unit"]), (0, "b"))

        code, payload = ralph.complete_state(repo)
        self.assertEqual(payload["completed_unit"], "b")

        code, payload = ralph.step_state(repo)
        self.assertEqual((code, payload["next_unit"], payload["remaining"]), (0, "c", 1))

        code, payload = ralph.complete_state(repo)
        self.assertEqual(payload["completed_unit"], "c")
        self.assertEqual(payload["status"], "COMPLETE")

        code, payload = ralph.step_state(repo)
        self.assertEqual(code, ralph.EXIT_COMPLETE)
        self.assertEqual(payload["status"], "COMPLETE")
        self.assertEqual(payload["remaining"], 0)
        self.assertIsNone(payload["next_unit"])

    def test_complete_after_terminal_is_idempotent_complete(self) -> None:
        repo = self.repo()
        ralph.init_state(repo, "m1", "goal", ["only"])
        ralph.complete_state(repo)
        code, payload = ralph.complete_state(repo)
        self.assertEqual(code, ralph.EXIT_COMPLETE)
        self.assertEqual(payload["status"], "COMPLETE")
        _, state = ralph.status_state(repo)
        self.assertEqual(state["completed"], ["only"])
        self.assertEqual(state["pointer"], 1)

    def test_plan_hash_deterministic_and_goal_bound(self) -> None:
        _, s1 = ralph.init_state(self.repo("r1"), "m1", "ship v1", ["a"])
        _, s2 = ralph.init_state(self.repo("r2"), "m1", "ship v1", ["a", "b"])
        self.assertEqual(s1["plan_hash"], s2["plan_hash"])
        _, s3 = ralph.init_state(self.repo("r3"), "m1", "ship v2", ["a"])
        self.assertNotEqual(s1["plan_hash"], s3["plan_hash"])

    def test_resume_key_format_and_stability(self) -> None:
        repo = self.repo()
        _, state = ralph.init_state(repo, "m1", "ship v1", ["a", "b"])
        expected = state["plan_hash"]
        _, step1 = ralph.step_state(repo)
        self.assertEqual(step1["resume_key"], f"{expected}:{step1['iteration']}")
        _, status = ralph.status_state(repo)
        self.assertEqual(status["resume_key"], step1["resume_key"])
        ralph.complete_state(repo)
        _, step2 = ralph.step_state(repo)
        self.assertNotEqual(step2["resume_key"], step1["resume_key"])
        self.assertEqual(step2["resume_key"], f"{expected}:{step2['iteration']}")

    def test_save_load_roundtrip_and_helpers(self) -> None:
        repo = self.repo()
        state = {
            "milestone_id": "m",
            "goal": "g",
            "plan_hash": "abc123",
            "units": ["x", "y"],
            "completed": ["x"],
            "pointer": 1,
            "iteration": 2,
            "max_total": 50,
            "stall_limit": 2,
            "stall": 0,
            "status": "active",
            "resume_key": "abc123:2",
        }
        ralph.save_state(repo, state)
        self.assertEqual(ralph.load_state(repo), state)
        self.assertTrue(ralph.state_path(repo).is_file())
        self.assertEqual(ralph.next_unit(state), "y")
        self.assertEqual(ralph.remaining_count(state), 1)
        done = dict(state, pointer=2)
        self.assertIsNone(ralph.next_unit(done))
        self.assertEqual(ralph.remaining_count(done), 0)
        self.assertEqual(ralph.plan_hash_for("m1", "ship v1"), hashlib.sha256(b"m1ship v1").hexdigest()[:12])
        self.assertEqual(ralph.resume_key_for("abc123", 7), "abc123:7")


class TestStallAndCap(RalphCase):
    def test_stall_blocks_with_stable_resume_key_then_recovers(self) -> None:
        repo = self.repo()
        ralph.init_state(repo, "m2", "goal two", ["a", "b"])
        code, first = ralph.step_state(repo)
        self.assertEqual(code, ralph.EXIT_OK)
        code, blocked = ralph.step_state(repo)
        self.assertEqual(code, ralph.EXIT_BLOCKED)
        self.assertEqual(blocked["status"], "BLOCKED")
        self.assertEqual(blocked["reason"], "stall")
        self.assertEqual(blocked["resume_key"], first["resume_key"])
        self.assertEqual(blocked["stall"], 2)
        self.assertEqual(blocked["stall_limit"], 2)
        self.assertEqual(blocked["hitl"]["needs"], "human-approval")
        self.assertEqual(blocked["hitl"]["action"], "yield")
        self.assertEqual(blocked["hitl"]["resume_key"], blocked["resume_key"])

        code, recovered = ralph.complete_state(repo)
        self.assertEqual((code, recovered["completed_unit"]), (0, "a"))
        code, nxt = ralph.step_state(repo)
        self.assertEqual((code, nxt["next_unit"]), (0, "b"))

    def test_stall_limit_one_blocks_on_first_step(self) -> None:
        repo = self.repo()
        ralph.init_state(repo, "m", "goal", ["a"], stall_limit=1)
        code, payload = ralph.step_state(repo)
        self.assertEqual(code, ralph.EXIT_BLOCKED)
        self.assertEqual(payload["reason"], "stall")

    def test_cap_blocks_step_and_complete(self) -> None:
        repo = self.repo()
        ralph.init_state(repo, "m3", "goal three", ["a", "b", "c"], max_total=2)
        ralph.step_state(repo)
        ralph.complete_state(repo)
        ralph.step_state(repo)
        ralph.complete_state(repo)
        code, payload = ralph.step_state(repo)
        self.assertEqual(code, ralph.EXIT_BLOCKED)
        self.assertEqual(payload["status"], "BLOCKED")
        self.assertEqual(payload["reason"], "cap")
        self.assertEqual(payload["max_total"], 2)
        self.assertEqual(payload["hitl"]["needs"], "human-approval")

        code, payload2 = ralph.complete_state(repo)
        self.assertEqual(code, ralph.EXIT_BLOCKED)
        self.assertEqual(payload2["reason"], "cap")


class TestExplicitErrors(RalphCase):
    def test_missing_state_raises_state_error_everywhere(self) -> None:
        repo = self.repo("empty")
        for fn in (ralph.load_state, ralph.step_state, ralph.complete_state, ralph.status_state):
            with self.subTest(fn=fn.__name__):
                with self.assertRaises(ralph.StateError) as ctx:
                    fn(repo)
                self.assertIn("missing state", str(ctx.exception))

    def test_corrupt_state_raises_state_error(self) -> None:
        repo = Path(self.repo("corrupt"))
        path = ralph.state_path(repo)
        path.parent.mkdir(parents=True)
        path.write_text("not json\n", encoding="utf-8")
        with self.assertRaises(ralph.StateError) as ctx:
            ralph.load_state(repo)
        self.assertIn("unreadable state", str(ctx.exception))

    def test_non_dict_and_incomplete_state_raise_state_error(self) -> None:
        repo = Path(self.repo("liststate"))
        path = ralph.state_path(repo)
        path.parent.mkdir(parents=True)
        path.write_text("[1, 2]\n", encoding="utf-8")
        with self.assertRaises(ralph.StateError):
            ralph.load_state(repo)
        path.write_text('{"milestone_id": "m"}\n', encoding="utf-8")
        with self.assertRaises(ralph.StateError) as ctx:
            ralph.load_state(repo)
        self.assertIn("incomplete state", str(ctx.exception))

    def test_empty_milestone_id_and_goal_raise_state_error(self) -> None:
        repo = self.repo()
        for bad in ("", "   "):
            with self.subTest(milestone_id=repr(bad)):
                with self.assertRaises(ralph.StateError) as ctx:
                    ralph.init_state(repo, bad, "goal", ["a"])
                self.assertIn("milestone-id must not be empty", str(ctx.exception))
        for bad in ("", "  "):
            with self.subTest(goal=repr(bad)):
                with self.assertRaises(ralph.StateError) as ctx:
                    ralph.init_state(repo, "m1", bad, ["a"])
                self.assertIn("goal must not be empty", str(ctx.exception))

    def test_empty_units_raises_state_error(self) -> None:
        with self.assertRaises(ralph.StateError) as ctx:
            ralph.init_state(self.repo(), "m1", "goal", [])
        self.assertIn("at least one --unit is required", str(ctx.exception))

    def test_max_total_below_one_raises_state_error(self) -> None:
        for bad in (0, -1):
            with self.subTest(max_total=bad):
                with self.assertRaises(ralph.StateError) as ctx:
                    ralph.init_state(self.repo(), "m1", "goal", ["a"], max_total=bad)
                self.assertIn("max-total must be at least 1", str(ctx.exception))

    def test_stall_limit_below_one_raises_state_error(self) -> None:
        with self.assertRaises(ralph.StateError) as ctx:
            ralph.init_state(self.repo(), "m1", "goal", ["a"], stall_limit=0)
        self.assertIn("stall-limit must be at least 1", str(ctx.exception))

    def test_invalid_init_writes_no_state_file(self) -> None:
        repo = self.repo("never")
        with self.assertRaises(ralph.StateError):
            ralph.init_state(repo, "", "goal", ["a"])
        self.assertFalse(ralph.state_path(repo).exists())


class TestMainCli(RalphCase):
    def test_init_step_complete_via_main(self) -> None:
        repo = self.repo()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ralph.main(
                [
                    "init",
                    "--repo",
                    repo,
                    "--milestone-id",
                    "m1",
                    "--goal",
                    "ship v1",
                    "--unit",
                    "a",
                    "--unit",
                    "b",
                ]
            )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["milestone_id"], "m1")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ralph.main(["step", "--repo", repo])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["next_unit"], "a")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ralph.main(["complete", "--repo", repo])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["completed_unit"], "a")

    def test_main_missing_state_exit_2_with_error_json(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = ralph.main(["step", "--repo", self.repo("empty")])
        self.assertEqual(code, ralph.EXIT_USAGE)
        payload = json.loads(err.getvalue())
        self.assertEqual(payload["status"], "error")
        self.assertEqual(payload["error"], "missing-state")

    def test_main_no_command_exit_2(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ralph.main([]), ralph.EXIT_USAGE)

    def test_self_test_returns_0(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ralph.self_test(), 0)


if __name__ == "__main__":
    unittest.main()
