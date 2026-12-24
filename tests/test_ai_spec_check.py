"""Stdlib unittest suite for omp-plugin/scripts/ai_spec_check.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
no network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_ai_spec_check
"""

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "ai_spec_check.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "ai_spec_check_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ai_spec_check = _load()

@contextlib.contextmanager
def unreadable_named(name: str) -> Any:
    """Patch Path.read_text to raise PermissionError for ``name`` only."""
    real_read_text = Path.read_text

    def fake_read_text(self: Path, *args: Any, **kwargs: Any) -> str:
        if self.name == name:
            raise PermissionError(13, "Permission denied", str(self))
        return real_read_text(self, *args, **kwargs)

    with mock.patch.object(Path, "read_text", fake_read_text):
        yield

PARTIAL_SPEC = (
    "# AI-SPEC — Phase 1: Demo\n\n"
    "## Section 1 — Failure Modes\n\nHallucinated citations.\n\n"
    "## Section 5 — Evaluation Strategy\n\n"
    "- Latency budget stays under two seconds\n"
    "- Refusals stay polite\n\n"
    "## Section 6 — Guardrails\n"
)

EVAL_REVIEW = (
    "# EVAL-REVIEW — Phase 1: Demo\n\n"
    "## Dimension Coverage\n\n"
    "| Dimension | Status | Measurement | Finding |\n"
    "|-----------|--------|-------------|---------|\n"
    "| Latency budget stays under two seconds | COVERED | Automated "
    "| benchmark output recorded in bench/results.json |\n"
    "| Refusals stay polite | MISSING | Automated | no eval found |\n\n"
    "## Files Found\n\n- bench/results.json\n"
)


class AiSpecCheckCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.root.mkdir(parents=True)

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_complete(self) -> None:
        self.write("AI-SPEC.md", ai_spec_check.SPEC_COMPLETE)
        self.write("EVAL-REVIEW.md", ai_spec_check.EVAL_COMPLETE)
        self.write("tests/eval/test_completion.py", "def test_ok():\n    pass\n")

    def run_cli(self, *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(self.root), *extra],
            capture_output=True, text=True, check=False)


class TestSpecMissing(AiSpecCheckCase):
    def test_report_shape_and_exit_code(self) -> None:
        report, code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", None)
        self.assertEqual(code, 1)
        self.assertFalse(report["spec_present"])
        self.assertEqual(report["claims"], [])
        self.assertEqual(len(report["sections"]), 9)
        self.assertTrue(
            all(s["present"] is False for s in report["sections"]))

    def test_cli_exit_1_with_json(self) -> None:
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 1)
        parsed = json.loads(proc.stdout)
        self.assertFalse(parsed["spec_present"])


class TestSectionsMissing(AiSpecCheckCase):
    def test_partial_spec_flags(self) -> None:
        self.write("AI-SPEC.md", PARTIAL_SPEC)
        report, code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", None)
        self.assertEqual(code, 0)
        present = {s["name"]: s["present"] for s in report["sections"]}
        self.assertTrue(present["Failure Modes"])
        self.assertTrue(present["Evaluation Strategy"])
        self.assertFalse(present["Guardrails"])  # heading, empty body
        self.assertFalse(present["Production Monitoring"])
        self.assertFalse(present["Framework Selection"])

    def test_bullet_claims_without_table(self) -> None:
        self.write("AI-SPEC.md", PARTIAL_SPEC)
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", None)
        texts = [c["text"] for c in report["claims"]]
        self.assertEqual(
            texts,
            ["Latency budget stays under two seconds",
             "Refusals stay polite"])
        self.assertEqual([c["id"] for c in report["claims"]],
                         ["CLM-1", "CLM-2"])


