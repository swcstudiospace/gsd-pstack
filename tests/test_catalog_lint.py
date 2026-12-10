"""Stdlib unittest suite for omp-plugin/scripts/catalog_lint.py.

Import by path via importlib. Fixtures are tempdir trios written by the
module's own write_trio helper; no network, no repo writes outside temp
(the one real-repo test is read-only).
Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "catalog_lint.py"


def _load():
    spec = importlib.util.spec_from_file_location("catalog_lint_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


catalog_lint = _load()


class CatalogLintCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)


class TestParsers(CatalogLintCase):
    def test_parse_catalog_extracts_headings_and_excludes_non_entries(self):
        text = (
            "# Title\n\n## alpha-entry\n\nbody\n\n## beta-entry\n\n"
            "## Root lifecycle mapping\n\n## Core tools\n"
        )
        self.assertEqual(catalog_lint.parse_catalog(text), {"alpha-entry", "beta-entry"})

    def test_parse_catalog_empty_text(self):
        self.assertEqual(catalog_lint.parse_catalog(""), set())
        self.assertEqual(catalog_lint.parse_catalog("no headings here\n"), set())

    def test_parse_skill_excludes_lifecycle_and_fallback_rows(self):
        text = (
            "### Suite selection (agent-autonomous)\n\n"
            "| Task shape | Suite entry |\n|---|---|\n"
            "| Alpha shape | alpha-entry |\n"
            "| Beta shape | beta-entry |\n"
            "| Lifecycle op | lifecycle (gsd-progress) |\n"
            "| Anything else | Fall back to workbook selection above |\n"
        )
        self.assertEqual(catalog_lint.parse_skill(text), {"alpha-entry", "beta-entry"})

    def test_parse_skill_without_suite_selection_returns_empty(self):
        self.assertEqual(catalog_lint.parse_skill("| a | b |\n"), set())
        self.assertEqual(catalog_lint.parse_skill(""), set())

    def test_parse_route_excludes_lifecycle_and_fallback_and_dedupes(self):
        text = (
            '_ENTRIES = [\n {"entry": "alpha-entry"},\n'
            ' {"entry": "alpha-entry"},\n {"entry": "lifecycle"},\n'
            ' {"entry": "fallback"},\n {"entry": "beta-entry"},\n]\n'
        )
        self.assertEqual(catalog_lint.parse_route(text), {"alpha-entry", "beta-entry"})
        self.assertEqual(catalog_lint.parse_route("no entries"), set())


class TestLintExitCodes(CatalogLintCase):
    def test_trio_in_sync_exit_0(self):
        root = self.base / "ok"
        catalog_lint.write_trio(root)
        code, message = catalog_lint.lint_repo(root)
        self.assertEqual(code, 0)
        self.assertIn("trio in sync (2 entries)", message)
        self.assertIn("alpha-entry", message)
        self.assertIn("beta-entry", message)
        code2, out = catalog_lint.run_main(root)
        self.assertEqual(code2, 0)
        self.assertIn("OK:", out)

    def test_seeded_extra_catalog_heading_drifts_exit_1(self):
        root = self.base / "drift"
        catalog_lint.write_trio(root, extra=True)
        code, message = catalog_lint.lint_repo(root)
        self.assertEqual(code, 1)
        self.assertIn("DRIFT", message)
        self.assertIn("extra-entry", message)
        self.assertIn("catalog: present=['extra-entry']", message)
        code2, out = catalog_lint.run_main(root)
        self.assertEqual(code2, 1)
        self.assertIn("extra-entry", out)

    def test_seeded_skill_drift_exit_1_names_both_sides(self):
        root = self.base / "skilldrift"
        catalog_lint.write_trio(root)
        skill = root / catalog_lint.SKILL_REL
        text = skill.read_text(encoding="utf-8").replace("beta-entry", "gamma-entry")
        skill.write_text(text, encoding="utf-8")
        code, message = catalog_lint.lint_repo(root)
        self.assertEqual(code, 1)
        self.assertIn("beta-entry", message)
        self.assertIn("gamma-entry", message)

    def test_missing_skill_file_exit_2(self):
        root = self.base / "missing"
        catalog_lint.write_trio(root, omit_skill=True)
        code, message = catalog_lint.lint_repo(root)
        self.assertEqual(code, 2)
        self.assertIn("MISSING:", message)
        self.assertTrue(
            message.rstrip().endswith(str(catalog_lint.SKILL_REL))
            or str(catalog_lint.SKILL_REL) in message
        )

    def test_empty_root_exit_2_lists_all_three_missing(self):
        root = self.base / "empty"
        root.mkdir()
        code, message = catalog_lint.lint_repo(root)
        self.assertEqual(code, 2)
        self.assertEqual(message.count("MISSING:"), 3)
        for rel in (catalog_lint.CATALOG_REL, catalog_lint.SKILL_REL, catalog_lint.ROUTE_REL):
            self.assertIn(str(rel), message)

    def test_missing_root_does_not_raise(self):
        code, message = catalog_lint.lint_repo(self.base / "does-not-exist")
        self.assertEqual(code, 2)
        self.assertIn("MISSING:", message)

    def test_main_missing_repo_exit_2(self):
        code, out = catalog_lint.run_main(self.base / "nope")
        self.assertEqual(code, 2)
        self.assertIn("MISSING:", out)


class TestRealRepoAndSelfTest(CatalogLintCase):
    def test_real_repo_trio_in_sync_read_only(self):
        code, message = catalog_lint.lint_repo(REPO_ROOT)
        self.assertEqual(code, 0, message)

    def test_self_test_returns_0(self):
        # self_test prints PASS lines; keep unittest output clean-ish.
        import contextlib
        import io

        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(catalog_lint.self_test(), 0)


if __name__ == "__main__":
    unittest.main()
