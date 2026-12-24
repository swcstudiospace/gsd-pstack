"""Stdlib unittest suite for omp-plugin/scripts/catalog_lint.py.

Import by path via importlib. Fixtures are tempdir quartets written by
the module's own write_trio helper; no network, no repo writes outside
temp (the one real-repo test is read-only).
Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "catalog_lint.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("catalog_lint_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


catalog_lint = _load()


class CatalogLintCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)


class TestParsers(CatalogLintCase):
    def test_parse_catalog_extracts_headings_and_excludes_non_entries(self) -> None:
        text = (
            "# Title\n\n## alpha-entry\n\nbody\n\n## beta-entry\n\n"
            "## Root lifecycle mapping\n\n## Core tools\n"
        )
        self.assertEqual(catalog_lint.parse_catalog(text), {"alpha-entry", "beta-entry"})

    def test_parse_catalog_empty_text(self) -> None:
        self.assertEqual(catalog_lint.parse_catalog(""), set())
        self.assertEqual(catalog_lint.parse_catalog("no headings here\n"), set())

    def test_parse_skill_excludes_lifecycle_and_fallback_rows(self) -> None:
        text = (
            "### Suite selection (agent-autonomous)\n\n"
            "| Task shape | Suite entry |\n|---|---|\n"
            "| Alpha shape | alpha-entry |\n"
            "| Beta shape | beta-entry |\n"
            "| Lifecycle op | lifecycle (gsd-progress) |\n"
            "| Anything else | Fall back to workbook selection above |\n"
        )
        self.assertEqual(catalog_lint.parse_skill(text), {"alpha-entry", "beta-entry"})

    def test_parse_skill_without_suite_selection_returns_empty(self) -> None:
        self.assertEqual(catalog_lint.parse_skill("| a | b |\n"), set())
        self.assertEqual(catalog_lint.parse_skill(""), set())

    def test_parse_route_excludes_lifecycle_and_fallback_and_dedupes(self) -> None:
        text = (
            '_ENTRIES = [\n {"entry": "alpha-entry"},\n'
            ' {"entry": "alpha-entry"},\n {"entry": "lifecycle"},\n'
            ' {"entry": "fallback"},\n {"entry": "beta-entry"},\n]\n'
        )
        self.assertEqual(catalog_lint.parse_route(text), {"alpha-entry", "beta-entry"})
        self.assertEqual(catalog_lint.parse_route("no entries"), set())


class TestLintExitCodes(CatalogLintCase):
    def test_trio_in_sync_exit_0(self) -> None:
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

    def test_seeded_extra_catalog_heading_drifts_exit_1(self) -> None:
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

    def test_seeded_skill_drift_exit_1_names_both_sides(self) -> None:
        root = self.base / "skilldrift"
        catalog_lint.write_trio(root)
        skill = root / catalog_lint.SKILL_REL
        text = skill.read_text(encoding="utf-8").replace("beta-entry", "gamma-entry")
        skill.write_text(text, encoding="utf-8")
        code, message = catalog_lint.lint_repo(root)
        self.assertEqual(code, 1)
        self.assertIn("beta-entry", message)
        self.assertIn("gamma-entry", message)

    def test_missing_skill_file_exit_2(self) -> None:
        root = self.base / "missing"
        catalog_lint.write_trio(root, omit_skill=True)
        code, message = catalog_lint.lint_repo(root)
        self.assertEqual(code, 2)
        self.assertIn("MISSING:", message)
        self.assertTrue(
            message.rstrip().endswith(str(catalog_lint.SKILL_REL))
            or str(catalog_lint.SKILL_REL) in message
        )

    def test_empty_root_exit_2_lists_all_five_missing(self) -> None:
        root = self.base / "empty"
        root.mkdir()
        code, message = catalog_lint.lint_repo(root)
        self.assertEqual(code, 2)
        self.assertEqual(message.count("MISSING:"), 5)
        for rel in (
            catalog_lint.CATALOG_REL,
            catalog_lint.SKILL_REL,
            catalog_lint.ROUTE_REL,
            catalog_lint.ROUTE_TS_REL,
            catalog_lint.REGISTRY_REL,
        ):
            self.assertIn(str(rel), message)

    def test_missing_root_does_not_raise(self) -> None:
        code, message = catalog_lint.lint_repo(self.base / "does-not-exist")
        self.assertEqual(code, 2)
        self.assertIn("MISSING:", message)

    def test_main_missing_repo_exit_2(self) -> None:
        code, out = catalog_lint.run_main(self.base / "nope")
        self.assertEqual(code, 2)
        self.assertIn("MISSING:", out)


class TestTwinParsers(CatalogLintCase):
    PY_SNIPPET = (
        "_ENTRIES = [\n"
        '    {"entry": "alpha-entry", "shape": "Alpha shape",\n'
        '     "workbook": "wb#alpha", "done_check": "alpha done",\n'
        '     "patterns": [(r"alpha shape", 4), (r"\\balpha\\b", 2)]},\n'
        '    {"entry": "fallback", "shape": "Anything else",\n'
        '     "workbook": "wb", "done_check": "fallback done", "patterns": []},\n'
        "]\n"
        'PRIORITY = ["alpha-entry", "fallback"]\n'
        "CONFIDENCE_THRESHOLD = 2\n"
    )
    TS_SNIPPET = (
        "const CONFIDENCE_THRESHOLD = 2;\n\n"
        "const ENTRIES: SuiteEntry[] = [\n"
        "  {\n"
        '    entry: "alpha-entry",\n'
        '    shape: "Alpha shape",\n'
        '    workbook: "wb#alpha",\n'
        '    done_check: "alpha done",\n'
        "    patterns: [\n"
        '      ["alpha shape", 4],\n'
        '      ["\\\\balpha\\\\b", 2],\n'
        "    ],\n"
        "  },\n"
        "  {\n"
        '    entry: "fallback",\n'
        '    shape: "Anything else",\n'
        '    workbook: "wb",\n'
        '    done_check: "fallback done",\n'
        "    patterns: [],\n"
        "  },\n"
        "];\n\n"
        "const PRIORITY: string[] = [\n"
        '  "alpha-entry",\n'
        '  "fallback",\n'
        "];\n"
    )

    def test_py_and_ts_tables_parse_equal(self) -> None:
        py_table = catalog_lint.parse_route_table_py(self.PY_SNIPPET)
        ts_table = catalog_lint.parse_route_table_ts(self.TS_SNIPPET)
        self.assertEqual(catalog_lint.twin_parity_diffs(py_table, ts_table), [])
        self.assertEqual(py_table["threshold"], 2)
        self.assertEqual(py_table["priority"], ["alpha-entry", "fallback"])
        self.assertEqual(
            py_table["entries"][0]["patterns"],
            [("alpha shape", 4), ("\\balpha\\b", 2)],
        )

    def test_ts_escape_decoding(self) -> None:
        self.assertEqual(catalog_lint._decode_ts_string(r"\\bword\\b"), "\\bword\\b")
        self.assertEqual(catalog_lint._decode_ts_string(r"a\"b"), 'a"b')

    def test_parity_diffs_name_field_and_entry(self) -> None:
        py_table = catalog_lint.parse_route_table_py(self.PY_SNIPPET)
        ts_table = catalog_lint.parse_route_table_ts(
            self.TS_SNIPPET.replace("alpha done", "alpha finished")
        )
        diffs = catalog_lint.twin_parity_diffs(py_table, ts_table)
        self.assertEqual(len(diffs), 1)
        self.assertIn("alpha-entry", diffs[0])
        self.assertIn("done_check", diffs[0])


class TestTwinLint(CatalogLintCase):
    def _rewrite_ts(self, root: Path, old: str, new: str) -> None:
        ts_path = root / catalog_lint.ROUTE_TS_REL
        text = ts_path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        ts_path.write_text(text.replace(old, new), encoding="utf-8")

    def test_quartet_in_sync_exit_0_reports_twin_parity(self) -> None:
        root = self.base / "quartet"
        catalog_lint.write_trio(root)
        code, message = catalog_lint.lint_repo(root)
        self.assertEqual(code, 0, message)
        self.assertIn("trio in sync (2 entries)", message)
        self.assertIn("TS twin in parity (4 entries", message)

    def test_ts_done_check_drift_exit_1(self) -> None:
        root = self.base / "tsdrift"
        catalog_lint.write_trio(root)
        self._rewrite_ts(root, "beta done when checked", "beta done when unchecked")
        code, message = catalog_lint.lint_repo(root)
        self.assertEqual(code, 1)
        self.assertIn("TWIN DRIFT", message)
        self.assertIn("beta-entry", message)
        self.assertIn("done_check", message)

    def test_ts_pattern_weight_drift_exit_1(self) -> None:
        root = self.base / "tsweight"
        catalog_lint.write_trio(root)
        self._rewrite_ts(root, '["beta shape", 4]', '["beta shape", 3]')
        code, message = catalog_lint.lint_repo(root)
        self.assertEqual(code, 1)
        self.assertIn("TWIN DRIFT", message)
        self.assertIn("beta-entry", message)
        self.assertIn("pattern 0", message)

    def test_ts_priority_reorder_exit_1(self) -> None:
        root = self.base / "tspriority"
        catalog_lint.write_trio(root)
        self._rewrite_ts(
            root,
            '  "alpha-entry",\n  "beta-entry",',
            '  "beta-entry",\n  "alpha-entry",',
        )
        code, message = catalog_lint.lint_repo(root)
        self.assertEqual(code, 1)
        self.assertIn("TWIN DRIFT", message)
        self.assertIn("PRIORITY", message)

    def test_ts_entry_removed_exit_1(self) -> None:
        root = self.base / "tsremoved"
        catalog_lint.write_trio(root)
        ts_path = root / catalog_lint.ROUTE_TS_REL
        text = ts_path.read_text(encoding="utf-8")
        start = text.index('  {\n    entry: "beta-entry",')
        end = text.index("  },", start) + len("  },\n")
        ts_path.write_text(text[:start] + text[end:], encoding="utf-8")
        code, message = catalog_lint.lint_repo(root)
        self.assertEqual(code, 1)
        self.assertIn("TWIN DRIFT", message)
        self.assertIn("entry count differs", message)

    def test_missing_ts_file_exit_2(self) -> None:
        root = self.base / "nots"
        catalog_lint.write_trio(root, omit_ts=True)
        code, message = catalog_lint.lint_repo(root)
        self.assertEqual(code, 2)
        self.assertIn("MISSING:", message)
        self.assertIn(str(catalog_lint.ROUTE_TS_REL), message)


class TestRealRepoAndSelfTest(CatalogLintCase):
    def test_real_repo_quartet_in_sync_read_only(self) -> None:
        code, message = catalog_lint.lint_repo(REPO_ROOT)
        self.assertEqual(code, 0, message)

    def test_self_test_returns_0(self) -> None:
        # self_test prints PASS lines; keep unittest output clean-ish.
        import contextlib
        import io

        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(catalog_lint.self_test(), 0)


if __name__ == "__main__":
    unittest.main()
