"""Stdlib unittest suite for omp-plugin/scripts/new_plugin_pr_check.py.

Subprocess pattern (mirrors tests/test_planning_stats.py): every test
runs the script via ``[sys.executable, script, ...]`` against
tempfile fixture JSON, pinning exact exit codes (0/1/2) and the
``{"qualifies", "reasons"}`` payload. No network, no writes outside
temp dirs.
Run: python3 -m unittest tests.test_new_plugin_pr_check
  or: python3 -m unittest discover -s tests -p 'test_new_plugin_pr_check.py'
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "new_plugin_pr_check.py"

BLOCKED_KEYS = ["hooks", "commands", "agents", "skills", "rules"]


def qualifying_fixture() -> dict[str, Any]:
    return {
        "files": [
            ".cursor-plugin/marketplace.json",
            "third_party/acme-tools/.cursor-plugin/plugin.json",
            "third_party/acme-tools/README.md",
            "third_party/acme-tools/mcp.json",
            "third_party/acme-tools/assets/icon.png",
        ],
        "manifest": {
            "name": "acme-tools",
            "mcpServers": {"srv": {"url": "https://example.com/mcp"}},
        },
        "name": "acme-tools",
        "source": "third_party/acme-tools",
    }


class NewPluginPrCheckCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.fixture_path = self.tmp / "fixture.json"

    def write_fixture(self, payload: object) -> Path:
        text = payload if isinstance(payload, str) else json.dumps(payload)
        self.fixture_path.write_text(text, encoding="utf-8")
        return self.fixture_path

    def run_cli(self, *args: str, input: str | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False, input=input,
        )

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        result: dict[str, Any] = json.loads(proc.stdout)
        return result

    def assert_qualifies(self, proc: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        result = self.payload(proc)
        self.assertEqual(set(result), {"qualifies", "reasons"})
        self.assertEqual(result, {"qualifies": True, "reasons": []})

    def blocked_reasons(self, proc: subprocess.CompletedProcess[str]) -> str:
        self.assertEqual(proc.returncode, 1, proc.stderr + proc.stdout)
        result = self.payload(proc)
        self.assertEqual(set(result), {"qualifies", "reasons"})
        self.assertIs(result["qualifies"], False)
        self.assertTrue(result["reasons"])
        self.assertTrue(
            all(isinstance(r, str) and r for r in result["reasons"])
        )
        return "\n".join(result["reasons"])

class TestQualifying(NewPluginPrCheckCase):
    def test_repo_relative_files_qualify(self) -> None:
        path = self.write_fixture(qualifying_fixture())
        proc = self.run_cli("--fixture-file", str(path))
        self.assert_qualifies(proc)

    def test_plugin_relative_files_qualify(self) -> None:
        fixture = qualifying_fixture()
        fixture["files"] = [
            "README.md",
            "LICENSE",
            "mcp.json",
            ".cursor-plugin/plugin.json",
            "assets/icon.svg",
        ]
        fixture["manifest"] = {"name": "acme-tools"}
        path = self.write_fixture(fixture)
        proc = self.run_cli(str(path))
        self.assert_qualifies(proc)

    def test_fixture_json_inline_qualifies(self) -> None:
        proc = self.run_cli(
            "--fixture-json", json.dumps(qualifying_fixture())
        )
        self.assert_qualifies(proc)

    def test_fixture_via_stdin_dash_qualifies(self) -> None:
        proc = self.run_cli(
            "-", input=json.dumps(qualifying_fixture()) + "\n"
        )
        self.assert_qualifies(proc)


class TestBlocked(NewPluginPrCheckCase):
    def test_comprehensive_blocked_fixture(self) -> None:
        fixture = {
            "files": [
                "third_party/Bad_Name/skills/evil/SKILL.md",
                "third_party/Bad_Name/notes.txt",
                "third_party/Bad_Name/assets/ok.png",
                "/abs/path.txt",
            ],
            "manifest": {
                "hooks": {"on": True},
                "mcpServers": "../outside.json",
                "name": "other",
                "skills": [],
            },
            "name": "Bad_Name",
            "source": "third_party/other",
        }
        path = self.write_fixture(fixture)
        joined = self.blocked_reasons(
            self.run_cli("--fixture-file", str(path))
        )
        for expected in [
            "is not a valid plugin name",
            "source \"third_party/other\" is not \"third_party/Bad_Name\"",
            "adds skills, which needs a human review",
            "not a file type new plugins are allowed",
            "path is absolute or escapes the plugin folder",
            "missing .cursor-plugin/plugin.json",
            "declares \"hooks\"",
            "declares \"skills\"",
            "points outside the plugin folder: ../outside.json",
            "name \"other\" is not \"Bad_Name\"",
        ]:
            self.assertIn(expected, joined)

    def test_every_blocked_manifest_key_is_a_reason(self) -> None:
        for key in BLOCKED_KEYS:
            with self.subTest(key=key):
                fixture = qualifying_fixture()
                fixture["manifest"][key] = {}
                path = self.write_fixture(fixture)
                joined = self.blocked_reasons(
                    self.run_cli("--fixture-file", str(path))
                )
                self.assertIn("declares \"" + key + "\"", joined)

    def test_every_blocked_folder_is_a_reason(self) -> None:
        for folder in BLOCKED_KEYS:
            with self.subTest(folder=folder):
                fixture = qualifying_fixture()
                fixture["files"].append(
                    "third_party/acme-tools/" + folder + "/thing.md"
                )
                path = self.write_fixture(fixture)
                joined = self.blocked_reasons(
                    self.run_cli("--fixture-file", str(path))
                )
                self.assertIn(
                    "adds " + folder + ", which needs a human review",
                    joined,
                )

class TestManifestAndMcp(NewPluginPrCheckCase):
    def run_fixture(self, fixture: object) -> str:
        path = self.write_fixture(fixture)
        return self.blocked_reasons(
            self.run_cli("--fixture-file", str(path))
        )

    def test_missing_plugin_json_file(self) -> None:
        fixture = qualifying_fixture()
        fixture["files"] = [
            f for f in fixture["files"] if "plugin.json" not in f
        ]
        joined = self.run_fixture(fixture)
        self.assertIn("missing .cursor-plugin/plugin.json", joined)

    def test_manifest_name_missing(self) -> None:
        fixture = qualifying_fixture()
        del fixture["manifest"]["name"]
        joined = self.run_fixture(fixture)
        self.assertIn("name \"missing\" is not \"acme-tools\"", joined)

    def test_file_in_wrong_plugin_folder(self) -> None:
        fixture = qualifying_fixture()
        fixture["files"].append("third_party/other/README.md")
        joined = self.run_fixture(fixture)
        self.assertIn(
            "is inside third_party/other/, not third_party/acme-tools/",
            joined,
        )

    def test_mcp_inline_command_and_http_url(self) -> None:
        fixture = qualifying_fixture()
        fixture["manifest"]["mcpServers"] = {
            "srv": {"command": "run", "url": "http://example.com"}
        }
        joined = self.run_fixture(fixture)
        self.assertIn("runs a local command", joined)
        self.assertIn("url must be a fixed https:// URL", joined)

    def test_mcp_config_not_an_object(self) -> None:
        fixture = qualifying_fixture()
        fixture["manifest"]["mcpServers"] = {"srv": "nope"}
        joined = self.run_fixture(fixture)
        self.assertIn("config is not an object", joined)

    def test_mcp_servers_file_not_added(self) -> None:
        fixture = qualifying_fixture()
        fixture["manifest"]["mcpServers"] = "missing.json"
        joined = self.run_fixture(fixture)
        self.assertIn(
            "points at third_party/acme-tools/missing.json", joined
        )
        self.assertIn("which this pull request doesn't add", joined)

    def test_logo_outside_plugin_folder(self) -> None:
        for logo in ["../logo.png", "/abs/logo.png"]:
            with self.subTest(logo=logo):
                fixture = qualifying_fixture()
                fixture["manifest"]["logo"] = logo
                joined = self.run_fixture(fixture)
                self.assertIn(
                    "\"logo\" points outside the plugin folder: " + logo,
                    joined,
                )

    def test_existing_plugin_under_root_is_a_reason(self) -> None:
        path = self.write_fixture(qualifying_fixture())
        repo = self.tmp / "repo"
        (repo / "third_party" / "acme-tools").mkdir(parents=True)
        proc = self.run_cli(
            "--fixture-file", str(path), "--root", str(repo)
        )
        joined = self.blocked_reasons(proc)
        self.assertIn("already exists", joined)

class TestMalformed(NewPluginPrCheckCase):
    def test_malformed_fixtures_exit_2(self) -> None:
        bad_name = qualifying_fixture()
        bad_name["name"] = 5
        bad_files = qualifying_fixture()
        bad_files["files"] = "README.md"
        bad_manifest = qualifying_fixture()
        bad_manifest["manifest"] = []
        cases = [
            ("not-json", "not json\n"),
            ("top-level-list", json.dumps([1, 2])),
            ("missing-keys", json.dumps({"name": "acme-tools"})),
            ("name-not-string", json.dumps(bad_name)),
            ("files-not-list", json.dumps(bad_files)),
            ("manifest-not-object", json.dumps(bad_manifest)),
            ("empty", ""),
        ]
        for label, text in cases:
            with self.subTest(label=label):
                path = self.write_fixture(text)
                proc = self.run_cli("--fixture-file", str(path))
                self.assertEqual(proc.returncode, 2, label)
                self.assertEqual(proc.stdout, "", label)

    def test_missing_fixture_file_exits_2(self) -> None:
        proc = self.run_cli(
            "--fixture-file", str(self.tmp / "nope.json")
        )
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_no_fixture_argument_exits_2(self) -> None:
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_conflicting_fixture_inputs_exit_2(self) -> None:
        path = self.write_fixture(qualifying_fixture())
        proc = self.run_cli(
            str(path), "--fixture-file", str(path)
        )
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_missing_root_dir_exits_2(self) -> None:
        path = self.write_fixture(qualifying_fixture())
        proc = self.run_cli(
            "--fixture-file", str(path),
            "--root", str(self.tmp / "nope"),
        )
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")


class TestSelfTest(NewPluginPrCheckCase):
    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)
        self.assertNotIn("FAIL ", proc.stdout)


if __name__ == "__main__":
    unittest.main()
