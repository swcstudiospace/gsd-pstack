"""Stdlib unittest suite for omp-plugin/scripts/teamkit_gates.py.

Import by path via importlib; fixtures are in-memory dicts plus
TemporaryDirectory CLI inputs. No network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_teamkit_gates
"""

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "teamkit_gates.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("teamkit_gates_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


teamkit_gates = _load()


def clean_payload(**overrides: object) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "changed_files": [
            {
                "path": "src/a.py",
                "text": "# Compute the total for display.\ndef total(items):\n    return sum(items)\n",
            }
        ],
        "ci_status": [{"name": "build", "state": "COMPLETED", "conclusion": "SUCCESS"}],
        "done_predicate": "focused tests pass",
    }
    payload.update(overrides)
    return payload


def dirty_payload() -> dict[str, Any]:
    return clean_payload(
        changed_files=[
            {
                "path": "src/a.py",
                "text": "# TODO: remove this\nx = 1\n# y = old_value\n",
            },
            {
                "path": "src/b.js",
                "text": "// FIXME: broken\n// const total = compute();\n/* HACK: shim */\n",
            },
        ]
    )


class TestCommentDebt(unittest.TestCase):
    def test_planted_markers_yield_named_warn_ids(self) -> None:
        result = teamkit_gates.evaluate(dirty_payload())
        by_id: dict[str, list[dict[str, Any]]] = {}
        for finding in result["findings"]:
            by_id.setdefault(finding["id"], []).append(finding)
        for fid in ("deslop/todo-marker", "deslop/fixme-marker", "deslop/hack-marker"):
            self.assertIn(fid, by_id)
            self.assertEqual(by_id[fid][0]["severity"], "warn")
        self.assertEqual(result["gates"]["deslop"], False)

    def test_commented_out_code_id_and_line_summary(self) -> None:
        result = teamkit_gates.evaluate(dirty_payload())
        hits = [f for f in result["findings"] if f["id"] == "deslop/commented-out-code"]
        self.assertTrue(hits)
        self.assertTrue(all(f["severity"] == "warn" for f in hits))
        self.assertTrue(all("line " in f["summary"] for f in hits))

    def test_xxx_and_block_comment_markers(self) -> None:
        payload = clean_payload(
            changed_files=[
                {"path": "src/c.c", "text": "/*\n * XXX: remove before ship\n */\n"},
            ]
        )
        result = teamkit_gates.evaluate(payload)
        ids = [f["id"] for f in result["findings"]]
        self.assertIn("deslop/xxx-marker", ids)

    def test_marker_in_string_literal_is_not_comment_debt(self) -> None:
        payload = clean_payload(
            changed_files=[
                {"path": "src/a.py", "text": "label = 'TODO: later'\n"},
            ]
        )
        result = teamkit_gates.evaluate(payload)
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["gates"]["deslop"], True)

    def test_ordinary_prose_comment_is_not_commented_out_code(self) -> None:
        payload = clean_payload(
            changed_files=[
                {"path": "src/a.py", "text": "# Return early when the cache is empty.\nx = 1\n"},
            ]
        )
        result = teamkit_gates.evaluate(payload)
        self.assertEqual(result["findings"], [])


class TestVerifyThis(unittest.TestCase):
    def test_empty_done_predicate_fails_gate(self) -> None:
        result = teamkit_gates.evaluate(clean_payload(done_predicate=""))
        self.assertEqual(result["gates"]["verify_this"], False)
        self.assertEqual(
            [f["id"] for f in result["findings"]],
            ["verify-this/missing-done-predicate"],
        )
        self.assertEqual(result["findings"][0]["severity"], "error")
        self.assertEqual(result["findings"][0]["file"], "")

    def test_whitespace_and_missing_predicate_fail_gate(self) -> None:
        for payload in (
            clean_payload(done_predicate="   \n\t"),
            {k: v for k, v in clean_payload().items() if k != "done_predicate"},
            clean_payload(done_predicate=None),
        ):
            result = teamkit_gates.evaluate(payload)
            self.assertEqual(result["gates"]["verify_this"], False)
            self.assertIn(
                "verify-this/missing-done-predicate",
                [f["id"] for f in result["findings"]],
            )

    def test_non_empty_predicate_passes_gate(self) -> None:
        result = teamkit_gates.evaluate(clean_payload(done_predicate="tests/test_teamkit_gates.py passes"))
        self.assertEqual(result["gates"]["verify_this"], True)


