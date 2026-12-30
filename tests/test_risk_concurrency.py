"""R-3 concurrency fixture (design-n7 R-3; AC-RISK-3, P32 hardening).

Offline/tempfile only. Proven: CI cancels superseded runs, resume
distinguishes non-terminal from terminal records, the dry-run
advisory scan names live same-tool holders without persisting, a
real same-tool dispatch refuses while a non-terminal record is live
(pre-dispatch scan naming run + next_allowed), and a
threading.Barrier race between two same-tool dispatches has exactly
one winner via O_EXCL record creation plus the per-tool active
claim. Other tools proceed; terminal-only proceeds.
"""

import importlib.util
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"
CI_YML = REPO_ROOT / ".github" / "workflows" / "ci.yml"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import runner
else:
    runner = _load("runner_risk_concurrency", SCRIPTS / "runner.py")
PLAYBOOK = "plugins/pstack/skills/poteto-mode/playbooks/fix.md"


def _fixture_registry() -> dict[str, Any]:
    def tool(
        name: str,
        kind: str,
        subagent: str,
        cues: list[list[object]],
        playbooks: list[str],
    ) -> dict[str, Any]:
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
            tool("alpha-fix", "task", "single worker", [[r"\balpha fix\b", 5, "capability"]], [PLAYBOOK]),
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

    def dispatch(self, prompt: str, **kwargs: Any) -> tuple[int, dict[str, Any]]:
        return runner.dispatch(self.repo, FIXTURE, prompt=prompt, **kwargs)

    def complete_alpha(self, run_id: str) -> None:
        verdict = {
            "leg": PLAYBOOK,
            "result": "pass",
            "checks": [{"name": "tests", "evidence": {"command": "run-tests", "exit_code": 0}}],
        }
        runner.transition(self.repo, FIXTURE, run_id, "running")
        runner.transition(self.repo, FIXTURE, run_id, "verifying")
        runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)


class TestExistingControls(RiskCase):
    def test_ci_concurrency_cancels_superseded_runs(self) -> None:
        text = CI_YML.read_text(encoding="utf-8")
        self.assertIn("concurrency:", text)
        self.assertIn("cancel-in-progress: ${{ github.event_name == 'pull_request' }}", text)

    def test_resume_distinguishes_nonterminal_from_terminal(self) -> None:
        _, out = self.dispatch("please alpha fix this")
        run_id = out["work_order"]["run_id"]
        live = runner.resume(self.repo, run_id)
        self.assertFalse(live["terminal"])
        self.assertTrue(live["interrupted"])
        self.assertIn("running", live["next_allowed"])
        self.complete_alpha(run_id)
        done = runner.resume(self.repo, run_id)
        self.assertTrue(done["terminal"])
        self.assertEqual(done["next_allowed"], [])
        self.assertIn("nothing", done["owed"])

    def test_dry_run_scan_names_live_same_tool_holders_only(self) -> None:
        _, out = self.dispatch("please alpha fix this")
        run_id = out["work_order"]["run_id"]
        code, preview = self.dispatch("please alpha fix this", dry_run=True)
        self.assertEqual(code, runner.EXIT_OK)
        self.assertFalse(preview["would_persist"])
        holders = preview.get("lock_holders") or []
        self.assertEqual([h["run_id"] for h in holders], [run_id])
        # Other tools proceed: no beta holder while only alpha is live.
        _, beta = self.dispatch("please beta build this", dry_run=True)
        self.assertEqual(beta.get("lock_holders") or [], [])
        # Terminal-only: once alpha completes the scan is clear again.
        self.complete_alpha(run_id)
        _, after = self.dispatch("please alpha fix this", dry_run=True)
        self.assertEqual(after.get("lock_holders") or [], [])


class TestSequentialRefusal(RiskCase):
    def test_real_dispatch_refuses_live_same_tool_duplicate(self) -> None:
        _, out = self.dispatch("please alpha fix this")
        run_id = out["work_order"]["run_id"]
        code, payload = self.dispatch("please alpha fix this")
        self.assertEqual(code, runner.EXIT_BLOCKED)
        refusal = payload["refusal"]
        self.assertEqual(refusal["existing_run_id"], run_id)
        self.assertIn(run_id, json.dumps(payload))
        self.assertEqual(refusal["status"], "selected")
        self.assertIn("running", refusal["next_allowed"])
        # No second record was minted for the refused dispatch.
        records = list((self.repo / ".gsd").glob("alpha-fix/runs/*.json"))
        self.assertEqual([p.name for p in records], [f"{run_id}.json"])
        # Other tools proceed, and terminal-only proceeds.
        code, _ = self.dispatch("please beta build this")
        self.assertEqual(code, runner.EXIT_OK)
        self.complete_alpha(run_id)
        code, _ = self.dispatch("please alpha fix this")
        self.assertEqual(code, runner.EXIT_OK)


class TestBarrierRace(RiskCase):
    def test_two_threads_exactly_one_dispatch_wins(self) -> None:
        barrier = threading.Barrier(2)
        results: list[tuple[int, dict[str, Any]]] = []
        errors: list[BaseException] = []

        def worker() -> None:
            try:
                barrier.wait(timeout=10)
                results.append(self.dispatch("please alpha fix this"))
            except BaseException as exc:  # surfaced by assertions below
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 2)
        wins = [out for code, out in results if code == runner.EXIT_OK]
        losses = [out for code, out in results if code == runner.EXIT_BLOCKED]
        self.assertEqual(len(wins), 1, results)
        self.assertEqual(len(losses), 1, results)
        winner_id = wins[0]["work_order"]["run_id"]
        self.assertEqual(losses[0]["refusal"]["existing_run_id"], winner_id)
        records = list((self.repo / ".gsd").glob("alpha-fix/runs/*.json"))
        self.assertEqual([p.name for p in records], [f"{winner_id}.json"])


if __name__ == "__main__":
    unittest.main()
