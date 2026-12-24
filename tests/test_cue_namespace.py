"""Phase 54: governed cue namespace (SPE-48092).

Cues in omp-plugin/registry/tools.json are [pattern, weight, family] triples
allocated from a registry-recorded cue_namespace; the validator fails closed on
ungoverned cues, and selection rationale logging covers every outcome.
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"
REGISTRY = REPO_ROOT / "omp-plugin" / "registry" / "tools.json"
PLAYBOOK = "plugins/pstack/skills/poteto-mode/playbooks/fix.md"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool_registry = _load("tool_registry_cue_ns", SCRIPTS / "tool_registry.py")
runner = _load("runner_cue_ns", SCRIPTS / "runner.py")
suite_route = _load("suite_route_cue_ns", SCRIPTS / "suite_route.py")


def _tool(name: str, cues: list[list[object]], *, kind: str="task", subagent: str="single worker",
          suite: str | None = None, playbooks: Sequence[str]=(PLAYBOOK,)) -> dict[str, Any]:
    return {
        "name": name, "kind": kind, "suite_entry": suite,
        "workflow": f"{name} workflow", "subagent": subagent,
        "skills": [], "cues": cues,
        "verification": {"playbooks": list(playbooks), "artefacts": [],
                         "done_check": f"{name} done", "ww_task": None},
        "termination": f"{name} ends", "failure": f"{name} parks",
        "coverage": "covered",
        "entry_point": {"type": "contract",
                        "ref": "omp-plugin/docs/command-suite.md#fixture"},
        "state_dir": f".gsd/{name}",
    }


def _registry(*tools: dict[str, Any]) -> dict[str, Any]:
    return {
        "registry_version": 1,
        "cue_namespace": {
            "version": 1,
            "governed_by": "SPE-48092",
            "families": {
                "capability": {
                    "description": "fixture capability cues",
                    "weights": [2, 3, 4, 5],
                },
                "delivery": {
                    "description": "fixture delivery cues",
                    "weights": [2, 3],
                },
            },
        },
        "tools": list(tools),
    }


def _good() -> dict[str, Any]:
    return _registry(_tool(
        "alpha-tool",
        [[r"\balpha work\b", 4, "capability"], [r"\balpha ship\b", 2, "delivery"]],
        suite="alpha-entry"))


class RealRegistryTests(unittest.TestCase):
    def test_real_registry_records_governed_namespace(self) -> None:
        data = json.loads(REGISTRY.read_text(encoding="utf-8"))
        self.assertEqual(tool_registry.validate_registry(data), [])
        ns = data["cue_namespace"]
        self.assertEqual(ns["version"], 1)
        self.assertEqual(ns["governed_by"], "SPE-48092")
        families = ns["families"]
        self.assertEqual(
            set(families),
            {"capability", "planning", "quality", "tooling", "delivery",
             "operations"},
        )
        for spec in families.values():
            self.assertTrue(spec["description"].strip())
            self.assertEqual(spec["weights"], [2, 3, 4, 5])
        used = set()
        cued = 0
        for tool in data["tools"]:
            for _pattern, weight, family in tool.get("cues") or []:
                cued += 1
                self.assertIn(family, families)
                self.assertIn(weight, families[family]["weights"])
                used.add(family)
        self.assertEqual(cued, 126)
        self.assertEqual(used, set(families))


class ValidatorRejectTests(unittest.TestCase):
    def errors(self, data: dict[str, Any]) -> list[str]:
        errors: list[str] = tool_registry.validate_registry(data)
        return errors

    def test_fixture_is_valid(self) -> None:
        self.assertEqual(self.errors(_good()), [])

    def test_namespace_may_be_absent_when_no_cues(self) -> None:
        data = _registry(_tool("alpha-tool", [], suite="alpha-entry"))
        del data["cue_namespace"]
        self.assertEqual(self.errors(data), [])

    def test_cues_without_namespace_rejected(self) -> None:
        data = _good()
        del data["cue_namespace"]
        self.assertTrue(any("no cue_namespace" in e for e in self.errors(data)))

    def test_two_tuple_cue_rejected(self) -> None:
        data = _good()
        data["tools"][0]["cues"] = [[r"\balpha work\b", 4]]
        errs = self.errors(data)
        self.assertTrue(any("minItems" in e for e in errs), errs)

    def test_unknown_family_rejected(self) -> None:
        data = _good()
        data["tools"][0]["cues"] = [[r"\balpha work\b", 4, "nope"]]
        self.assertTrue(any("not in the governed cue_namespace" in e
                            for e in self.errors(data)))

    def test_weight_outside_family_weights_rejected(self) -> None:
        data = _good()
        data["tools"][0]["cues"] = [[r"\balpha work\b", 4, "delivery"]]
        self.assertTrue(any("not allowed by family" in e
                            for e in self.errors(data)))

    def test_duplicate_pattern_across_tools_rejected(self) -> None:
        data = _good()
        data["tools"].append(_tool(
            "beta-tool", [[r"\balpha work\b", 2, "capability"]],
            suite="beta-entry"))
        self.assertTrue(any("already allocated" in e
                            for e in self.errors(data)))

    def test_unallocated_family_rejected(self) -> None:
        data = _good()
        del data["tools"][0]["cues"][0]
        data["tools"][0]["cues"] = [[r"\balpha work\b", 4, "capability"]]
        data["cue_namespace"]["families"]["spare"] = {
            "description": "unused", "weights": [2],
        }
        self.assertTrue(any("not allocated to any cue" in e
                            for e in self.errors(data)))

    def test_bad_namespace_version_rejected(self) -> None:
        data = _good()
        data["cue_namespace"]["version"] = 2
        self.assertTrue(any("must be 1" in e for e in self.errors(data)))

    def test_missing_governed_by_rejected(self) -> None:
        data = _good()
        del data["cue_namespace"]["governed_by"]
        self.assertTrue(any("governed_by" in e for e in self.errors(data)))

    def test_blank_governed_by_rejected(self) -> None:
        data = _good()
        data["cue_namespace"]["governed_by"] = "   "
        self.assertTrue(any("governed_by" in e for e in self.errors(data)))

    def test_bad_family_weights_rejected(self) -> None:
        for weights in ([2, 9], [2, 2], [], ["2"]):
            data = _good()
            data["cue_namespace"]["families"]["capability"]["weights"] = weights
            data["tools"][0]["cues"] = [[r"\balpha work\b", 2, "capability"]]
            self.assertTrue(
                any("unique integers in 2..5" in e for e in self.errors(data)),
                (weights, self.errors(data)),
            )

    def test_non_kebab_family_name_rejected(self) -> None:
        data = _good()
        data["cue_namespace"]["families"]["Bad Family"] = {
            "description": "x", "weights": [2],
        }
        self.assertTrue(any("kebab-case" in e for e in self.errors(data)))

    def test_long_or_blank_description_rejected(self) -> None:
        for desc in ("", "   ", "x" * 201):
            data = _good()
            data["cue_namespace"]["families"]["capability"]["description"] = desc
            self.assertTrue(any("description" in e for e in self.errors(data)))

    def test_unknown_family_key_rejected(self) -> None:
        data = _good()
        data["cue_namespace"]["families"]["capability"]["max"] = 4
        self.assertTrue(any("unknown key" in e for e in self.errors(data)))

    def test_bad_cue_regex_rejected(self) -> None:
        data = _good()
        data["tools"][0]["cues"] = [["[unclosed", 2, "capability"]]
        self.assertTrue(any("does not compile" in e for e in self.errors(data)))


class RunnerLabelTests(unittest.TestCase):
    def test_score_tool_labels_cues_with_family(self) -> None:
        tool = _tool("alpha-tool", [[r"\balpha work\b", 4, "capability"]])
        score, matched = runner.score_tool("please alpha work now", tool)
        self.assertEqual(score, 4)
        self.assertIn(r"cue:capability:\balpha work\b", matched)


class SelectionLogOutcomeTests(unittest.TestCase):
    """Every selection outcome logs mode, tool, score, cues and rationale."""

    def _registry(self) -> dict[str, Any]:
        reg = _registry(
            _tool("alpha-tool", [[r"\balpha work\b", 4, "capability"]],
                  kind="task", subagent="single worker"),
            _tool("beta-tool", [[r"\bbeta work\b", 4, "capability"]],
                  kind="swarm", subagent="workpool"),
            _tool("workbook-select", [], playbooks=()),
        )
        # Workbook-select needs a leg to validate; reuse the fixture playbook.
        reg["tools"][2]["verification"]["playbooks"] = [PLAYBOOK]
        return reg

    def _run(self, prompt: str="",
             explicit: str | None = None) -> tuple[int, dict[str, Any], list[dict[str, Any]]]:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            playdir = repo / "plugins/pstack/skills/poteto-mode/playbooks"
            playdir.mkdir(parents=True)
            (playdir / "fix.md").write_text("# fix\n", encoding="utf-8")
            code, out = runner.dispatch(
                repo, self._registry(), prompt=prompt, explicit=explicit)
            log = repo / ".gsd" / "_dispatch" / "selections.jsonl"
            lines = []
            if log.exists():
                lines = [json.loads(x) for x in
                         log.read_text(encoding="utf-8").splitlines() if x]
            return code, out, lines

    def test_outcomes_all_log_rationale(self) -> None:
        cases = [
            ("explicit", "please run it", "alpha-tool", "explicit",
             "alpha-tool", runner.EXIT_OK),
            ("first-token", "alpha-tool run it", None, "explicit_first_token",
             "alpha-tool", runner.EXIT_OK),
            ("autonomous", "alpha work please", None, "autonomous",
             "alpha-tool", runner.EXIT_OK),
            ("fallback", "unrelated chatter", None, "fallback",
             "workbook-select", runner.EXIT_FALLBACK),
            ("ambiguous", "alpha work and beta work", None, "parked",
             None, runner.EXIT_BLOCKED),
            ("programme-shape",
             "program our codebases with linear issues, notion and hitl",
             None, "parked", None, runner.EXIT_BLOCKED),
        ]
        for label, prompt, explicit, mode, tool, code_want in cases:
            with self.subTest(label=label):
                code, out, lines = self._run(prompt=prompt, explicit=explicit)
                self.assertEqual(code, code_want)
                self.assertEqual(len(lines), 1, lines)
                line = lines[0]
                for key in ("mode", "tool", "score", "cues_matched",
                            "rivals", "rationale", "prompt"):
                    self.assertIn(key, line, (label, line))
                self.assertEqual(line["mode"], mode)
                self.assertEqual(line["tool"], tool)
                self.assertTrue(line["rationale"].strip(), label)
                if mode == "autonomous":
                    self.assertEqual(line["score"], 4)
                    self.assertTrue(any(
                        m.startswith("cue:capability:") for m in line["cues_matched"]),
                        line["cues_matched"])
                if mode == "explicit":
                    self.assertEqual(line["cues_matched"], ["name:alpha-tool"])
                if label == "programme-shape":
                    self.assertEqual(out["hitl"]["reason"],
                                     "programme-shaped-prompt")

    def test_parked_programme_shape_has_no_run_record(self) -> None:
        code, out, lines = self._run(
            prompt="program our codebases with linear issues, notion and hitl")
        self.assertEqual(code, runner.EXIT_BLOCKED)
        self.assertIsNone(lines[0]["run_id"])


if __name__ == "__main__":
    unittest.main()
