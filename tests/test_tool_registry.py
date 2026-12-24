"""Stdlib unittest suite for the Phase 4 tool registry validator.

Covers omp-plugin/scripts/tool_registry.py against the REAL registry
(79 entries, valid) and fixture registries for the negative cases:
each schema or cross-field violation must be reported, never passed
silently. Import is by path via importlib, mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "tool_registry.py"
REGISTRY = REPO_ROOT / "omp-plugin" / "registry" / "tools.json"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("tool_registry_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool_registry = _load()


def _fixture() -> dict[str, Any]:
    return {
        "registry_version": 1,
        "cue_namespace": {
            "version": 1,
            "governed_by": "fixture",
            "families": {
                "capability": {
                    "description": "fixture capability cues",
                    "weights": [2, 3, 4, 5],
                }
            },
        },
        "tools": [
            {
                "name": "alpha-tool",
                "kind": "task",
                "suite_entry": "alpha-entry",
                "workflow": "alpha workflow",
                "subagent": "single worker",
                "skills": [],
                "cues": [[r"\balpha\b", 2, "capability"]],
                "verification": {
                    "playbooks": ["plugins/pstack/skills/poteto-mode/playbooks/feature.md"],
                    "artefacts": [],
                    "done_check": "alpha done when checked",
                    "ww_task": None,
                },
                "termination": "alpha terminates",
                "failure": "alpha parks",
                "coverage": "covered",
                "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md#alpha-entry"},
                "state_dir": ".gsd/alpha-tool",
            }
        ],
    }


class TestRealRegistry(unittest.TestCase):
    def test_real_registry_validates_clean_with_79_tools(self) -> None:
        data = json.loads(REGISTRY.read_text(encoding="utf-8"))
        self.assertEqual(tool_registry.validate_registry(data), [])
        self.assertEqual(len(data["tools"]), 79)

    def test_load_registry_and_indexes(self) -> None:
        registry = tool_registry.load_registry(REGISTRY)
        by_name = tool_registry.tools_by_name(registry)
        self.assertEqual(len(by_name), 79)
        self.assertEqual(by_name["ralph-milestone"]["kind"], "gsd")
        self.assertEqual(
            tool_registry.tool_by_suite_entry(registry, "ci-ship")["name"], "ci-ship"
        )
        self.assertIsNone(tool_registry.tool_by_suite_entry(registry, "no-such-entry"))

    def test_every_tool_state_dir_is_its_gsd_dir(self) -> None:
        registry = tool_registry.load_registry(REGISTRY)
        for tool in registry["tools"]:
            self.assertEqual(tool["state_dir"], f".gsd/{tool['name']}")


class TestNegativeCases(unittest.TestCase):
    def assert_violation(self, mutate: Callable[[dict[str, Any]], None], needle: str) -> None:
        data = _fixture()
        mutate(data)
        errors = tool_registry.validate_registry(data)
        self.assertTrue(
            any(needle in e for e in errors),
            f"expected a violation mentioning {needle!r}, got {errors}",
        )

    def test_fixture_validates(self) -> None:
        self.assertEqual(tool_registry.validate_registry(_fixture()), [])

    def test_missing_required_field(self) -> None:
        self.assert_violation(lambda d: d["tools"][0].pop("termination"), "termination")

    def test_bad_kind(self) -> None:
        self.assert_violation(
            lambda d: d["tools"][0].update(kind="bogus"), "kind"
        )

    def test_bad_name_pattern(self) -> None:
        self.assert_violation(
            lambda d: d["tools"][0].update(name="Alpha Tool"), "name"
        )

    def test_duplicate_name(self) -> None:
        def mutate(d: dict[str, Any]) -> None:
            d["tools"].append(copy.deepcopy(d["tools"][0]))

        self.assert_violation(mutate, "duplicate")

    def test_duplicate_suite_claim(self) -> None:
        def mutate(d: dict[str, Any]) -> None:
            twin = copy.deepcopy(d["tools"][0])
            twin["name"] = "beta-tool"
            twin["state_dir"] = ".gsd/beta-tool"
            d["tools"].append(twin)

        self.assert_violation(mutate, "already claimed")

    def test_foreign_state_dir(self) -> None:
        self.assert_violation(
            lambda d: d["tools"][0].update(state_dir=".planning/alpha-tool"),
            "state_dir",
        )

    def test_legless_verification(self) -> None:
        def mutate(d: dict[str, Any]) -> None:
            d["tools"][0]["verification"] = {
                "playbooks": [], "artefacts": [], "done_check": "x", "ww_task": None,
            }

        self.assert_violation(mutate, "no leg")

    def test_duplicate_playbook_path_rejected_distinct_accepted(self) -> None:
        first = "plugins/pstack/skills/poteto-mode/playbooks/feature.md"
        second = "plugins/pstack/skills/poteto-mode/playbooks/bugfix.md"
        data = _fixture()
        data["tools"][0]["verification"]["playbooks"] = [first, second]
        self.assertEqual(tool_registry.validate_registry(data), [])
        data["tools"][0]["verification"]["playbooks"] = [first, second, first]
        errors = tool_registry.validate_registry(data)
        self.assertTrue(
            any("alpha-tool" in e and first in e for e in errors),
            f"expected duplicate playbook error naming tool and path, got {errors}",
        )

    def test_ww_task_coverage_without_task(self) -> None:
        self.assert_violation(
            lambda d: d["tools"][0].update(coverage="ww-task"), "ww_task"
        )

    def test_bad_cue_regex(self) -> None:
        self.assert_violation(
            lambda d: d["tools"][0].update(cues=[["[unclosed", 2, "capability"]]),
            "does not compile",
        )

    def test_missing_file_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                tool_registry.load_registry(Path(tmp) / "missing.json")

    def test_invalid_json_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tools.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                tool_registry.load_registry(path)


if __name__ == "__main__":
    unittest.main()
