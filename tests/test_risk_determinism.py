"""R-7 determinism fixtures (design-n7 R-7; AC-RISK-7).

Same input twice must give the same outcome: selection is a pure
function of the prompt/catalog (registry order must not matter),
dispatch in two temp repos agrees once run_id/record locations
and injected timestamps are removed, and the selection-log
writer is byte-identical under a fixed clock while two fake
clocks differ only in the timestamp fields. No wall-clock,
network, sleeps, or shared .gsd state.
"""

import copy
import importlib.util
import inspect
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"

FIXED_A = "2026-01-01T00:00:00Z"
FIXED_B = "2026-01-02T03:04:05Z"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load("runner_risk_determinism", SCRIPTS / "runner.py")
suite_route = runner.suite_route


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
PROMPTS = ["please alpha fix this", "please beta build this", "write a haiku about rain"]


def _append_log(path: Path, record: dict[str, Any], now: Callable[[], str]) -> object:
    """Call suite_route.append_selection_log across its signature eras."""
    params = list(inspect.signature(suite_route.append_selection_log).parameters)
    if params and params[0] == "path":
        return suite_route.append_selection_log(path, record, now=now)
    return suite_route.append_selection_log(record, path, now=now)


def _without(mapping: Mapping[str, Any], *keys: str) -> dict[str, Any]:
    return {k: v for k, v in mapping.items() if k not in keys}


class TestPureSelectionDeterminism(unittest.TestCase):
    def test_select_and_score_twice_identical(self) -> None:
        for prompt in PROMPTS:
            self.assertEqual(runner.select_tool(FIXTURE, prompt, None), runner.select_tool(FIXTURE, prompt, None))
        tool = FIXTURE["tools"][0]
        self.assertEqual(
            runner.score_tool("please alpha fix this", tool), runner.score_tool("please alpha fix this", tool)
        )

    def test_registry_order_does_not_change_outcome(self) -> None:
        shuffled = copy.deepcopy(FIXTURE)
        shuffled["tools"] = list(reversed(shuffled["tools"]))
        for prompt in PROMPTS:
            base = runner.select_tool(FIXTURE, prompt, None)
            other = runner.select_tool(shuffled, prompt, None)
            self.assertEqual(
                (base["mode"], base["tool"], base["score"]), (other["mode"], other["tool"], other["score"])
            )

    def test_suite_route_shuffled_prompt_order_same_outcomes(self) -> None:
        forward = {p: suite_route.route_with_selection(p) for p in PROMPTS}
        backward = {p: suite_route.route_with_selection(p) for p in reversed(PROMPTS)}
        self.assertEqual(forward, backward)
        self.assertEqual(suite_route.route(PROMPTS[0]), suite_route.route(PROMPTS[0]))


class TestDispatchDeterminism(unittest.TestCase):
    def _dispatch_once(self, prompt: str) -> tuple[int, dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name)
        code, out = runner.dispatch(repo, copy.deepcopy(FIXTURE), prompt=prompt)
        record, _ = runner.find_run(repo, out["work_order"]["run_id"])
        log = repo / ".gsd" / "_dispatch" / "selections.jsonl"
        lines = [json.loads(ln) for ln in log.read_text(encoding="utf-8").splitlines() if ln.strip()]
        return code, out, record, lines

    def test_same_prompt_twice_identical_selection_sans_ids_and_timestamps(self) -> None:
        code1, out1, rec1, log1 = self._dispatch_once("please alpha fix this")
        code2, out2, rec2, log2 = self._dispatch_once("please alpha fix this")
        self.assertEqual(code1, code2)
        self.assertEqual(out1["selection"], out2["selection"])
        self.assertEqual(rec1["selection"], rec2["selection"])
        self.assertEqual(rec1["status"], rec2["status"])
        self.assertEqual(len(log1), len(log2))
        self.assertEqual(_without(log1[0], "ts", "at", "run_id"), _without(log2[0], "ts", "at", "run_id"))


class TestSelectionLogFixedClock(unittest.TestCase):
    RECORD = {
        "tool": "alpha-fix",
        "entry": None,
        "mode": "autonomous",
        "rationale": "fixture",
        "scores": [],
        "prompt": "please alpha fix this",
        "score": 5,
        "cues_matched": ["cue:x"],
        "rivals": [],
        "run_id": "run-fixed",
    }

    def _write(self, tmp: str, name: str, now: str) -> bytes:
        path = Path(tmp) / name
        _append_log(path, dict(self.RECORD), now=lambda: now)
        return path.read_bytes()

    def test_same_fixed_clock_byte_identical(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self._write(tmp, "a.jsonl", FIXED_A), self._write(tmp, "b.jsonl", FIXED_A))

    def test_two_fake_clocks_differ_only_in_timestamps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            a = json.loads(self._write(tmp, "a.jsonl", FIXED_A))
            b = json.loads(self._write(tmp, "b.jsonl", FIXED_B))
            self.assertEqual(a["ts"], FIXED_A)
            self.assertEqual(b["ts"], FIXED_B)
            self.assertEqual(_without(a, "ts", "at"), _without(b, "ts", "at"))


if __name__ == "__main__":
    unittest.main()
