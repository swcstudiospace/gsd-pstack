"""Stdlib unittest suite for the Core 40 F38 self-describing manifests.

Covers omp-plugin/scripts/manifest.py: manifests derived from the REAL
registry must all validate clean, a manifest must round-trip through
JSON unchanged, malformed manifests must be rejected with each defect
named, and workbook manifests must validate. Import is by path via
importlib, mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import json
import sys
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "manifest.py"
REGISTRY = REPO_ROOT / "omp-plugin" / "registry" / "tools.json"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("manifest_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


manifest = _load()


def _fixture_record() -> dict[str, Any]:
    return {
        "name": "alpha-tool",
        "kind": "task",
        "workflow": "alpha workflow",
        "verification": {
            "playbooks": ["plugins/pstack/skills/poteto-mode/playbooks/feature.md"],
            "artefacts": [],
            "done_check": "alpha done when checked",
            "ww_task": None,
        },
        "entry_point": {
            "type": "contract",
            "ref": "omp-plugin/docs/command-suite.md#alpha-entry",
        },
    }


class TestToolManifest(unittest.TestCase):
    def test_derived_manifest_shape(self) -> None:
        derived = manifest.tool_manifest(_fixture_record())
        self.assertEqual(derived["name"], "alpha-tool")
        self.assertEqual(derived["kind"], "tool")
        self.assertEqual(derived["description"], "alpha workflow")
        self.assertEqual(derived["source"], "omp-plugin/registry/tools.json")
        self.assertEqual(
            derived["gates"],
            [
                "playbook: plugins/pstack/skills/poteto-mode/playbooks/feature.md",
                "done_check: alpha done when checked",
            ],
        )
        self.assertEqual(
            [entry["name"] for entry in derived["inputs"]], ["repo", "prompt"]
        )
        self.assertTrue(derived["inputs"][0]["required"])
        self.assertFalse(derived["inputs"][1]["required"])

    def test_derived_manifest_validates(self) -> None:
        self.assertEqual(manifest.validate_manifest(manifest.tool_manifest(_fixture_record())), [])


class TestRealRegistry(unittest.TestCase):
    def test_every_registry_manifest_validates_clean(self) -> None:
        registry = manifest.tool_registry.load_registry(REGISTRY)
        manifests = manifest.registry_manifests(registry)
        self.assertEqual(len(manifests), len(registry["tools"]))
        for derived in manifests:
            self.assertEqual(manifest.validate_manifest(derived), [], derived["name"])


class TestRoundTrip(unittest.TestCase):
    def test_round_trip_dict_equality(self) -> None:
        original = [manifest.tool_manifest(_fixture_record())]
        parsed = manifest.manifests_from_json(manifest.manifests_to_json(original))
        self.assertEqual(parsed, original)

    def test_from_json_rejects_malformed_naming_defects(self) -> None:
        bad = {"kind": "bogus", "gates": "not-a-list"}
        with self.assertRaises(ValueError) as ctx:
            manifest.manifests_from_json(json.dumps([bad]))
        message = str(ctx.exception)
        self.assertIn("manifest.name", message)
        self.assertIn("manifest.kind", message)
        self.assertIn("manifest.gates", message)


class TestNegativeCases(unittest.TestCase):
    def test_malformed_manifest_defects_are_named(self) -> None:
        bad = {
            "kind": "bogus",
            "description": "malformed fixture",
            "inputs": [{"name": "repo", "type": "path", "description": "no required"}],
            "gates": "not-a-list",
            "verification": {"playbooks": [], "artefacts": [], "done_check": "x"},
            "entry_point": None,
            "source": "fixture",
        }
        defects = manifest.validate_manifest(bad)
        for needle in (
            "manifest.name",
            "manifest.kind",
            "manifest.inputs[0].required",
            "manifest.gates",
        ):
            self.assertTrue(
                any(needle in d for d in defects),
                f"expected a defect mentioning {needle!r}, got {defects}",
            )


class TestAnchoredPattern(unittest.TestCase):
    def test_name_with_trailing_newline_is_a_defect(self) -> None:
        defects = manifest.validate_manifest({"name": "alpha-tool\n"})
        self.assertTrue(
            any("manifest.name" in d and "does not match" in d for d in defects),
            defects)

    def test_pattern_is_an_unanchored_search_with_a_strict_end(self) -> None:
        def errors(value: str, pattern: str) -> list[str]:
            found: list[str] = []
            manifest._validate(value, {"pattern": pattern}, "v", found)
            return found

        self.assertEqual(errors("xx-abc-yy", "abc"), [])
        self.assertEqual(len(errors("abc\n", "^abc$")), 1)
        self.assertEqual(errors("cost$ today", r"cost\$"), [])
        self.assertEqual(errors("a$b", r"a[$]b"), [])
        for pattern in ("^(abc$|def$)", "abc$|def$", "abc\\\\$"):
            with self.subTest(pattern=pattern):
                value = "abc\\\n" if "\\" in pattern else "abc\n"
                self.assertEqual(len(errors(value, pattern)), 1)


class TestWorkbookManifest(unittest.TestCase):
    def test_workbook_manifest_validates(self) -> None:
        workbook = manifest.workbook_manifest(
            "feature-workbook",
            "the feature workbook",
            "plugins/pstack/skills/poteto-mode/playbooks/feature.md",
        )
        self.assertEqual(workbook["kind"], "workbook")
        self.assertEqual(workbook["inputs"], [])
        self.assertEqual(workbook["gates"], [])
        self.assertEqual(manifest.validate_manifest(workbook), [])


if __name__ == "__main__":
    unittest.main()
