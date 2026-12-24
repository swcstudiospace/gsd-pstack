"""Stdlib unittest suite for omp-plugin/scripts/uat_test_plan.py.

The fixture is the script's own VERIFICATION-shaped document: a
checklist (checked+evidence, checked unproven, unchecked, empty),
criterion headings (evidenced, unmapped), a UAT table (passed,
missing) and a numbered acceptance section (evidenced, unmapped),
plus numbered prose under a non-criteria heading that must not be
picked up.  The core contract under test: every criterion line in
the fixture lands in exactly one case-or-gap entry, with the correct
1-based source line.
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "uat_test_plan.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("uat_test_plan_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


uat_test_plan = _load()
FIXTURE = uat_test_plan.FIXTURE
FIXTURE_LINES = FIXTURE.splitlines()


def line_of(fragment: str) -> int:
    """1-based line number of the first fixture line containing fragment."""
    return next(i + 1 for i, raw in enumerate(FIXTURE_LINES) if fragment in raw)


EMPTY_LINE = next(i + 1 for i, raw in enumerate(FIXTURE_LINES) if raw.strip() == "- [x]")

# fragment -> (kind, evidence_path)
EXPECTED = {
    "Login succeeds": ("implemented-and-evidenced", "tests/test_login.py"),
    "Session persists": ("implemented-unproven", None),
    "Password reset": ("missing", None),
    "Dashboard renders": ("implemented-and-evidenced", "src/dashboard.ts"),
    "Legacy export": ("gap", None),
    "Chart updates": ("implemented-and-evidenced", "src/chart.tsx"),
    "Offline notice": ("missing", None),
    "Billing invoice": ("implemented-and-evidenced", "src/billing.py"),
    "Trial banner": ("gap", None),
}
EXPECTED_LINES = sorted({line_of(fragment) for fragment in EXPECTED} | {EMPTY_LINE})


class UatTestPlanCase(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = uat_test_plan.build_plan(FIXTURE, "13-VERIFICATION.md")
        self.by_line = {case["source_line"]: case for case in self.plan["cases"]}


class TestEveryCriterionExactlyOnce(UatTestPlanCase):
    def test_every_criterion_line_lands_in_exactly_one_case_or_gap(self) -> None:
        source_lines = [case["source_line"] for case in self.plan["cases"]]
        self.assertEqual(sorted(source_lines), EXPECTED_LINES)
        self.assertEqual(len(set(source_lines)), len(source_lines))

    def test_ids_are_sequential_over_cases_and_gaps(self) -> None:
        self.assertEqual(
            [case["id"] for case in self.plan["cases"]],
            [f"TC-{n:03d}" for n in range(1, len(self.plan["cases"]) + 1)],
        )

    def test_line_numbers_are_1_based_positions_in_the_document(self) -> None:
        self.assertEqual(line_of("Login succeeds"), 10)
        self.assertEqual(self.by_line[10]["source_line"], 10)
        for fragment in EXPECTED:
            with self.subTest(fragment=fragment):
                self.assertIn(line_of(fragment), self.by_line)

    def test_numbered_prose_outside_criteria_section_is_not_a_criterion(self) -> None:
        self.assertNotIn(line_of("Not a criterion"), self.by_line)


class TestClassification(UatTestPlanCase):
    def test_kinds_and_evidence_paths(self) -> None:
        for fragment, (kind, evidence) in EXPECTED.items():
            with self.subTest(fragment=fragment):
                case = self.by_line[line_of(fragment)]
                self.assertEqual(case["kind"], kind)
                self.assertEqual(case["evidence_path"], evidence)

    def test_gap_entries_carry_detail_and_non_gaps_do_not(self) -> None:
        for case in self.plan["cases"]:
            with self.subTest(source_line=case["source_line"]):
                if case["kind"] == "gap":
                    self.assertTrue(case["detail"])
                else:
                    self.assertNotIn("detail", case)

    def test_empty_checklist_line_is_a_gap_never_dropped(self) -> None:
        case = self.by_line[EMPTY_LINE]
        self.assertEqual(case["kind"], "gap")
        self.assertEqual(case["criterion"], "")
        self.assertIn("empty", case["detail"])

    def test_table_criterion_text_is_the_second_cell(self) -> None:
        self.assertEqual(
            self.by_line[line_of("Chart updates")]["criterion"],
            "Chart updates on filter change",
        )

    def test_case_shape_is_exactly_the_spec_keys(self) -> None:
        for case in self.plan["cases"]:
            keys = {"id", "criterion", "source_line", "kind", "evidence_path"}
            if case["kind"] == "gap":
                keys |= {"detail"}
            self.assertEqual(set(case), keys)


class TestPhaseDerivation(unittest.TestCase):
    def test_frontmatter_phase_wins(self) -> None:
        plan = uat_test_plan.build_plan(FIXTURE, "13-VERIFICATION.md")
        self.assertEqual(plan["phase"], "13")

    def test_heading_phase_when_no_frontmatter(self) -> None:
        plan = uat_test_plan.build_plan("# Phase 7: Thing\n\n- [x] Done thing\n", "x.md")
        self.assertEqual(plan["phase"], "7")

    def test_filename_phase_when_no_frontmatter_or_heading(self) -> None:
        plan = uat_test_plan.build_plan("- [x] Done thing\n", "42-UAT.md")
        self.assertEqual(plan["phase"], "42")

    def test_unknown_phase_and_override(self) -> None:
        plan = uat_test_plan.build_plan("- [x] Done thing\n", "UAT.md")
        self.assertEqual(plan["phase"], "unknown")
        overridden = uat_test_plan.build_plan(FIXTURE, "13-VERIFICATION.md", phase_override="99")
        self.assertEqual(overridden["phase"], "99")


class TestCriteriaSectionHeadings(unittest.TestCase):
    def test_substring_headings_are_not_criteria_sections(self) -> None:
        for heading in ("Latest updates", "Protest notes"):
            with self.subTest(heading=heading):
                self.assertFalse(uat_test_plan._is_criteria_section(heading))

    def test_whole_word_headings_are_criteria_sections(self) -> None:
        for heading in ("Test criteria", "Acceptance checklist", "UAT criteria"):
            with self.subTest(heading=heading):
                self.assertTrue(uat_test_plan._is_criteria_section(heading))

    def test_numbered_items_only_collected_under_criteria_headings(self) -> None:
        doc = (
            "## Latest updates\n\n"
            "1. Shipped the thing\n\n"
            "## Acceptance criteria\n\n"
            "1. Real criterion\n"
        )
        plan = uat_test_plan.build_plan(doc, "x.md")
        texts = [case["criterion"] for case in plan["cases"]]
        self.assertEqual(texts, ["Real criterion"])

    def test_numbered_items_under_subheading_of_criteria_section(self) -> None:
        # F-20: a subheading deeper than the criteria heading keeps
        # criteria mode; numbered items under it are still collected.
        doc = (
            "## Acceptance criteria\n\n"
            "### Login\n\n"
            "1. User can log in\n"
            "2. Bad password is rejected\n"
        )
        plan = uat_test_plan.build_plan(doc, "x.md")
        texts = [case["criterion"] for case in plan["cases"]]
        self.assertEqual(
            texts,
            ["User can log in", "Bad password is rejected"],
        )

    def test_peer_non_criteria_heading_exits_criteria_mode(self) -> None:
        doc = (
            "## Acceptance criteria\n\n"
            "### Login\n\n"
            "1. User can log in\n\n"
            "## Notes\n\n"
            "1. Not a criterion\n"
        )
        plan = uat_test_plan.build_plan(doc, "x.md")
        texts = [case["criterion"] for case in plan["cases"]]
        self.assertEqual(texts, ["User can log in"])


class TestParserEdges(unittest.TestCase):
    def test_wrapped_checklist_continuation_folds_and_supplies_evidence(self) -> None:
        doc = (
            "## Criteria\n\n"
            "- [x] Invoice PDF downloads from the billing page —\n"
            "  evidence: `src/billing.py`\n"
            "- [x] Second criterion\n"
        )
        plan = uat_test_plan.build_plan(doc, "x.md")
        lines = {case["source_line"]: case for case in plan["cases"]}
        self.assertEqual(sorted(lines), [3, 5])
        self.assertEqual(lines[3]["kind"], "implemented-and-evidenced")
        self.assertEqual(lines[3]["evidence_path"], "src/billing.py")
        self.assertIn("evidence:", lines[3]["criterion"])
        self.assertEqual(lines[5]["kind"], "implemented-unproven")

    def test_backticked_evidence_on_continuation_beats_bare_on_criterion_line(self) -> None:
        block = [
            "- [x] Done via src/bare.py in prose",
            "  evidence: `src/backticked.py`",
        ]
        self.assertEqual(
            uat_test_plan.find_evidence_path(block), "src/backticked.py"
        )
        doc = (
            "## Criteria\n\n"
            "- [x] Done via src/bare.py in prose\n"
            "  evidence: `src/backticked.py`\n"
            "- [x] Second criterion\n"
        )
        plan = uat_test_plan.build_plan(doc, "x.md")
        lines = {case["source_line"]: case for case in plan["cases"]}
        self.assertEqual(lines[3]["kind"], "implemented-and-evidenced")
        self.assertEqual(lines[3]["evidence_path"], "src/backticked.py")

    def test_heading_missing_status_word_in_body_is_missing(self) -> None:
        doc = "## Test cases\n\n### Criterion: Export\n\nStatus: missing.\n"
        plan = uat_test_plan.build_plan(doc, "x.md")
        self.assertEqual(plan["cases"][0]["kind"], "missing")
        self.assertEqual(plan["cases"][0]["source_line"], 3)

    def test_document_without_criteria_emits_empty_cases(self) -> None:
        plan = uat_test_plan.build_plan("# Notes\n\nplain prose\n", "x.md")
        self.assertEqual(plan["cases"], [])

    def test_building_twice_is_deterministic(self) -> None:
        first = uat_test_plan.build_plan(FIXTURE, "13-VERIFICATION.md")
        second = uat_test_plan.build_plan(FIXTURE, "13-VERIFICATION.md")
        self.assertEqual(first, second)


class TestCli(unittest.TestCase):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_cli_emits_plan_json_on_stdout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "13-VERIFICATION.md"
            target.write_text(FIXTURE, encoding="utf-8")
            proc = self.run_cli(str(target))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        emitted = json.loads(proc.stdout)
        self.assertEqual(emitted, uat_test_plan.build_plan(FIXTURE, "13-VERIFICATION.md"))
        self.assertEqual(sorted(case["source_line"] for case in emitted["cases"]), EXPECTED_LINES)

    def test_cli_missing_input_exits_1_with_json_error(self) -> None:
        proc = self.run_cli("definitely-missing-uat.md")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("error", json.loads(proc.stderr))

    def test_self_test_passes(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("FAIL ", proc.stdout)


if __name__ == "__main__":
    unittest.main()
