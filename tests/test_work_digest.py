"""Stdlib unittest suite for omp-plugin/scripts/work_digest.py.

Subprocess pattern (mirrors tests/test_planning_health.py): every
test runs the script via ``[sys.executable, script, ...]`` against
tempfile fixtures, pinning exact exit codes (0/1/2) and exact digest
contents. The --events-file fixture leg is the proven leg; the live
git leg is pinned only to its honest-unavailable behavior outside a
repository, never to host git output.
Run: python3 -m unittest tests.test_work_digest
  or: python3 -m unittest discover -s tests -p 'test_work_digest.py'
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "work_digest.py"

EVENTS = [
    {"sha": "bbb", "date": "2026-01-02", "subject": "second",
     "files": ["src/b.py", "src/a.py", "src/b.py"]},
    {"sha": "aaa", "date": "2026-01-01T10:00:00Z", "subject": "first",
     "files": ["src/a.py", "README.md"]},
    {"sha": "aaa", "date": "2026-01-01", "subject": "duplicate sha",
     "files": ["ignored.py"]},
]
EXPECTED_COMPLETED = [
    {"date": "2026-01-01", "files": ["README.md", "src/a.py"],
     "sha": "aaa", "subject": "first"},
    {"date": "2026-01-02", "files": ["src/a.py", "src/b.py"],
     "sha": "bbb", "subject": "second"},
]


class WorkDigestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def write_events(self, payload: object, name: str="events.json") -> Path:
        path = self.tmp / name
        if isinstance(payload, str):
            path.write_text(payload, encoding="utf-8")
        else:
            path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(proc.stdout)
        return data


class TestCleanDigest(WorkDigestCase):
    def test_exact_digest_contents(self) -> None:
        events = self.write_events(EVENTS)
        proc = self.run_cli("--events-file", str(events))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(
            set(result),
            {"by_day", "changed_files", "completed", "findings", "source"},
        )
        self.assertEqual(result["completed"], EXPECTED_COMPLETED)
        self.assertEqual(result["by_day"], {
            "2026-01-01": ["first"], "2026-01-02": ["second"]})
        self.assertEqual(
            result["changed_files"], ["README.md", "src/a.py", "src/b.py"])
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["source"], "events-file")

    def test_mapping_payload_with_events_list(self) -> None:
        events = self.write_events({"events": EVENTS})
        proc = self.run_cli("--events-file", str(events))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.payload(proc)["completed"], EXPECTED_COMPLETED)

    def test_deterministic_on_rerun(self) -> None:
        events = self.write_events(EVENTS)
        first = self.run_cli("--events-file", str(events))
        second = self.run_cli("--events-file", str(events))
        self.assertEqual(first.stdout, second.stdout)


class TestEmptyRange(WorkDigestCase):
    def test_empty_list_exits_1_with_finding(self) -> None:
        events = self.write_events([])
        proc = self.run_cli("--events-file", str(events))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(result["completed"], [])
        self.assertEqual(result["changed_files"], [])
        self.assertEqual(result["by_day"], {})
        self.assertEqual(
            [f["code"] for f in result["findings"]], ["empty_range"])


class TestLiveLegUnavailable(WorkDigestCase):
    def test_non_repository_root_is_honestly_unavailable(self) -> None:
        # Whether or not git is installed on the host, a plain temp
        # dir is not a git repository: the live leg must report
        # unavailable (exit 1), never fabricate a digest.
        proc = self.run_cli("--root", str(self.tmp))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(result["source"], "unavailable")
        self.assertEqual(result["completed"], [])
        self.assertEqual(
            [f["code"] for f in result["findings"]],
            ["git_log_unavailable"])


class TestUsage(WorkDigestCase):
    def test_malformed_json_exits_2(self) -> None:
        events = self.write_events("not json\n")
        proc = self.run_cli("--events-file", str(events))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_missing_events_file_exits_2(self) -> None:
        proc = self.run_cli("--events-file", str(self.tmp / "nope.json"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_event_without_sha_exits_2(self) -> None:
        events = self.write_events([
            {"date": "2026-01-01", "subject": "nope", "files": []}])
        proc = self.run_cli("--events-file", str(events))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_event_with_impossible_date_exits_2(self) -> None:
        events = self.write_events([
            {"sha": "x", "date": "2026-02-30", "subject": "nope",
             "files": []}])
        proc = self.run_cli("--events-file", str(events))
        self.assertEqual(proc.returncode, 2)

    def test_event_with_non_list_files_exits_2(self) -> None:
        events = self.write_events([
            {"sha": "x", "date": "2026-01-01", "subject": "nope",
             "files": "src/a.py"}])
        proc = self.run_cli("--events-file", str(events))
        self.assertEqual(proc.returncode, 2)

    def test_missing_root_dir_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.tmp / "nope"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_help_exits_0(self) -> None:
        proc = self.run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--events-file", proc.stdout)
        self.assertIn("--root", proc.stdout)


class TestSelfTest(WorkDigestCase):
    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)
        self.assertNotIn("FAIL ", proc.stdout)


if __name__ == "__main__":
    unittest.main()
