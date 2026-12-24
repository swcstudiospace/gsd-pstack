"""Stdlib unittest suite for omp-plugin/scripts/pr_tidy_check.py.

Subprocess pattern (mirrors tests/test_planning_stats.py): every
test runs the script via ``[sys.executable, script, ...]`` against
tempfile JSON fixtures, pinning exact exit codes (0/1/2), finding
ids, severities and counts. No network, no writes outside temp
dirs.
Run: python3 -m unittest tests.test_pr_tidy_check
  or: python3 -m unittest discover -s tests -p 'test_pr_tidy_check.py'
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "pr_tidy_check.py"
TIDY_BODY = "TL;DR: Adds the widget.\n\nTests: unit tests pass.\n"


def pr(title: str="Add widget", body: str=TIDY_BODY, files: Sequence[dict[str, Any]]=()) -> dict[str, Any]:
    return {"title": title, "body": body, "files": list(files)}


def entry(path: str, added: int=10, deleted: int=0) -> dict[str, Any]:
    return {"path": path, "added": added, "deleted": deleted}


TIDY_FILES = [
    entry("src/widget.py", 40, 10),
    entry("tests/test_widget.py", 30, 0),
]


class PrTidyCheckCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def fixture(self, payload: object, name: str="pr.json") -> Path:
        path = self.tmp / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )

    def run_pr(self, payload: object, *extra: str) -> subprocess.CompletedProcess[str]:
        return self.run_cli("--input", str(self.fixture(payload)),
                            *extra)

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(proc.stdout)
        return data

    def ids(self, proc: subprocess.CompletedProcess[str]) -> set[str]:
        return {item["id"] for item in self.payload(proc)["findings"]}

    def severities(self, proc: subprocess.CompletedProcess[str]) -> dict[str, str]:
        return {item["id"]: item["severity"]
                for item in self.payload(proc)["findings"]}


class TestTidyPr(PrTidyCheckCase):
    def test_tidy_exits_0_with_exact_counts(self) -> None:
        proc = self.run_pr(pr(files=TIDY_FILES))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(set(result), {"findings", "counts"})
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["counts"], {
            "added": 70, "blockers": 0, "deleted": 10,
            "diff_lines": 80, "files": 2, "generated_files": 0,
            "max_diff_lines": 400, "max_files": 20,
            "source_files": 1, "test_files": 1, "total": 0,
            "warnings": 0,
        })

    def test_output_is_sorted_and_deterministic(self) -> None:
        path = self.fixture(pr(files=TIDY_FILES))
        first = self.run_cli("--input", str(path))
        second = self.run_cli("--input", str(path))
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout)
        result = self.payload(first)
        self.assertEqual(
            first.stdout,
            json.dumps(result, indent=2, sort_keys=True) + "\n")

    def test_summary_marker_also_satisfies_tldr(self) -> None:
        body = "## Summary\n\nAdds the widget.\n\nTests pass.\n"
        proc = self.run_pr(pr(body=body, files=TIDY_FILES))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.payload(proc)["findings"], [])


class TestBlockers(PrTidyCheckCase):
    def test_too_many_files_is_a_blocker(self) -> None:
        files = [entry("tests/test_%02d.py" % n, 1) for n in range(21)]
        proc = self.run_pr(pr(files=files))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(self.ids(proc), {"too_many_files"})
        self.assertEqual(self.severities(proc)["too_many_files"],
                         "blocker")

    def test_diff_too_large_is_a_blocker(self) -> None:
        files = [entry("tests/test_widget.py", 401, 0)]
        proc = self.run_pr(pr(files=files))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(self.ids(proc), {"diff_too_large"})
        self.assertEqual(self.payload(proc)["counts"]["diff_lines"],
                         401)

    def test_ceilings_are_overridable(self) -> None:
        proc = self.run_pr(pr(files=TIDY_FILES), "--max-files", "1")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("too_many_files", self.ids(proc))
        proc = self.run_pr(pr(files=TIDY_FILES), "--max-diff", "10")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("diff_too_large", self.ids(proc))

    def test_generated_only_diff_is_a_blocker(self) -> None:
        files = [entry("src/widget_pb2.py", 10, 2),
                 entry("generated/api.py", 5, 0)]
        proc = self.run_pr(pr(files=files))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(self.ids(proc), {"generated_only_diff"})
        self.assertEqual(
            self.payload(proc)["counts"]["generated_files"], 2)

    def test_generated_plus_source_is_not_generated_only(self) -> None:
        files = [entry("src/widget_pb2.py", 10, 2),
                 entry("src/widget.py", 10, 0),
                 entry("tests/test_widget.py", 10, 0)]
        proc = self.run_pr(pr(files=files))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.payload(proc)["findings"], [])

    def test_missing_test_change_is_a_blocker(self) -> None:
        proc = self.run_pr(pr(files=[entry("src/widget.py", 40, 10)]))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(self.ids(proc), {"missing_test_change"})
        self.assertEqual(
            self.severities(proc)["missing_test_change"], "blocker")

    def test_missing_test_change_case_insensitive_paths(self) -> None:
        proc = self.run_pr(pr(files=[entry("SRC/WIDGET.PY", 40, 10)]))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("missing_test_change", self.ids(proc))

    def test_docs_only_needs_no_test_change(self) -> None:
        proc = self.run_pr(pr(files=[entry("README.md", 5, 1)]))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.payload(proc)["findings"], [])

    def test_oversized_generated_pr_seeds_all_ceilings(self) -> None:
        files = [entry("generated/f%02d_pb2.py" % n, 30)
                 for n in range(21)]
        proc = self.run_pr(pr(title="Big regen", files=files))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(self.ids(proc), {
            "too_many_files", "diff_too_large", "generated_only_diff"})
        counts = self.payload(proc)["counts"]
        self.assertEqual(counts["files"], 21)
        self.assertEqual(counts["diff_lines"], 630)
        self.assertEqual(counts["blockers"], 3)


class TestDescriptionMarkers(PrTidyCheckCase):
    def test_blank_title_and_body_warn_without_blocking(self) -> None:
        proc = self.run_pr(pr(title="", body="", files=TIDY_FILES))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.ids(proc),
                         {"missing_title", "missing_description"})
        self.assertEqual(
            self.payload(proc)["counts"]["warnings"], 2)
        self.assertEqual(
            self.payload(proc)["counts"]["blockers"], 0)

    def test_missing_tldr_and_test_plan_warn(self) -> None:
        proc = self.run_pr(pr(body="Change.", files=TIDY_FILES))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.ids(proc),
                         {"missing_tldr", "missing_test_plan"})
        for severity in self.severities(proc).values():
            self.assertEqual(severity, "warning")

    def test_empty_diff_warns(self) -> None:
        proc = self.run_pr(pr(files=[]))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.ids(proc), {"empty_diff"})


class TestUsage(PrTidyCheckCase):
    def test_malformed_json_exits_2(self) -> None:
        bad = self.tmp / "bad.json"
        bad.write_text("not json\n", encoding="utf-8")
        proc = self.run_cli("--input", str(bad))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_missing_files_key_exits_2(self) -> None:
        proc = self.run_pr({"title": "x", "body": "y"})
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_missing_title_key_exits_2(self) -> None:
        proc = self.run_pr({"body": "y", "files": []})
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_negative_count_exits_2(self) -> None:
        proc = self.run_pr(pr(files=[entry("a.py", -1, 0)]))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_bool_count_exits_2(self) -> None:
        bad = pr(files=[{"path": "a.py", "added": True, "deleted": 0}])
        proc = self.run_pr(bad)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_blank_path_exits_2(self) -> None:
        proc = self.run_pr(pr(files=[entry("  ", 1, 0)]))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_missing_input_file_exits_2(self) -> None:
        proc = self.run_cli("--input", str(self.tmp / "nope.json"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_no_input_argument_exits_2(self) -> None:
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_negative_ceiling_exits_2(self) -> None:
        proc = self.run_pr(pr(files=TIDY_FILES), "--max-files", "-1")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_help_exits_0(self) -> None:
        proc = self.run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--input", proc.stdout)
        self.assertIn("--max-files", proc.stdout)


class TestSelfTest(PrTidyCheckCase):
    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)


if __name__ == "__main__":
    unittest.main()