class TestClaimStatuses(AiSpecCheckCase):
    def test_unchecked_without_eval_review(self) -> None:
        self.write_complete()
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", None)
        self.assertTrue(report["claims"])
        self.assertTrue(
            all(c["status"] == "unchecked" for c in report["claims"]))

    def test_unchecked_when_eval_path_missing(self) -> None:
        self.write_complete()
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", "NOPE-EVAL-REVIEW.md")
        self.assertTrue(
            all(c["status"] == "unchecked" for c in report["claims"]))

    def test_evidenced_unproven_missing(self) -> None:
        self.write_complete()
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", "EVAL-REVIEW.md")
        by_id = {c["id"]: c for c in report["claims"]}
        self.assertEqual(by_id["CLM-1"]["status"],
                         "implemented-and-evidenced")
        self.assertEqual(by_id["CLM-1"]["evidence_path"],
                         "tests/eval/test_completion.py")
        self.assertEqual(by_id["CLM-2"]["status"],
                         "implemented-unproven")
        self.assertEqual(by_id["CLM-3"]["status"], "missing")

    def test_unmatched_claim_is_missing(self) -> None:
        self.write("AI-SPEC.md", PARTIAL_SPEC)
        self.write("EVAL-REVIEW.md", EVAL_REVIEW.replace(
            "Refusals stay polite", "Something else entirely"))
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", "EVAL-REVIEW.md")
        by_id = {c["id"]: c for c in report["claims"]}
        self.assertEqual(by_id["CLM-2"]["status"], "missing")
        self.assertEqual(by_id["CLM-1"]["status"],
                         "implemented-unproven")


class TestEvidenceInvariant(AiSpecCheckCase):
    def test_no_status_without_evidence_path(self) -> None:
        self.write_complete()
        self.write("bench/results.json", "{}\n")
        self.write("AI-SPEC.md", PARTIAL_SPEC)
        self.write("EVAL-REVIEW.md", EVAL_REVIEW)
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", "EVAL-REVIEW.md")
        for claim in report["claims"]:
            if claim["status"] == "implemented-and-evidenced":
                self.assertIn("evidence_path", claim)
                self.assertTrue(claim["evidence_path"])
                self.assertTrue((self.root / claim["evidence_path"]).is_file())
            else:
                self.assertNotIn("evidence_path", claim)
        by_id = {c["id"]: c for c in report["claims"]}
        self.assertEqual(by_id["CLM-1"]["status"],
                         "implemented-and-evidenced")
        self.assertEqual(by_id["CLM-1"]["evidence_path"],
                         "bench/results.json")


class TestEvidenceOutsideRepo(AiSpecCheckCase):
    def test_outside_repo_evidence_is_unproven(self) -> None:
        outside = Path(self._tmp.name) / "outside.py"
        outside.write_text("# outside the repo\n", encoding="utf-8")
        self.write("AI-SPEC.md", PARTIAL_SPEC)
        self.write(
            "EVAL-REVIEW.md",
            EVAL_REVIEW.replace("bench/results.json", "../outside.py"),
        )
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", "EVAL-REVIEW.md")
        by_id = {c["id"]: c for c in report["claims"]}
        self.assertEqual(by_id["CLM-1"]["status"], "implemented-unproven")
        self.assertNotIn("evidence_path", by_id["CLM-1"])


class TestAbsoluteEvidencePath(AiSpecCheckCase):
    """F-22: a leading '/' must survive PATH_TOKEN_RE so the absolute
    branch in _resolve_evidence is reachable; repo containment (F-1)
    then applies to the resolved absolute path."""

    def test_path_tokens_preserve_leading_slash(self) -> None:
        tokens = ai_spec_check._path_tokens(
            "see /tests/eval/test.py and /file.py done")
        self.assertIn("/tests/eval/test.py", tokens)
        self.assertIn("/file.py", tokens)

    def test_absolute_inside_repo_is_evidenced_with_relative_path(self) -> None:
        evidence = self.write("tests/eval/test.py", "def test_ok():\n    pass\n")
        self.write("AI-SPEC.md", PARTIAL_SPEC)
        self.write(
            "EVAL-REVIEW.md",
            EVAL_REVIEW.replace("bench/results.json", str(evidence.resolve())),
        )
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", "EVAL-REVIEW.md")
        by_id = {c["id"]: c for c in report["claims"]}
        self.assertEqual(by_id["CLM-1"]["status"],
                         "implemented-and-evidenced")
        self.assertEqual(by_id["CLM-1"]["evidence_path"],
                         "tests/eval/test.py")

    def test_absolute_outside_repo_is_unproven(self) -> None:
        outside = Path(self._tmp.name) / "outside.py"
        outside.write_text("# outside the repo\n", encoding="utf-8")
        self.write("AI-SPEC.md", PARTIAL_SPEC)
        self.write(
            "EVAL-REVIEW.md",
            EVAL_REVIEW.replace("bench/results.json", str(outside.resolve())),
        )
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", "EVAL-REVIEW.md")
        by_id = {c["id"]: c for c in report["claims"]}
        self.assertEqual(by_id["CLM-1"]["status"], "implemented-unproven")
        self.assertNotIn("evidence_path", by_id["CLM-1"])


