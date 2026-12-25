"""Stdlib unittest suite for Core 40 F3 (idempotent dispatch).

Covers omp-plugin/scripts/dispatch_once.py: dispatching the
identical brief twice returns the same single run id with no second
run record and no second selection-log line; a different brief mints
a new run; the idempotency answer survives the first run reaching a
terminal state. Import is by path via importlib, mirroring the
other suites.

Run: python3 -m unittest discover -s tests
"""

import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "dispatch_once.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("dispatch_once_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


dispatch_once = _load()
runner = dispatch_once.runner


class TestIdempotentDispatch(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = runner._fixture_registry()
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        playbooks = self.repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        (playbooks / "build.md").write_text("# build\n", encoding="utf-8")
        self.result = dispatch_once.exercise(self.repo, self.registry)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_same_run_id_for_identical_brief(self) -> None:
        self.assertEqual(self.result["first"]["run_id"], self.result["second"]["run_id"])
        self.assertTrue(self.result["second"]["deduplicated"])
        self.assertFalse(self.result["first"]["deduplicated"])

    def test_repeat_mints_nothing(self) -> None:
        self.assertEqual(len(self.result["run_records_after_repeat"]), 1)
        self.assertEqual(self.result["selection_log_lines_after_repeat"], 1)

    def test_different_brief_mints_new_run(self) -> None:
        self.assertNotEqual(
            self.result["different_brief"]["run_id"], self.result["first"]["run_id"]
        )

    def test_idempotent_answer_survives_terminal_state(self) -> None:
        self.assertEqual(self.result["third_identical"]["run_id"], self.result["first"]["run_id"])
        self.assertTrue(self.result["third_identical"]["deduplicated"])

    def test_exercise_ok(self) -> None:
        self.assertTrue(self.result["ok"])


class TestCliExitCodes(unittest.TestCase):
    def test_unreadable_registry_is_not_the_fallback_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            code = dispatch_once.main(
                ["--repo", tmp, "--registry", str(Path(tmp) / "nope.json"), "dispatch", "--prompt", "x"])
        self.assertEqual(code, runner.EXIT_USAGE)


if __name__ == "__main__":
    unittest.main()
