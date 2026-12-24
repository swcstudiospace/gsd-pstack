"""Stdlib unittest suite for omp-plugin/scripts/thermo_slots.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
no network, no review execution, no writes outside temp dirs.
Run: python3 -m pytest tests/test_thermo_slots.py
     (or python3 -m unittest tests.test_thermo_slots)
"""

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "thermo_slots.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("thermo_slots_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


thermo_slots = _load()

REQUEST = {"branch_ref": "feat/fixture", "scope_paths": ["src/a.py", "src/b.py"]}


class ThermoSlotsCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.write("src/a.py", "a = 1\n")
        self.write("src/b.py", "b = 2\n")

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_main(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = thermo_slots.main(argv)
        return code, out.getvalue(), err.getvalue()


class TestValidPlan(ThermoSlotsCase):
    def test_covers_all_three_rubrics_exactly_once(self) -> None:
        plan = thermo_slots.build_slot_plan(REQUEST, self.root)
        rubrics = [slot["rubric"] for slot in plan["slots"]]
        self.assertEqual(rubrics, ["correctness", "security", "maintainability"])
        self.assertEqual(len(set(rubrics)), 3)

    def test_slot_surfaces_and_assignees_follow_thermos_skills(self) -> None:
        plan = thermo_slots.build_slot_plan(REQUEST, self.root)
        by_rubric = {slot["rubric"]: slot for slot in plan["slots"]}
        self.assertEqual(
            by_rubric["correctness"]["surface"],
            "plugins/thermos/skills/thermo-nuclear-review/SKILL.md",
        )
        self.assertEqual(
            by_rubric["security"]["surface"],
            by_rubric["correctness"]["surface"],
        )
        self.assertEqual(
            by_rubric["correctness"]["assignee_kind"],
            "thermo-nuclear-review-subagent",
        )
        self.assertEqual(
            by_rubric["maintainability"]["surface"],
            "plugins/thermos/skills/"
            "thermo-nuclear-code-quality-review/SKILL.md",
        )
        self.assertEqual(
            by_rubric["maintainability"]["assignee_kind"],
            "thermo-nuclear-code-quality-review-subagent",
        )

    def test_packet_refs_distinct_and_verdict_ref_is_tsv(self) -> None:
        plan = thermo_slots.build_slot_plan(REQUEST, self.root)
        refs = [slot["packet_ref"] for slot in plan["slots"]]
        self.assertEqual(len(set(refs)), 3)
        for slot, ref in zip(plan["slots"], refs):
            self.assertTrue(ref.startswith(f"thermo-slots/{slot['rubric']}:"))
        self.assertTrue(plan["verdict_tsv_ref"].endswith(".tsv"))
        self.assertNotIn("findings", plan)

    def test_deterministic_and_scope_order_insensitive(self) -> None:
        first = thermo_slots.build_slot_plan(REQUEST, self.root)
        second = thermo_slots.build_slot_plan(
            {"branch_ref": "feat/fixture", "scope_paths": ["src/b.py", "src/a.py"]},
            self.root,
        )
        self.assertEqual(first, second)
        self.assertEqual(json.loads(json.dumps(first)), first)

    def test_duplicate_scope_paths_do_not_change_plan(self) -> None:
        plan = thermo_slots.build_slot_plan(
            {
                "branch_ref": "feat/fixture",
                "scope_paths": ["src/a.py", "src/a.py", "src/b.py", "src/b.py"],
            },
            self.root,
        )
        self.assertEqual(plan, thermo_slots.build_slot_plan(REQUEST, self.root))

    def test_branch_ref_changes_refs(self) -> None:
        other = thermo_slots.build_slot_plan(
            dict(REQUEST, branch_ref="feat/other"), self.root
        )
        base = thermo_slots.build_slot_plan(REQUEST, self.root)
        self.assertNotEqual(other["verdict_tsv_ref"], base["verdict_tsv_ref"])
        self.assertNotEqual(
            [s["packet_ref"] for s in other["slots"]],
            [s["packet_ref"] for s in base["slots"]],
        )


class TestFailClosed(ThermoSlotsCase):
    def test_missing_path_empties_slots_with_finding(self) -> None:
        plan = thermo_slots.build_slot_plan(
            {"branch_ref": "feat/fixture", "scope_paths": ["src/a.py", "src/gone.py"]},
            self.root,
        )
        self.assertEqual(plan["slots"], [])
        self.assertIsNone(plan["verdict_tsv_ref"])
        self.assertEqual(
            plan["findings"],
            [
                {
                    "id": "thermo/scope-missing",
                    "summary": "scope path does not resolve to a file: src/gone.py",
                    "refs": ["src/gone.py"],
                }
            ],
        )

    def test_all_missing_paths_named_sorted(self) -> None:
        plan = thermo_slots.build_slot_plan(
            {
                "branch_ref": "feat/fixture",
                "scope_paths": ["z-gone.py", "a-gone.py"],
            },
            self.root,
        )
        self.assertEqual(plan["slots"], [])
        self.assertEqual(plan["findings"][0]["refs"], ["a-gone.py", "z-gone.py"])

    def test_empty_scope_fails_closed(self) -> None:
        plan = thermo_slots.build_slot_plan(
            {"branch_ref": "feat/fixture", "scope_paths": []}, self.root
        )
        self.assertEqual(plan["slots"], [])
        self.assertIsNone(plan["verdict_tsv_ref"])
        self.assertEqual(plan["findings"][0]["id"], "thermo/scope-missing")
        self.assertEqual(plan["findings"][0]["refs"], [])

    def test_directory_scope_path_fails_closed(self) -> None:
        plan = thermo_slots.build_slot_plan(
            {"branch_ref": "feat/fixture", "scope_paths": ["src"]}, self.root
        )
        self.assertEqual(plan["slots"], [])
        self.assertEqual(plan["findings"][0]["refs"], ["src"])

    def test_path_escaping_repo_fails_closed(self) -> None:
        outside = Path(self._tmp.name) / "outside.py"
        outside.write_text("x = 1\n", encoding="utf-8")
        plan = thermo_slots.build_slot_plan(
            {"branch_ref": "feat/fixture", "scope_paths": ["../outside.py"]},
            self.root,
        )
        self.assertEqual(plan["slots"], [])
        self.assertEqual(plan["findings"][0]["refs"], ["../outside.py"])

    def test_cli_missing_path_exits_1_with_empty_slots(self) -> None:
        request_path = self.write(
            "request.json",
            json.dumps(
                {
                    "branch_ref": "feat/fixture",
                    "scope_paths": ["src/gone.py"],
                }
            ),
        )
        code, out, _err = self.run_main(
            ["--repo", str(self.root), "--input-file", str(request_path)]
        )
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertEqual(payload["slots"], [])
        self.assertEqual(payload["findings"][0]["id"], "thermo/scope-missing")


class TestCli(ThermoSlotsCase):
    def test_cli_valid_exits_0_and_matches_build_slot_plan(self) -> None:
        request_path = self.write("request.json", json.dumps(REQUEST))
        code, out, _err = self.run_main(
            ["--repo", str(self.root), "--input-file", str(request_path)]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(out), thermo_slots.build_slot_plan(REQUEST, self.root)
        )

    def test_cli_flags_match_input_file(self) -> None:
        code, out, _err = self.run_main(
            [
                "--repo",
                str(self.root),
                "--branch-ref",
                "feat/fixture",
                "--scope-path",
                "src/a.py",
                "--scope-path",
                "src/b.py",
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(out), thermo_slots.build_slot_plan(REQUEST, self.root)
        )

    def test_out_file_byte_identical_twice(self) -> None:
        out1 = Path(self._tmp.name) / "plan1.json"
        out2 = Path(self._tmp.name) / "plan2.json"
        for out_path in (out1, out2):
            code, stdout, _err = self.run_main(
                [
                    "--repo",
                    str(self.root),
                    "--branch-ref",
                    "feat/fixture",
                    "--scope-path",
                    "src/a.py",
                    "--out",
                    str(out_path),
                ]
            )
            self.assertEqual(code, 0)
            self.assertEqual(stdout, "")
        self.assertEqual(out1.read_bytes(), out2.read_bytes())

    def test_both_input_file_and_flags_exit_2_no_plan(self) -> None:
        request_path = self.write("request.json", json.dumps(REQUEST))
        code, out, err = self.run_main(
            [
                "--repo",
                str(self.root),
                "--input-file",
                str(request_path),
                "--branch-ref",
                "feat/fixture",
            ]
        )
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("error", json.loads(err))

    def test_no_input_exit_2(self) -> None:
        code, out, _err = self.run_main(["--repo", str(self.root)])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")


class TestMalformed(ThermoSlotsCase):
    def assert_malformed(self, data: object) -> None:
        with self.assertRaises(ValueError):
            thermo_slots.validate_request(data)

    def test_unknown_keys_rejected(self) -> None:
        self.assert_malformed(dict(REQUEST, extra=1))

    def test_missing_or_blank_branch_ref_rejected(self) -> None:
        self.assert_malformed({"scope_paths": ["src/a.py"]})
        self.assert_malformed({"branch_ref": "  ", "scope_paths": ["src/a.py"]})

    def test_non_list_or_non_string_scope_rejected(self) -> None:
        self.assert_malformed({"branch_ref": "x", "scope_paths": "src/a.py"})
        self.assert_malformed({"branch_ref": "x", "scope_paths": [1]})
        self.assert_malformed({"branch_ref": "x", "scope_paths": [""]})
        self.assert_malformed({"branch_ref": "x"})

    def test_non_object_request_rejected(self) -> None:
        self.assert_malformed(["feat/fixture"])


class TestSelfTest(ThermoSlotsCase):
    def test_self_test_passes(self) -> None:
        self.assertEqual(thermo_slots._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