class TestLeadingDotPathTokens(AiSpecCheckCase):
    """Muse F-1 (PR #33): _path_tokens must never strip a leading
    ``.`` -- ``token.strip('.,...')`` turned ``./bench/results.json``
    into ``/bench/results.json`` and ``.github/workflows/ci.yml``
    into ``github/workflows/ci.yml``, so resolution missed.
    Trailing punctuation stripping (and F-22 leading ``/``) stays."""

    def test_dot_slash_token_preserved_verbatim(self) -> None:
        tokens = ai_spec_check._path_tokens(
            "see ./bench/results.json done")
        self.assertIn("./bench/results.json", tokens)
        self.assertNotIn("/bench/results.json", tokens)

    def test_dot_directory_token_preserved_verbatim(self) -> None:
        tokens = ai_spec_check._path_tokens(
            "see .github/workflows/ci.yml done")
        self.assertIn(".github/workflows/ci.yml", tokens)
        self.assertNotIn("github/workflows/ci.yml", tokens)

    def test_trailing_punctuation_still_stripped(self) -> None:
        tokens = ai_spec_check._path_tokens(
            "bench/results.json. ./bench/results.json, "
            ".github/workflows/ci.yml; bench/results.json:")
        self.assertIn("bench/results.json", tokens)
        self.assertIn("./bench/results.json", tokens)
        self.assertIn(".github/workflows/ci.yml", tokens)
        for token in tokens:
            self.assertFalse(token.endswith((".", ",", ";", ":")))

    def test_dot_slash_evidence_resolves(self) -> None:
        self.write("bench/results.json", "{}\n")
        self.write("AI-SPEC.md", PARTIAL_SPEC)
        self.write(
            "EVAL-REVIEW.md",
            EVAL_REVIEW.replace(
                "bench/results.json", "./bench/results.json"),
        )
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", "EVAL-REVIEW.md")
        by_id = {c["id"]: c for c in report["claims"]}
        self.assertEqual(by_id["CLM-1"]["status"],
                         "implemented-and-evidenced")
        self.assertEqual(by_id["CLM-1"]["evidence_path"],
                         "bench/results.json")

    def test_dot_directory_evidence_resolves(self) -> None:
        self.write(".github/workflows/ci.yml", "name: ci\n")
        self.write("AI-SPEC.md", PARTIAL_SPEC)
        self.write(
            "EVAL-REVIEW.md",
            EVAL_REVIEW.replace(
                "bench/results.json", ".github/workflows/ci.yml"),
        )
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", "EVAL-REVIEW.md")
        by_id = {c["id"]: c for c in report["claims"]}
        self.assertEqual(by_id["CLM-1"]["status"],
                         "implemented-and-evidenced")
        self.assertEqual(by_id["CLM-1"]["evidence_path"],
                         ".github/workflows/ci.yml")


