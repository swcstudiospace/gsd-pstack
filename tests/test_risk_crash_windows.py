"""R-1 crash-window fixtures (design-n7 R-1a/c; AC-RISK-1 W1 parts).

Tempfile/offline only. Asserts only behaviour the current runner
proves: persist-before-work ordering (the selected record exists
before any log append or transition), a dispatch that raises
closing its own run, a killed dispatch leaving its run resumable,
and atomic replace never leaving a torn record
or a stray temp file. The external-mutation half (R-1b) has no
helper in the runner yet and is skipped, never faked.
"""

import contextlib
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load("runner_risk_crash_windows", SCRIPTS / "runner.py")


def _fixture_registry() -> dict[str, Any]:
    def tool(name: str, kind: str, subagent: str, cues: list[list[object]], playbooks: list[str]) -> dict[str, Any]:
        return {
            "name": name,
            "kind": kind,
            "suite_entry": None,
            "workflow": f"{name} workflow",
            "subagent": subagent,
            "skills": [],
            "cues": cues,
            "verification": {
                "playbooks": playbooks,
                "artefacts": [],
                "done_check": f"{name} done-check",
                "ww_task": None,
            },
            "termination": f"{name} terminates",
            "failure": f"{name} parks",
            "coverage": "covered",
            "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md#fixture"},
            "state_dir": f".gsd/{name}",
        }

    return {
        "registry_version": 1,
        "tools": [
            tool(
                "alpha-fix",
                "task",
                "single worker",
                [[r"\balpha fix\b", 5, "capability"]],
                ["plugins/pstack/skills/poteto-mode/playbooks/fix.md"],
            ),
            tool(
                "beta-build",
                "swarm",
                "workpool",
                [[r"\bbeta build\b", 5, "capability"]],
                ["plugins/pstack/skills/poteto-mode/playbooks/build.md"],
            ),
            tool(
                "workbook-select", "task", "single worker", [], ["plugins/pstack/skills/poteto-mode/playbooks/quick.md"]
            ),
        ],
    }


FIXTURE = _fixture_registry()


class RiskCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)

    def records(self) -> list[Path]:
        return sorted((self.repo / ".gsd").glob("*/runs/*.json"))

    def log_lines(self) -> list[str]:
        path = self.repo / ".gsd" / "_dispatch" / "selections.jsonl"
        if not path.exists():
            return []
        return [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def _log_patchers() -> list[contextlib.AbstractContextManager[object]]:
    """Patch every selection-log seam the runner may dispatch through."""
    patchers: list[contextlib.AbstractContextManager[object]] = []
    for attr in ("_log_selection", "_append_selection_log"):
        if hasattr(runner, attr):
            patchers.append(mock.patch.object(runner, attr, side_effect=RuntimeError("simulated crash after persist")))
    suite = getattr(runner, "suite_route", None)
    if suite is not None and hasattr(suite, "append_selection_log"):
        patchers.append(
            mock.patch.object(suite, "append_selection_log", side_effect=RuntimeError("simulated crash after persist"))
        )
    return patchers


class TestCrashAfterPersist(RiskCase):
    def test_dispatch_raising_after_persist_fails_its_run_and_releases_the_claim(self) -> None:
        patchers = _log_patchers()
        if not patchers:
            self.skipTest("pending-P32: no selection-log writer seam on runner to fault-inject")
        with contextlib.ExitStack() as stack:
            for patcher in patchers:
                stack.enter_context(patcher)
            with self.assertRaises(RuntimeError):
                runner.dispatch(self.repo, FIXTURE, prompt="please alpha fix this")
        # Persist-before-work: the record was written, then closed, since no caller knows its id.
        records = self.records()
        self.assertEqual(len(records), 1)
        record = json.loads(records[0].read_text(encoding="utf-8"))
        self.assertEqual([t["to"] for t in record["transitions"]], ["selected", "failed"])
        self.assertEqual(record["status"], "failed")
        # The log is non-transactional: the failed append left no line.
        self.assertEqual(self.log_lines(), [])
        claim = json.loads((self.repo / ".gsd" / "alpha-fix" / "active.json").read_text(encoding="utf-8"))
        self.assertIsNone(claim["run_id"])
        code, _ = runner.dispatch(self.repo, FIXTURE, prompt="please alpha fix this")
        self.assertEqual(code, runner.EXIT_OK)

    @unittest.skipUnless(hasattr(signal, "SIGKILL"), "needs POSIX signals")
    def test_killed_dispatch_leaves_a_resumable_selected_run(self) -> None:
        child = (
            "import json, os, signal, sys\n"
            "from pathlib import Path\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "import runner\n"
            "runner._log_selection = lambda *_: os.kill(os.getpid(), signal.SIGKILL)\n"
            "runner.dispatch(Path(sys.argv[2]), json.loads(sys.argv[3]), prompt='please alpha fix this')\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", child, str(SCRIPTS), str(self.repo), json.dumps(FIXTURE)],
            capture_output=True,
            check=False,
            timeout=30,
        )
        self.assertEqual(proc.returncode, -signal.SIGKILL, proc.stderr)
        records = self.records()
        self.assertEqual(len(records), 1)
        report = runner.resume(self.repo, records[0].stem)
        self.assertEqual(report["status"], "selected")
        self.assertIn("never started", report["owed"])

    def test_record_before_any_transition(self) -> None:
        code, out = runner.dispatch(self.repo, FIXTURE, prompt="please alpha fix this")
        self.assertEqual(code, runner.EXIT_OK)
        record, path = runner.find_run(self.repo, out["work_order"]["run_id"])
        self.assertTrue(path.is_file())
        self.assertEqual(record["status"], "selected")
        self.assertIsNone(record["verdict"])


class TestAtomicPersist(RiskCase):
    def test_replace_failure_keeps_prior_bytes_and_no_tmp(self) -> None:
        if not hasattr(runner, "atomic_write_json"):
            self.skipTest("pending-P32: runner.atomic_write_json seam moved/absent")
        code, out = runner.dispatch(self.repo, FIXTURE, prompt="please alpha fix this")
        run_id = out["work_order"]["run_id"]
        record, path = runner.find_run(self.repo, run_id)
        before = path.read_bytes()
        mutated = json.loads(before)
        mutated["status"] = "running"  # never reaches disk if replace fails
        with mock.patch.object(os, "replace", side_effect=OSError("simulated crash mid-persist")):
            with self.assertRaises(OSError):
                runner._persist(self.repo, mutated)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list(path.parent.glob("*.tmp")), [])
        survived, _ = runner.find_run(self.repo, run_id)
        self.assertEqual(survived["status"], "selected")

    def test_external_mutation_idempotency_pending_w4(self) -> None:
        fake_helpers = [
            name for name in dir(runner) if "create_pr" in name or "open_pr" in name or "ensure_pull" in name
        ]
        if not fake_helpers:
            self.skipTest(
                "pending-P32/W4: R-1(b) external idempotency has no PR/tracker "
                "helper in runner yet; the local key is run_id (see "
                "test_risk_duplicates.py)"
            )


if __name__ == "__main__":
    unittest.main()
