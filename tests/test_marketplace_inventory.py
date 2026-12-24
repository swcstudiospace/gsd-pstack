"""Stdlib unittest suite for omp-plugin/scripts/marketplace_inventory.py.

Subprocess pattern (mirrors tests/test_planning_health.py): every
test runs the script via ``[sys.executable, script, ...]`` against
tempfile fixtures, pinning exact exit codes (0/1/2), counts, and key
JSON fields. No network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_marketplace_inventory
  or: python3 -m unittest discover -s tests -p 'test_marketplace_inventory.py'
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "marketplace_inventory.py"

NAME_PATTERN = r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$"
MARKET_SCHEMA = {
    "type": "object",
    "required": ["name", "plugins"],
    "additionalProperties": False,
    "properties": {
        "name": {"type": "string", "minLength": 1},
        "plugins": {"type": "array", "items": {"$ref": "#/$defs/pluginEntry"}},
    },
    "$defs": {
        "pluginEntry": {
            "type": "object",
            "required": ["name", "source"],
            "additionalProperties": False,
            "properties": {
                "name": {"type": "string", "minLength": 1, "pattern": NAME_PATTERN},
                "source": {"type": "string", "minLength": 1},
                "description": {"type": "string"},
            },
        }
    },
}
PLUGIN_SCHEMA = {
    "type": "object",
    "required": ["name"],
    "additionalProperties": False,
    "properties": {
        "name": {"type": "string", "minLength": 1, "pattern": NAME_PATTERN},
        "version": {"type": "string"},
    },
}
CLEAN_PLUGINS = [
    {"name": "alpha", "source": "alpha"},
    {"name": "beta", "source": "beta"},
]
CLEAN_MANIFESTS = {
    "alpha": {"name": "alpha", "version": "1.0.0"},
    "beta": {"name": "beta", "version": "2.0.0"},
}


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class MarketplaceInventoryCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def build(self, name: str="tree", plugins: list[dict[str, Any]] | None = None,
              manifests: Mapping[str, object] | None = None,
              write_schemas: bool=True, marketplace_text: str | None = None,
              write_marketplace: bool=True) -> Path:
        root = self.tmp / name
        if write_schemas:
            _write(root, "schemas/marketplace.schema.json",
                   json.dumps(MARKET_SCHEMA))
            _write(root, "schemas/plugin.schema.json",
                   json.dumps(PLUGIN_SCHEMA))
        if write_marketplace:
            if marketplace_text is None:
                marketplace_text = json.dumps(
                    {"name": "fixture-market",
                     "plugins": CLEAN_PLUGINS if plugins is None else plugins}
                )
            _write(root, ".cursor-plugin/marketplace.json", marketplace_text)
        for rel, payload in (CLEAN_MANIFESTS if manifests is None else manifests).items():
            text = payload if isinstance(payload, str) else json.dumps(payload)
            _write(root, f"{rel}/.cursor-plugin/plugin.json", text)
        return root

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(proc.stdout)
        return data

    def errors_for(self, payload: dict[str, Any], path: str) -> list[str]:
        for row in payload["results"]:
            if row["path"] == path:
                errors: list[str] = row["errors"]
                return errors
        self.fail(f"no result for path {path!r}")


class TestCleanTree(MarketplaceInventoryCase):
    def test_clean_tree_counts_and_shape(self) -> None:
        root = self.build()
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = self.payload(proc)
        self.assertEqual(payload["counts"], {
            "duplicates": 0, "entries": 2, "invalid": 0,
            "manifests_checked": 2, "missing_manifests": 0,
            "on_disk_plugins": 2, "orphans": 0, "remote": 0, "valid": 3,
        })
        self.assertEqual(payload["marketplace"]["plugins"], CLEAN_PLUGINS)
        self.assertEqual(
            [row["path"] for row in payload["results"]],
            [
                ".cursor-plugin/marketplace.json",
                "alpha/.cursor-plugin/plugin.json",
                "beta/.cursor-plugin/plugin.json",
            ],
        )
        self.assertTrue(all(row["valid"] for row in payload["results"]))

    def test_output_is_sorted_deterministic_json(self) -> None:
        root = self.build()
        first = self.run_cli("--root", str(root))
        second = self.run_cli("--root", str(root))
        self.assertEqual(first.stdout, second.stdout)
        payload = self.payload(first)
        self.assertEqual(
            first.stdout,
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
        )

    def test_cursor_plugin_dir_accepted_as_root(self) -> None:
        root = self.build()
        proc = self.run_cli("--root", str(root / ".cursor-plugin"))
        self.assertEqual(proc.returncode, 0, proc.stderr)


class TestMissingField(MarketplaceInventoryCase):
    def test_entry_without_source_is_named(self) -> None:
        root = self.build(
            plugins=[{"name": "alpha", "source": "alpha"}, {"name": "beta"}],
            manifests={"alpha": {"name": "alpha"}},
        )
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 1)
        payload = self.payload(proc)
        errors = self.errors_for(payload, ".cursor-plugin/marketplace.json")
        self.assertTrue(
            any("missing required field 'source'" in err for err in errors),
            errors,
        )
        self.assertEqual(payload["counts"]["invalid"], 1)
        self.assertEqual(payload["counts"]["entries"], 2)

    def test_fallback_schema_catches_missing_field_without_schema_files(self) -> None:
        root = self.build(
            plugins=[{"name": "alpha", "source": "alpha"}, {"name": "beta"}],
            manifests={"alpha": {"name": "alpha", "bogus": True}},
            write_schemas=False,
        )
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 1)
        payload = self.payload(proc)
        market_errors = self.errors_for(
            payload, ".cursor-plugin/marketplace.json")
        self.assertTrue(any(
            "missing required field 'source'" in err for err in market_errors))
        plugin_errors = self.errors_for(
            payload, "alpha/.cursor-plugin/plugin.json")
        self.assertTrue(any(
            "additional property not allowed" in err for err in plugin_errors))


class TestMissingManifest(MarketplaceInventoryCase):
    def test_missing_dir_and_missing_manifest_counted(self) -> None:
        root = self.build(
            plugins=CLEAN_PLUGINS + [
                {"name": "gamma", "source": "gamma"},
                {"name": "eta", "source": "eta"},
            ],
        )
        (root / "eta").mkdir()
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 1)
        payload = self.payload(proc)
        self.assertEqual(payload["counts"]["missing_manifests"], 2)
        self.assertTrue(any(
            "does not exist" in err for err in self.errors_for(payload, "gamma")))
        self.assertTrue(any(
            "missing plugin manifest" in err
            for err in self.errors_for(
                payload, "eta/.cursor-plugin/plugin.json")))


class TestOrphansAndDuplicates(MarketplaceInventoryCase):
    def test_duplicate_name_source_and_orphan_dir(self) -> None:
        manifests = dict(CLEAN_MANIFESTS)
        manifests["delta"] = {"name": "delta"}
        root = self.build(
            plugins=CLEAN_PLUGINS + [{"name": "alpha", "source": "alpha"}],
            manifests=manifests,
        )
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 1)
        payload = self.payload(proc)
        self.assertEqual(payload["counts"]["duplicates"], 2)
        self.assertEqual(payload["counts"]["orphans"], 1)
        self.assertEqual(payload["counts"]["on_disk_plugins"], 3)
        self.assertTrue(any(
            "orphan" in err
            for err in self.errors_for(
                payload, "delta/.cursor-plugin/plugin.json")))
        # The duplicate entry reports against the second alpha result;
        # at least one alpha result carries the duplicate errors.
        all_alpha = [
            err for row in payload["results"]
            if row["path"] == "alpha/.cursor-plugin/plugin.json"
            for err in row["errors"]
        ]
        self.assertTrue(any("duplicate plugin name" in err for err in all_alpha))
        self.assertTrue(any("duplicate plugin source" in err for err in all_alpha))


class TestNameMismatchAndMalformed(MarketplaceInventoryCase):
    def test_name_mismatch_named(self) -> None:
        manifests = dict(CLEAN_MANIFESTS)
        manifests["beta"] = {"name": "beta-2"}
        root = self.build(manifests=manifests)
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 1)
        errors = self.errors_for(
            self.payload(proc), "beta/.cursor-plugin/plugin.json")
        self.assertTrue(any("does not match" in err for err in errors), errors)

    def test_malformed_plugin_json_named(self) -> None:
        root = self.build(manifests={
            "alpha": "{not json", "beta": {"name": "beta"}})
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 1)
        errors = self.errors_for(
            self.payload(proc), "alpha/.cursor-plugin/plugin.json")
        self.assertTrue(any("malformed JSON" in err for err in errors), errors)

    def test_malformed_marketplace_json(self) -> None:
        root = self.build(marketplace_text="{not json")
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 1)
        payload = self.payload(proc)
        self.assertEqual(payload["counts"]["entries"], 0)
        self.assertEqual(payload["counts"]["orphans"], 2)
        errors = self.errors_for(payload, ".cursor-plugin/marketplace.json")
        self.assertTrue(any("malformed JSON" in err for err in errors), errors)

    def test_missing_marketplace_file(self) -> None:
        root = self.build(
            manifests={"alpha": {"name": "alpha"}},
            write_marketplace=False,
        )
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 1)
        payload = self.payload(proc)
        self.assertEqual(payload["counts"]["entries"], 0)
        self.assertEqual(payload["counts"]["orphans"], 1)
        self.assertEqual(payload["counts"]["invalid"], 2)
        errors = self.errors_for(payload, ".cursor-plugin/marketplace.json")
        self.assertTrue(any("missing marketplace" in err for err in errors))


class TestRemoteAndEscapingSources(MarketplaceInventoryCase):
    def test_remote_source_skips_filesystem(self) -> None:
        root = self.build(
            plugins=[
                {"name": "alpha", "source": "alpha"},
                {"name": "remote-one",
                 "source": "https://example.com/remote-one.tgz"},
            ],
            manifests={"alpha": {"name": "alpha"}},
        )
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = self.payload(proc)
        self.assertEqual(payload["counts"]["remote"], 1)
        self.assertEqual(payload["counts"]["entries"], 2)
        self.assertTrue(
            self.errors_for(payload, "https://example.com/remote-one.tgz") == [])

    def test_source_escaping_root_is_invalid(self) -> None:
        root = self.build(
            plugins=[{"name": "outside", "source": "../outside"}],
            manifests={},
        )
        _write(self.tmp, "outside/.cursor-plugin/plugin.json",
               json.dumps({"name": "outside"}))
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 1)
        errors = self.errors_for(self.payload(proc), "../outside")
        self.assertTrue(any("escapes" in err for err in errors), errors)


class TestUsage(MarketplaceInventoryCase):
    def test_no_root_exits_2(self) -> None:
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--root is required", proc.stderr)

    def test_missing_root_dir_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.tmp / "nope"))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("does not exist", proc.stderr)

    def test_help_exits_0(self) -> None:
        proc = self.run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--root", proc.stdout)


class TestSelfTest(MarketplaceInventoryCase):
    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)
        self.assertNotIn("FAIL ", proc.stdout)


if __name__ == "__main__":
    unittest.main()
