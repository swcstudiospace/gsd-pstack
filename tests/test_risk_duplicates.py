"""R-2 duplicate fixtures (design-n7 R-2; AC-RISK-2).

The PR get-or-create and Graph-ID sync helpers do not exist in
omp-plugin/scripts yet (sync no-create is a docs-level rule), so
this file pins the observable local substrate the future halves
will build on: one run_id idempotency key per dispatch, exactly
one record file per key however often it is persisted, and the
single-writer path refusal. The external halves are skipped with
an explicit pending-P32 reason, never simulated as passing.
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load("runner_risk_duplicates", SCRIPTS / "runner.py")
PLAYBOOK = "plugins/pstack/skills/poteto-mode/playbooks/fix.md"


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

    def dispatch_alpha(self) -> tuple[int, dict[str, Any]]:
        result: tuple[int, dict[str, Any]] = runner.dispatch(self.repo, FIXTURE, prompt="please alpha fix this")
        return result

    def complete_alpha(self, run_id: str) -> None:
        verdict = {
            "leg": PLAYBOOK,
            "result": "pass",
            "checks": [{"name": "tests", "evidence": {"command": "run-tests", "exit_code": 0}}],
        }
        runner.transition(self.repo, FIXTURE, run_id, "running")
        runner.transition(self.repo, FIXTURE, run_id, "verifying")
        code, out = runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)
        self.assertEqual(code, runner.EXIT_COMPLETE)
        self.assertEqual(out["status"], "done")


class TestLocalIdempotencyKey(RiskCase):
    def test_same_prompt_twice_mints_distinct_run_ids_one_record_each(self) -> None:
        _, out1 = self.dispatch_alpha()
        id1 = out1["work_order"]["run_id"]
        # P32 concurrency (AC-RISK-3): while run 1 is non-terminal a
        # second same-tool dispatch is REFUSED, naming run 1, and
        # persists no second record.
        code, refused = self.dispatch_alpha()
        self.assertEqual(code, runner.EXIT_BLOCKED)
        self.assertEqual(refused["refusal"]["existing_run_id"], id1)
        self.assertEqual(refused["refusal"]["status"], "selected")
        self.assertIn("running", refused["refusal"]["next_allowed"])
        self.assertEqual(refused["lock_holders"][0]["run_id"], id1)
        records = sorted((self.repo / ".gsd").glob("*/runs/*.json"))
        self.assertEqual([p.name for p in records], [f"{id1}.json"])
        # Terminally complete run 1, then the same prompt mints a
        # DISTINCT run_id with one record file each.
        self.complete_alpha(id1)
        code, out2 = self.dispatch_alpha()
        self.assertEqual(code, runner.EXIT_OK)
        id2 = out2["work_order"]["run_id"]
        self.assertNotEqual(id1, id2)
        for run_id in (id1, id2):
            record, path = runner.find_run(self.repo, run_id)
            self.assertEqual(record["run_id"], run_id)
            self.assertEqual(path.name, f"{run_id}.json")
        files = sorted((self.repo / ".gsd").glob("*/runs/*.json"))
        self.assertEqual(len(files), 2)

    def test_repersist_same_key_never_duplicates_the_file(self) -> None:
        _, out = self.dispatch_alpha()
        run_id = out["work_order"]["run_id"]
        record, path = runner.find_run(self.repo, run_id)
        record = dict(record)
        record["selection"] = dict(record["selection"])
        runner._persist(self.repo, record)
        runner._persist(self.repo, record)
        files = sorted((self.repo / ".gsd").glob("*/runs/*.json"))
        self.assertEqual([p.name for p in files], [f"{run_id}.json"])
        # Content still parses and is the record just persisted.
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["run_id"], run_id)

    def test_record_path_escape_refused(self) -> None:
        with self.assertRaises(runner.GateRefused):
            runner.run_record_path(self.repo, "../evil", "run-x")
        with self.assertRaises(runner.GateRefused):
            runner.assert_state_path(self.repo, Path(".planning/STATE.md"))


class TestExternalHalvesPending(RiskCase):
    def _external_helpers(self) -> list[str]:
        found = []
        modules = [runner, getattr(runner, "suite_route", None), getattr(runner, "tool_registry", None)]
        for module in modules:
            if module is None:
                continue
            for name in dir(module):
                lowered = name.lower()
                if any(key in lowered for key in ("create_pr", "open_pr", "ensure_pr", "ensure_pull", "sync_row")):
                    found.append(f"{module.__name__}.{name}")
        return found

    def test_pr_get_or_create_half(self) -> None:
        helpers = self._external_helpers()
        if not helpers:
            self.skipTest(
                "pending-P32: R-2 PR half has no get-or-create helper in "
                "omp-plugin/scripts yet (branch+scope key is caller-owned); "
                "nothing executable to assert pre-P32"
            )
        self.fail(f"PR helper appeared ({helpers}); wire the R-2 fixture to it")

    def test_graph_id_sync_no_create_half(self) -> None:
        helpers = self._external_helpers()
        if not helpers:
            self.skipTest(
                "pending-P32/W4: R-2 tracker half is docs-level (sync by "
                "Graph ID, never creates); no sync helper exists in "
                "omp-plugin/scripts to execute against"
            )


if __name__ == "__main__":
    unittest.main()