class TestCompilerGate(unittest.TestCase):
    def test_gh_check_list_failure_names_the_check(self) -> None:
        payload = clean_payload(
            ci_status=[
                {"name": "lint", "conclusion": "SUCCESS"},
                {"name": "build", "state": "COMPLETED", "conclusion": "FAILURE"},
            ]
        )
        result = teamkit_gates.evaluate(payload)
        self.assertEqual(result["gates"]["compiler"], False)
        self.assertEqual([f["id"] for f in result["findings"]], ["compiler/ci-failure"])
        self.assertEqual(result["findings"][0]["severity"], "error")
        self.assertIn("'build'", result["findings"][0]["summary"])

    def test_run_payload_with_failed_job(self) -> None:
        payload = clean_payload(
            ci_status={
                "status": "completed",
                "jobs": [{"name": "build", "conclusion": "failure"}],
            }
        )
        result = teamkit_gates.evaluate(payload)
        self.assertEqual(result["gates"]["compiler"], False)
        self.assertIn("'build'", result["findings"][0]["summary"])

    def test_string_and_bucket_failure_shapes(self) -> None:
        for ci_status in ("failure", [{"name": "ci", "bucket": "fail"}]):
            result = teamkit_gates.evaluate(clean_payload(ci_status=ci_status))
            self.assertEqual(result["gates"]["compiler"], False)
            self.assertEqual(result["findings"][0]["id"], "compiler/ci-failure")

    def test_success_and_absent_ci_status_pass_compiler(self) -> None:
        for ci_status in ("success", {"conclusion": "success"}, None):
            payload = clean_payload(ci_status=ci_status)
            if ci_status is None:
                del payload["ci_status"]
            result = teamkit_gates.evaluate(payload)
            self.assertEqual(result["gates"]["compiler"], True)
            self.assertEqual(result["findings"], [])


class TestCleanAndDeterminism(unittest.TestCase):
    def test_clean_fixture_passes_all_gates(self) -> None:
        result = teamkit_gates.evaluate(clean_payload())
        self.assertEqual(
            result,
            {
                "findings": [],
                "gates": {"deslop": True, "compiler": True, "verify_this": True},
            },
        )

    def test_evaluate_twice_is_identical_and_sorted(self) -> None:
        payload = clean_payload(
            changed_files=[
                {"path": "src/b.js", "text": "// TODO: later\n"},
                {"path": "src/a.py", "text": "x = 1\n# FIXME: later\n# TODO: first\n"},
            ]
        )
        first = teamkit_gates.evaluate(payload)
        self.assertEqual(first, teamkit_gates.evaluate(payload))
        order = [(f["file"], f["summary"]) for f in first["findings"]]
        self.assertEqual(order, sorted(order))
        self.assertEqual(
            [f["file"] for f in first["findings"]],
            ["src/a.py", "src/a.py", "src/b.js"],
        )

    def test_duplicate_file_entries_dedupe_findings(self) -> None:
        entry = {"path": "src/a.py", "text": "# TODO: once\n"}
        payload = clean_payload(changed_files=[entry, dict(entry)])
        result = teamkit_gates.evaluate(payload)
        self.assertEqual(len(result["findings"]), 1)

    def test_invalid_payload_shape_raises(self) -> None:
        with self.assertRaises(ValueError):
            teamkit_gates.evaluate(["not", "an", "object"])
        with self.assertRaises(ValueError):
            teamkit_gates.evaluate(clean_payload(changed_files={"path": "x"}))

    def test_falsy_non_list_changed_files_raises(self) -> None:
        changed: object
        for changed in ({}, "", 0, False):
            with self.subTest(changed=changed):
                with self.assertRaises(ValueError):
                    teamkit_gates.evaluate(clean_payload(changed_files=changed))

    def test_non_string_path_or_text_is_invalid_input(self) -> None:
        for entry in ({"path": "a", "text": 5}, {"path": 5, "text": "x"}, {"path": "a"}):
            with self.subTest(entry=entry):
                with self.assertRaises(ValueError):
                    teamkit_gates.evaluate(clean_payload(changed_files=[entry]))


class TestCli(unittest.TestCase):
    def run_main(self, payload: object) -> tuple[int, dict[str, Any]]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "input.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = teamkit_gates.main(["--input", str(path), "--json"])
        return code, json.loads(out.getvalue())

    def test_main_clean_exits_0(self) -> None:
        code, parsed = self.run_main(clean_payload())
        self.assertEqual(code, 0)
        self.assertEqual(parsed["gates"]["deslop"], True)

    def test_main_warn_only_deslop_exits_0(self) -> None:
        code, parsed = self.run_main(dirty_payload())
        self.assertEqual(code, 0)
        self.assertEqual(parsed["gates"]["deslop"], False)

    def test_main_compiler_failure_exits_1(self) -> None:
        payload = clean_payload(ci_status={"conclusion": "failure"})
        code, parsed = self.run_main(payload)
        self.assertEqual(code, 1)
        self.assertEqual(parsed["gates"]["compiler"], False)

    def test_main_empty_predicate_exits_1(self) -> None:
        code, parsed = self.run_main(clean_payload(done_predicate=""))
        self.assertEqual(code, 1)
        self.assertEqual(parsed["gates"]["verify_this"], False)

    def test_main_invalid_json_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("not json", encoding="utf-8")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = teamkit_gates.main(["--input", str(path), "--json"])
            self.assertEqual(code, 2)
            self.assertIn("error", json.loads(err.getvalue()))

    def test_main_missing_input_file_exits_2(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = teamkit_gates.main(["--input", "no-such-teamkit-input.json"])
        self.assertEqual(code, 2)

    def test_stdin_input_via_subprocess(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--json"],
            input=json.dumps(clean_payload()),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout)["findings"], [])

    def test_self_test_subprocess_passes(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--self-test"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