class TestFilesFoundDoesNotEvidence(AiSpecCheckCase):
    def test_covered_row_with_missing_finding_file_is_unproven(self) -> None:
        # F-8: Files Found tokens must not evidence a COVERED claim whose
        # own Finding cites only a missing file.
        self.write("bench/results.json", "{}\n")
        self.write("AI-SPEC.md", PARTIAL_SPEC)
        self.write(
            "EVAL-REVIEW.md",
            "# EVAL-REVIEW — Phase 1: Demo\n\n"
            "## Dimension Coverage\n\n"
            "| Dimension | Status | Measurement | Finding |\n"
            "|-----------|--------|-------------|---------|\n"
            "| Latency budget stays under two seconds | COVERED | Automated "
            "| benchmark output recorded in missing/results.json |\n"
            "| Refusals stay polite | MISSING | Automated | no eval found |\n\n"
            "## Files Found\n\n- bench/results.json\n",
        )
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", "EVAL-REVIEW.md")
        by_id = {c["id"]: c for c in report["claims"]}
        self.assertEqual(by_id["CLM-1"]["status"], "implemented-unproven")
        self.assertNotIn("evidence_path", by_id["CLM-1"])


class TestSecondTableIgnored(AiSpecCheckCase):
    def test_only_first_table_rows_are_claims(self) -> None:
        spec = (
            "# AI-SPEC\n\n"
            "## Section 5 — Evaluation Strategy\n\n"
            "| Dimension | Notes |\n"
            "|---|---|\n"
            "| First table claim | n |\n\n"
            "Intervening prose.\n\n"
            "| Dimension | Notes |\n"
            "|---|---|\n"
            "| Second table claim | n |\n"
        )
        self.write("AI-SPEC.md", spec)
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", None)
        texts = [c["text"] for c in report["claims"]]
        self.assertEqual(texts, ["First table claim — n"])
        self.assertNotIn("Second table claim — n", texts)


class TestMatchRowBestMatch(AiSpecCheckCase):
    def test_exact_head_dimension_wins_over_earlier_shorter_row(self) -> None:
        # F-19: claim text is "Dimension - Rubric"; a shorter dimension
        # that merely appears inside the claim must not win over the
        # row whose dimension exactly equals the head part, whatever
        # the document order.
        short = {"dimension": "latency", "status": "missing", "finding": ""}
        exact = {
            "dimension": "latency budget stays under two seconds",
            "status": "covered",
            "finding": "bench/results.json",
        }
        for rows in ([short, exact], [exact, short]):
            with self.subTest(order=[r["dimension"] for r in rows]):
                row = ai_spec_check._match_row(
                    rows,
                    "Latency budget stays under two seconds — Automated benchmark",
                )
                self.assertIs(row, exact)

    def test_longest_substring_dimension_wins(self) -> None:
        short = {"dimension": "latency", "status": "missing", "finding": ""}
        longer = {
            "dimension": "latency budget stays",
            "status": "covered",
            "finding": "bench/results.json",
        }
        row = ai_spec_check._match_row(
            [short, longer],
            "Latency budget stays under two seconds in the benchmark harness",
        )
        self.assertIs(row, longer)


class TestShallowerHeadingTerminatesSection(AiSpecCheckCase):
    """F-25: a shallower heading also ends a section's span."""

    def test_empty_section_before_appendix_is_absent(self) -> None:
        self.write(
            "AI-SPEC.md",
            "# AI-SPEC\n\n"
            "## Section 7 — Production Monitoring\n\n"
            "# Appendix\n\nAppendix prose only.\n",
        )
        report, code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", None)
        self.assertEqual(code, 0)
        present = {s["name"]: s["present"] for s in report["sections"]}
        self.assertFalse(present["Production Monitoring"])

    def test_same_level_still_terminates(self) -> None:
        self.write(
            "AI-SPEC.md",
            "# AI-SPEC\n\n"
            "## Section 6 — Guardrails\n\n"
            "## Section 7 — Production Monitoring\n\nPhoenix tracing.\n",
        )
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", None)
        present = {s["name"]: s["present"] for s in report["sections"]}
        self.assertFalse(present["Guardrails"])
        self.assertTrue(present["Production Monitoring"])

    def test_deeper_subheading_body_still_counts(self) -> None:
        self.write(
            "AI-SPEC.md",
            "# AI-SPEC\n\n"
            "## Section 6 — Guardrails\n\n"
            "### Details\n\nAn output filter.\n",
        )
        report, _code = ai_spec_check.build_report(
            self.root, "AI-SPEC.md", None)
        present = {s["name"]: s["present"] for s in report["sections"]}
        self.assertTrue(present["Guardrails"])


