"""Stdlib unittest suite for omp-plugin/scripts/registry_lint.py.

Fixtures mirror tests/test_catalog_lint.py: a module loaded by path, a
tempfile mini-repo replica (registry + suite_route.py keys written by
the module's own write_mini_repo helper), and a read-only real-repo
check against the seeded omp-plugin/registry/tools.json.
"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "registry_lint.py"


def _load():
    spec = importlib.util.spec_from_file_location("registry_lint_under_test", SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


registry_lint = _load()

ROUTE_KEYS = {"alpha-entry", "beta-entry"}


def _entry(name, **overrides):
    return registry_lint.mini_entry(name, **overrides)


def _registry(*entries):
    return {"version": 1, "tools": list(entries)}


class RegistryLintCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)

    def write_repo(self, name, data, route_names=("alpha-entry", "beta-entry"), **kwargs):
        root = self.base / name
        registry_lint.write_mini_repo(root, data, route_names, **kwargs)
        return root


class TestValidateData(RegistryLintCase):
    def test_happy_mini_registry_has_no_violations(self):
        data = _registry(_entry("alpha-entry"), _entry("beta-entry"))
        self.assertEqual(registry_lint.validate_data(data, ROUTE_KEYS), [])

    def test_empty_cues_is_a_violation(self):
        data = _registry(_entry("alpha-entry", selection_cues=[]), _entry("beta-entry"))
        violations = registry_lint.validate_data(data, ROUTE_KEYS)
        self.assertTrue(
            any("alpha-entry" in v and "selection_cues" in v for v in violations),
            violations,
        )

    def test_blank_cue_string_is_a_violation(self):
        data = _registry(_entry("alpha-entry", selection_cues=["  "]), _entry("beta-entry"))
        violations = registry_lint.validate_data(data, ROUTE_KEYS)
        self.assertTrue(any("selection_cues" in v for v in violations), violations)

    def test_empty_termination_is_a_violation(self):
        data = _registry(_entry("alpha-entry", termination=""), _entry("beta-entry"))
        violations = registry_lint.validate_data(data, ROUTE_KEYS)
        self.assertTrue(
            any("alpha-entry" in v and "termination" in v for v in violations),
            violations,
        )

    def test_empty_failure_behaviour_is_a_violation(self):
        data = _registry(
            _entry("alpha-entry", failure_behaviour=""), _entry("beta-entry")
        )
        violations = registry_lint.validate_data(data, ROUTE_KEYS)
        self.assertTrue(
            any("failure_behaviour" in v for v in violations), violations
        )

    def test_missing_field_is_a_violation(self):
        entry = _entry("alpha-entry")
        del entry["skills"]
        violations = registry_lint.validate_data(
            _registry(entry, _entry("beta-entry")), ROUTE_KEYS
        )
        self.assertTrue(
            any("alpha-entry" in v and "skills" in v for v in violations),
            violations,
        )

    def test_duplicate_name_is_a_violation(self):
        violations = registry_lint.validate_data(
            _registry(_entry("alpha-entry"), _entry("alpha-entry")),
            {"alpha-entry"},
        )
        self.assertTrue(
            any("alpha-entry" in v and "duplicate" in v for v in violations),
            violations,
        )

    def test_unknown_subagent_kind_is_a_violation(self):
        data = _registry(
            _entry("alpha-entry", subagent_kind="bogus"), _entry("beta-entry")
        )
        violations = registry_lint.validate_data(data, ROUTE_KEYS)
        self.assertTrue(
            any("alpha-entry" in v and "subagent_kind" in v for v in violations),
            violations,
        )

    def test_unknown_coverage_status_is_a_violation(self):
        data = _registry(
            _entry("alpha-entry", coverage_status="mostly"), _entry("beta-entry")
        )
        violations = registry_lint.validate_data(data, ROUTE_KEYS)
        self.assertTrue(
            any("coverage_status" in v for v in violations), violations
        )

    def test_empty_skills_allowed_only_when_blocked(self):
        covered = _registry(
            _entry("alpha-entry", skills=[], workbooks=[]), _entry("beta-entry")
        )
        violations = registry_lint.validate_data(covered, ROUTE_KEYS)
        self.assertTrue(any("skills" in v for v in violations), violations)
        self.assertTrue(any("workbooks" in v for v in violations), violations)

        blocked = _registry(
            _entry(
                "alpha-entry",
                skills=[],
                workbooks=[],
                coverage_status="blocked",
            ),
            _entry("beta-entry"),
        )
        self.assertEqual(registry_lint.validate_data(blocked, ROUTE_KEYS), [])

    def test_bad_version_is_a_violation(self):
        data = {"version": 2, "tools": [_entry("alpha-entry")]}
        violations = registry_lint.validate_data(data, {"alpha-entry"})
        self.assertTrue(any("version" in v for v in violations), violations)

    def test_bool_version_is_a_violation(self):
        data = {"version": True, "tools": [_entry("alpha-entry")]}
        violations = registry_lint.validate_data(data, {"alpha-entry"})
        self.assertTrue(any("version" in v for v in violations), violations)

    def test_non_list_skills_is_a_violation(self):
        data = _registry(
            _entry("alpha-entry", skills="plugins/x/SKILL.md"), _entry("beta-entry")
        )
        violations = registry_lint.validate_data(data, ROUTE_KEYS)
        self.assertTrue(any("skills" in v for v in violations), violations)

    def test_drift_extra_and_missing_names_both_reported(self):
        violations = registry_lint.validate_data(
            _registry(_entry("alpha-entry"), _entry("extra-entry")),
            ROUTE_KEYS,
        )
        self.assertTrue(
            any("extra-entry" in v and "not in suite_route" in v for v in violations),
            violations,
        )
        self.assertTrue(
            any("beta-entry" in v and "missing from registry" in v for v in violations),
            violations,
        )


class TestParseRouteKeys(RegistryLintCase):
    def test_excludes_lifecycle_and_fallback_and_dedupes(self):
        text = (
            '_ENTRIES = [\n {"entry": "alpha-entry"},\n'
            ' {"entry": "alpha-entry"},\n {"entry": "lifecycle"},\n'
            ' {"entry": "fallback"},\n {"entry": "beta-entry"},\n]\n'
        )
        self.assertEqual(registry_lint.parse_route_keys(text), ROUTE_KEYS)
        self.assertEqual(registry_lint.parse_route(text), ROUTE_KEYS)
        self.assertEqual(registry_lint.parse_route_keys("no entries"), set())


class TestLintExitCodes(RegistryLintCase):
    def test_mini_repo_in_sync_exit_0(self):
        root = self.write_repo(
            "ok", _registry(_entry("alpha-entry"), _entry("beta-entry"))
        )
        code, message = registry_lint.lint_repo(root)
        self.assertEqual(code, 0, message)
        self.assertIn("OK: registry valid (2 entries)", message)
        self.assertIn("alpha-entry", message)

    def test_missing_field_exit_1(self):
        entry = _entry("alpha-entry")
        del entry["termination"]
        root = self.write_repo(
            "missing-field", _registry(entry, _entry("beta-entry"))
        )
        code, message = registry_lint.lint_repo(root)
        self.assertEqual(code, 1)
        self.assertIn("alpha-entry", message)
        self.assertIn("termination", message)

    def test_duplicate_name_exit_1(self):
        root = self.write_repo(
            "duplicate",
            _registry(_entry("alpha-entry"), _entry("alpha-entry")),
            route_names=("alpha-entry",),
        )
        code, message = registry_lint.lint_repo(root)
        self.assertEqual(code, 1)
        self.assertIn("duplicate", message)

    def test_bad_enum_exit_1(self):
        root = self.write_repo(
            "bad-enum",
            _registry(
                _entry("alpha-entry", subagent_kind="bogus"), _entry("beta-entry")
            ),
        )
        code, message = registry_lint.lint_repo(root)
        self.assertEqual(code, 1)
        self.assertIn("subagent_kind", message)
        self.assertIn("bogus", message)

    def test_drift_extra_entry_exit_1(self):
        root = self.write_repo(
            "drift-extra",
            _registry(
                _entry("alpha-entry"),
                _entry("beta-entry"),
                _entry("extra-entry"),
            ),
        )
        code, message = registry_lint.lint_repo(root)
        self.assertEqual(code, 1)
        self.assertIn("extra-entry", message)
        self.assertIn("not in suite_route", message)

    def test_drift_missing_entry_exit_1(self):
        root = self.write_repo(
            "drift-missing",
            _registry(_entry("alpha-entry"), _entry("beta-entry")),
            route_names=("alpha-entry", "beta-entry", "gamma-entry"),
        )
        code, message = registry_lint.lint_repo(root)
        self.assertEqual(code, 1)
        self.assertIn("gamma-entry", message)
        self.assertIn("missing from registry", message)

    def test_empty_cues_exit_1_via_cli(self):
        root = self.write_repo(
            "empty-cues",
            _registry(_entry("alpha-entry", selection_cues=[]), _entry("beta-entry")),
        )
        code, out = registry_lint.run_main(["--repo", str(root), "validate"])
        self.assertEqual(code, 1)
        self.assertIn("alpha-entry", out)
        self.assertIn("selection_cues", out)

    def test_validate_subcommand_with_explicit_path_exit_0(self):
        root = self.write_repo(
            "explicit", _registry(_entry("alpha-entry"), _entry("beta-entry"))
        )
        path = root / registry_lint.REGISTRY_REL
        code, out = registry_lint.run_main(
            ["validate", str(path), "--repo", str(root)]
        )
        self.assertEqual(code, 0, out)
        self.assertIn("OK:", out)

    def test_missing_registry_file_exit_2(self):
        root = self.base / "empty"
        root.mkdir()
        code, message = registry_lint.lint_repo(root)
        self.assertEqual(code, 2)
        self.assertIn("MISSING:", message)

    def test_missing_route_file_exit_2(self):
        root = self.write_repo(
            "no-route",
            _registry(_entry("alpha-entry"), _entry("beta-entry")),
            omit_route=True,
        )
        code, message = registry_lint.lint_repo(root)
        self.assertEqual(code, 2)
        self.assertIn("suite_route.py", message)

    def test_malformed_json_exit_2(self):
        root = self.write_repo("bad-json", "{not json")
        code, message = registry_lint.lint_repo(root)
        self.assertEqual(code, 2)
        self.assertIn("PARSE ERROR", message)

    def test_missing_root_does_not_raise(self):
        code, message = registry_lint.lint_repo(self.base / "does-not-exist")
        self.assertEqual(code, 2)
        self.assertIn("MISSING:", message)


class TestRealRepoAndSelfTest(RegistryLintCase):
    def test_real_registry_validates_exit_0(self):
        code, message = registry_lint.lint_repo(REPO_ROOT)
        self.assertEqual(code, 0, message)
        self.assertIn("OK: registry valid (21 entries)", message)

    def test_real_registry_matches_suite_route_keys(self):
        registry_file = REPO_ROOT / registry_lint.REGISTRY_REL
        data = json.loads(registry_file.read_text(encoding="utf-8"))
        self.assertEqual(data["version"], 1)
        self.assertEqual(len(data["tools"]), 21)
        route_file = REPO_ROOT / registry_lint.ROUTE_REL
        route_keys = registry_lint.parse_route_keys(
            route_file.read_text(encoding="utf-8")
        )
        self.assertEqual(len(route_keys), 21)
        self.assertEqual({entry["name"] for entry in data["tools"]}, route_keys)
        self.assertEqual(registry_lint.validate_data(data, route_keys), [])

    def test_self_test_returns_0(self):
        self.assertEqual(registry_lint.self_test(), 0)

    def test_main_self_test_returns_0(self):
        self.assertEqual(registry_lint.main(["--self-test"]), 0)


if __name__ == "__main__":
    unittest.main()
