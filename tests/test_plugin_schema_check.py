"""Stdlib unittest suite for omp-plugin/scripts/plugin_schema_check.py."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "plugin_schema_check.py"
PLUGIN_SCHEMA = REPO_ROOT / "plugins" / "schemas" / "plugin.schema.json"
MARKET_SCHEMA = REPO_ROOT / "plugins" / "schemas" / "marketplace.schema.json"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("plugin_schema_check_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load()
SCHEMAS = checker.load_schemas(REPO_ROOT)


def _write_json(path: Path, obj: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj) + "\n", encoding="utf-8")
    return path


def _run_cli(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestValidManifests(unittest.TestCase):
    def test_valid_plugin_manifest_has_no_errors(self) -> None:
        doc = {"name": "demo-plugin", "version": "1.0.0", "keywords": ["x"], "skills": "skills/"}
        self.assertEqual(checker.validate(doc, SCHEMAS["plugin"], SCHEMAS["plugin"]), [])

    def test_valid_marketplace_shape_has_no_errors(self) -> None:
        doc = {"name": "mkt", "owner": {"name": "Team"}, "plugins": [{"name": "demo-plugin", "source": "./demo"}]}
        self.assertEqual(checker.validate(doc, SCHEMAS["marketplace"], SCHEMAS["marketplace"]), [])


class TestMissingNameFixture(unittest.TestCase):
    def test_missing_name_fails_with_exactly_that_field_error(self) -> None:
        errs = checker.validate({"version": "1.0.0"}, SCHEMAS["plugin"], SCHEMAS["plugin"])
        self.assertEqual(errs, ["name: missing required field"])

    def test_missing_name_cli_exit_1_and_single_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = _write_json(Path(tmp) / "plugin.json", {"version": "1.0.0"})
            proc = _run_cli(["--root", str(REPO_ROOT), str(manifest)])
            data = json.loads(proc.stdout)
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(data["counts"]["total"], 1)
            self.assertEqual(data["results"][0]["errors"], ["name: missing required field"])
            self.assertFalse(data["results"][0]["valid"])


class TestMarketplaceShape(unittest.TestCase):
    def test_missing_plugins_exact_error(self) -> None:
        errs = checker.validate({"name": "mkt"}, SCHEMAS["marketplace"], SCHEMAS["marketplace"])
        self.assertEqual(errs, ["plugins: missing required field"])

    def test_entry_missing_source_nested_path(self) -> None:
        doc = {"name": "mkt", "plugins": [{"name": "demo-plugin"}]}
        errs = checker.validate(doc, SCHEMAS["marketplace"], SCHEMAS["marketplace"])
        self.assertEqual(errs, ["plugins[0].source: missing required field"])


class TestTypesAndAdditionalProperties(unittest.TestCase):
    def test_wrong_scalar_type_named(self) -> None:
        errs = checker.validate({"name": "demo", "version": 3}, SCHEMAS["plugin"], SCHEMAS["plugin"])
        self.assertEqual(errs, ["version: expected string, got integer"])

    def test_array_item_type_named(self) -> None:
        errs = checker.validate({"name": "demo", "keywords": ["ok", 7]}, SCHEMAS["plugin"], SCHEMAS["plugin"])
        self.assertEqual(errs, ["keywords[1]: expected string, got integer"])

    def test_nested_author_missing_name(self) -> None:
        errs = checker.validate({"name": "demo", "author": {"email": "a@b.c"}}, SCHEMAS["plugin"], SCHEMAS["plugin"])
        self.assertEqual(errs, ["author.name: missing required field"])

    def test_additional_property_flagged(self) -> None:
        errs = checker.validate({"name": "demo", "$schema": "x.json"}, SCHEMAS["plugin"], SCHEMAS["plugin"])
        self.assertEqual(errs, ["$schema: additional property not allowed"])

    def test_bad_oneof_named_once(self) -> None:
        errs = checker.validate({"name": "demo", "hooks": 3}, SCHEMAS["plugin"], SCHEMAS["plugin"])
        self.assertEqual(errs, ["hooks: does not match any oneOf schema"])

    def test_bad_plugin_name_pattern_named(self) -> None:
        errs = checker.validate({"name": "Bad Name"}, SCHEMAS["plugin"], SCHEMAS["plugin"])
        self.assertEqual(len(errs), 1)
        self.assertIn("name: does not match pattern", errs[0])


class TestOneOfSiblingKeywords(unittest.TestCase):
    SCHEMA = {
        "type": "object",
        "required": ["name"],
        "oneOf": [{"required": ["a"]}, {"required": ["b"]}],
    }

    def test_oneof_success_does_not_discard_required_sibling(self) -> None:
        errs = checker.validate({"a": 1}, self.SCHEMA, self.SCHEMA)
        self.assertEqual(errs, ["name: missing required field"])

    def test_oneof_and_required_satisfied_is_valid(self) -> None:
        errs = checker.validate({"name": "demo", "a": 1}, self.SCHEMA, self.SCHEMA)
        self.assertEqual(errs, [])

    def test_oneof_no_match_accumulates_with_required_sibling(self) -> None:
        errs = checker.validate({}, self.SCHEMA, self.SCHEMA)
        self.assertIn("$: does not match any oneOf schema", errs)
        self.assertIn("name: missing required field", errs)

    def test_oneof_multiple_match_accumulates_with_required_sibling(self) -> None:
        errs = checker.validate({"a": 1, "b": 2}, self.SCHEMA, self.SCHEMA)
        self.assertIn("$: matches more than one oneOf schema", errs)
        self.assertIn("name: missing required field", errs)

    def test_oneof_success_does_not_discard_properties_sibling(self) -> None:
        schema = {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "oneOf": [{"required": ["a"]}, {"required": ["b"]}],
        }
        errs = checker.validate({"a": 1, "name": 123}, schema, schema)
        self.assertEqual(errs, ["name: expected string, got integer"])


class TestListFormType(unittest.TestCase):
    SCHEMA = {"type": ["string", "null"]}

    def test_list_type_accepts_string(self) -> None:
        self.assertEqual(checker.validate("x", self.SCHEMA, self.SCHEMA), [])

    def test_list_type_accepts_null(self) -> None:
        self.assertEqual(checker.validate(None, self.SCHEMA, self.SCHEMA), [])

    def test_list_type_rejects_integer(self) -> None:
        errs = checker.validate(123, self.SCHEMA, self.SCHEMA)
        self.assertEqual(errs, ["$: expected string or null, got integer"])

    def test_list_type_single_element_behaves_like_string(self) -> None:
        schema = {"type": ["string"]}
        self.assertEqual(checker.validate("x", schema, schema), [])
        self.assertEqual(checker.validate(1, schema, schema), ["$: expected string, got integer"])

    def test_non_string_non_list_type_is_error_not_skipped(self) -> None:
        errs = checker.validate("x", {"type": 123}, {"type": 123})
        self.assertEqual(errs, ["$: invalid type 123"])

    def test_list_type_with_non_string_element_is_error_not_skipped(self) -> None:
        schema = {"type": ["string", 123]}
        errs = checker.validate("x", schema, schema)
        self.assertEqual(errs, ["$: invalid type ['string', 123]"])


class TestDiscovery(unittest.TestCase):
    def _extra(self) -> list[str]:
        return ["--plugin-schema", str(PLUGIN_SCHEMA), "--marketplace-schema", str(MARKET_SCHEMA)]

    def test_tmp_discovery_reports_each_manifest_once_and_prunes_third_party(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(root / "plugins/demo/.cursor-plugin/plugin.json", {"version": "1.0.0"})
            _write_json(
                root / "plugins/.cursor-plugin/marketplace.json",
                {"name": "mkt", "plugins": [{"name": "demo", "source": "./demo"}]},
            )
            _write_json(root / "plugins/third_party/skip/plugin.json", {"name": "skip-me"})
            proc = _run_cli(["--root", str(root), *self._extra()])
            data = json.loads(proc.stdout)
            paths = [r["path"] for r in data["results"]]
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(data["counts"]["total"], 2)
            self.assertEqual(len(paths), len(set(paths)))
            self.assertEqual(paths, sorted(paths))
            plug = next(r for r in data["results"] if r["schema"] == "plugin")
            self.assertEqual(plug["errors"], ["name: missing required field"])

    def test_duplicate_explicit_paths_reported_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = _write_json(Path(tmp) / "plugin.json", {"name": "demo-plugin"})
            proc = _run_cli(["--root", str(REPO_ROOT), str(manifest), str(manifest)])
            data = json.loads(proc.stdout)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(data["counts"], {"total": 1, "valid": 1, "invalid": 0, "plugin": 1, "marketplace": 0})

    def test_self_test_passes(self) -> None:
        self.assertEqual(checker._self_test(), 0)


class TestLiveScan(unittest.TestCase):
    def test_live_scan_reports_each_first_party_manifest_exactly_once(self) -> None:
        expected = []
        base = REPO_ROOT / "plugins"
        if base.is_dir():
            for dirpath, dirnames, filenames in os.walk(base):
                dirnames[:] = sorted(d for d in dirnames if d not in ("third_party", ".git"))
                for name in filenames:
                    if name in ("plugin.json", "marketplace.json"):
                        expected.append((Path(dirpath) / name).relative_to(REPO_ROOT).as_posix())
        expected.sort()
        proc = _run_cli(["--root", str(REPO_ROOT)])
        data = json.loads(proc.stdout)
        paths = [r["path"] for r in data["results"]]
        self.assertEqual(paths, expected)
        self.assertEqual(len(paths), len(set(paths)))
        if expected:
            self.assertGreaterEqual(len(paths), 1)
        self.assertEqual(data["counts"]["total"], len(paths))
        self.assertEqual(data["counts"]["valid"] + data["counts"]["invalid"], len(paths))
        for result in data["results"]:
            self.assertIn(result["schema"], ("plugin", "marketplace"))
            self.assertEqual(result["valid"], not result["errors"])


if __name__ == "__main__":
    unittest.main()
