"""Stdlib unittest suite for omp-plugin/scripts/cli_agent_lint.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
no network, no writes outside temp dirs.
Run: python3 -m unittest discover -s tests
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "cli_agent_lint.py"
SCRIPTS_DIR = REPO_ROOT / "omp-plugin" / "scripts"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("cli_agent_lint_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


lint = _load()

GOOD = (
    "usage: mytool run [-h] [--json] [--dry-run] [--stdin]\n"
    "Run the thing non-interactively; every input is a flag.\n"
    "Reading from stdin pipes is idempotent: re-running is a no-op.\n"
    "Examples:\n"
    "  mytool run --json --dry-run\n"
    "  cat plan.json | mytool run --stdin\n"
)

MISSING_FLAGS = (
    "usage: mytool run [-h]\n"
    "Run the thing from stdin; re-runs are idempotent.\n"
    "Examples:\n"
    "  cat plan.json | mytool run --stdin\n"
)

INTERACTIVE = (
    GOOD
    + "interactive by default: prompts you for the environment (use arrow keys).\n"
)


def run_script(args: Sequence[str], input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=input_text,
        capture_output=True,
        text=True,
        check=False,
    )


def ids_of(findings: Iterable[Mapping[str, Any]]) -> set[str]:
    return {f["id"] for f in findings}


class TestLintText(unittest.TestCase):
    def test_good_text_yields_zero_findings(self) -> None:
        self.assertEqual(lint.lint_text(GOOD), [])

    def test_missing_json_and_dry_run_yields_exactly_those_ids(self) -> None:
        findings = lint.lint_text(MISSING_FLAGS)
        self.assertEqual(
            ids_of(findings), {"cli/no-json-flag", "cli/no-dry-run"}
        )
        self.assertTrue(all(f["severity"] == "warning" for f in findings))

    def test_missing_examples_stdin_and_idempotency_note_are_warnings(self) -> None:
        bare = "usage: x [-h] [--json] [--dry-run]\nDo a thing.\n"
        findings = {f["id"]: f for f in lint.lint_text(bare)}
        self.assertEqual(
            set(findings),
            {"cli/help-no-examples", "cli/no-stdin", "cli/no-idempotency-note"},
        )
        self.assertTrue(all(f["severity"] == "warning" for f in findings.values()))

    def test_interactive_default_is_the_only_blocker(self) -> None:
        findings = lint.lint_text(INTERACTIVE)
        blockers = [f for f in findings if f["severity"] == "blocker"]
        self.assertEqual([f["id"] for f in blockers], ["cli/interactive-default"])

    def test_non_interactive_mention_is_not_a_blocker(self) -> None:
        text = GOOD.replace("non-interactively;", "non-interactively, never interactive;")
        self.assertEqual(lint.lint_text(text), [])

    def test_findings_are_sorted_by_id_and_deterministic(self) -> None:
        first = lint.lint_text("usage: x\n")
        second = lint.lint_text("usage: x\n")
        self.assertEqual(first, second)
        self.assertEqual([f["id"] for f in first], sorted(f["id"] for f in first))


class TestLintTargets(unittest.TestCase):
    def test_merges_findings_by_id_and_counts_targets(self) -> None:
        result = lint.lint_targets(
            [("good.txt", GOOD), ("bare.txt", MISSING_FLAGS)],
            exit_codes=[2, 0, 1, 1],
        )
        self.assertEqual(
            ids_of(result["findings"]),
            {"cli/no-json-flag", "cli/no-dry-run"},
        )
        self.assertEqual(result["counts"]["targets"], 2)
        self.assertEqual(result["counts"]["blockers"], 0)
        self.assertEqual(result["counts"]["warnings"], 2)
        self.assertEqual(result["counts"]["total"], 2)
        self.assertEqual(result["counts"]["exit_codes"], [0, 1, 2])
        for finding in result["findings"]:
            self.assertIn("bare.txt", finding["summary"])
            self.assertNotIn("good.txt", finding["summary"])

    def test_findings_have_exactly_id_severity_summary_keys(self) -> None:
        result = lint.lint_targets([("bare.txt", "usage: x\n")])
        for finding in result["findings"]:
            self.assertEqual(set(finding), {"id", "severity", "summary"})


class TestCliModes(unittest.TestCase):
    def test_stdin_plain_good_text_exits_0_clean(self) -> None:
        proc = run_script([], GOOD)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["counts"]["total"], 0)
        self.assertEqual(payload["counts"]["blockers"], 0)

    def test_stdin_json_spec_missing_flags_exact_ids(self) -> None:
        spec = {"argv_help_text": MISSING_FLAGS, "exit_codes": [0, 1, 2]}
        proc = run_script(["--json", "--dry-run"], json.dumps(spec))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(
            ids_of(payload["findings"]),
            {"cli/no-json-flag", "cli/no-dry-run"},
        )
        self.assertEqual(payload["counts"]["exit_codes"], [0, 1, 2])

    def test_input_and_help_file_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "spec.json"
            spec_path.write_text(
                json.dumps({"help_text": GOOD, "exit_codes": [1, 0]}),
                encoding="utf-8",
            )
            help_path = Path(tmp) / "captured.txt"
            help_path.write_text(MISSING_FLAGS, encoding="utf-8")

            proc = run_script(["--input", str(spec_path)])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["counts"]["total"], 0)

            proc = run_script(["--help-file", str(help_path)])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(
                ids_of(payload["findings"]),
                {"cli/no-json-flag", "cli/no-dry-run"},
            )

    def test_blocker_exits_1_with_json_on_stdout(self) -> None:
        proc = run_script([], INTERACTIVE)
        self.assertEqual(proc.returncode, 1)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["counts"]["blockers"], 1)

    def test_invalid_inputs_exit_2(self) -> None:
        cases = [
            (["--input", "/nonexistent/cli-agent-lint-absent.json"], None),
            (["--help-file", "/nonexistent/cli-agent-lint-absent.txt"], None),
            ([], "{not json"),
            ([], json.dumps({"exit_codes": [0]})),
            ([], json.dumps({"argv_help_text": 3})),
            ([], json.dumps({"argv_help_text": GOOD, "exit_codes": [True]})),
            ([], ""),
        ]
        for args, stdin_text in cases:
            with self.subTest(args=args, stdin=stdin_text):
                proc = run_script(args, stdin_text)
                self.assertEqual(proc.returncode, 2, proc.stdout)
                self.assertIn("error", json.loads(proc.stderr))


class TestSelfHosting(unittest.TestCase):
    def test_own_scripts_help_have_zero_blockers(self) -> None:
        for name in ("capture_queue.py", "roadmap_crud.py", "memory_bridge.py"):
            with self.subTest(script=name):
                proc = subprocess.run(
                    [sys.executable, str(SCRIPTS_DIR / name), "--help"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=30,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                help_text = proc.stdout + proc.stderr
                self.assertTrue(help_text.strip())
                result = lint.lint_targets([(name, help_text)])
                self.assertEqual(result["counts"]["blockers"], 0)
                # Same verdict through the CLI, feeding captured text on stdin.
                cli_proc = run_script([], help_text)
                self.assertEqual(cli_proc.returncode, 0, cli_proc.stderr)
                self.assertEqual(
                    json.loads(cli_proc.stdout)["counts"]["blockers"], 0
                )

    def test_lint_own_help_is_finding_free(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--help"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = lint.lint_targets(
            [("cli_agent_lint.py", proc.stdout + proc.stderr)]
        )
        self.assertEqual(result["findings"], [])


if __name__ == "__main__":
    unittest.main()