class TestUnreadableSpec(AiSpecCheckCase):
    """F-26: an unreadable spec is the absent-spec report, exit 1."""

    def test_build_report_absent_shape(self) -> None:
        self.write("AI-SPEC.md", ai_spec_check.SPEC_COMPLETE)
        with unreadable_named("AI-SPEC.md"):
            report, code = ai_spec_check.build_report(
                self.root, "AI-SPEC.md", None)
        self.assertEqual(code, 1)
        self.assertFalse(report["spec_present"])
        self.assertEqual(report["claims"], [])
        self.assertEqual(len(report["sections"]), 9)
        self.assertTrue(
            all(s["present"] is False for s in report["sections"]))

    def test_main_exit_1_json_no_traceback(self) -> None:
        self.write("AI-SPEC.md", ai_spec_check.SPEC_COMPLETE)
        out, err = io.StringIO(), io.StringIO()
        with unreadable_named("AI-SPEC.md"):
            with contextlib.redirect_stdout(out):
                with contextlib.redirect_stderr(err):
                    code = ai_spec_check.main(["--repo", str(self.root)])
        self.assertEqual(code, 1)
        self.assertEqual(err.getvalue(), "")
        self.assertFalse(json.loads(out.getvalue())["spec_present"])


class TestUnreadableEvalReview(AiSpecCheckCase):
    """F-26: an unreadable eval review is a usage-style input error.

    Shape choice (planning_health F-4 style): the eval path was
    explicitly supplied but cannot be read, so there is no spec
    finding to report -- JSON ``{"error": ...}`` on stderr, nothing
    on stdout, exit 2.
    """

    def test_build_report_error_code_2(self) -> None:
        self.write_complete()
        with unreadable_named("EVAL-REVIEW.md"):
            report, code = ai_spec_check.build_report(
                self.root, "AI-SPEC.md", "EVAL-REVIEW.md")
        self.assertEqual(code, 2)
        self.assertIn("EVAL-REVIEW.md", report["error"])
        self.assertIn("Permission denied", report["error"])

    def test_main_stderr_json_exit_2_stdout_empty(self) -> None:
        self.write_complete()
        out, err = io.StringIO(), io.StringIO()
        with unreadable_named("EVAL-REVIEW.md"):
            with contextlib.redirect_stdout(out):
                with contextlib.redirect_stderr(err):
                    code = ai_spec_check.main([
                        "--repo", str(self.root),
                        "--eval-review", "EVAL-REVIEW.md"])
        self.assertEqual(code, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertNotIn("Traceback", err.getvalue())
        parsed = json.loads(err.getvalue())
        self.assertIn("EVAL-REVIEW.md", parsed["error"])
        self.assertIn("Permission denied", parsed["error"])


class TestCliAndSelfTest(AiSpecCheckCase):
    def test_cli_byte_identical_twice(self) -> None:
        self.write_complete()
        first = self.run_cli("--eval-review", "EVAL-REVIEW.md")
        second = self.run_cli("--eval-review", "EVAL-REVIEW.md")
        self.assertEqual(first.returncode, 0)
        self.assertEqual(first.stdout, second.stdout)
        parsed = json.loads(first.stdout)
        self.assertTrue(parsed["spec_present"])
        self.assertEqual(len(parsed["claims"]), 3)

    def test_main_missing_spec_returns_1(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ai_spec_check.main(["--repo", str(self.root)])
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out.getvalue())["spec_present"])

    def test_self_test_passes(self) -> None:
        self.assertEqual(ai_spec_check._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
