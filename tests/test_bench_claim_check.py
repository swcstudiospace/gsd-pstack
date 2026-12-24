"""Stdlib unittest suite for omp-plugin/scripts/bench_claim_check.py.

Subprocess pattern (mirrors tests/test_planning_stats.py): every test
runs the script via ``[sys.executable, script, ...]`` against tempfile
fixtures, pinning exact exit codes (0/1/2) and key JSON fields.
No network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_bench_claim_check
  or: python3 -m unittest discover -s tests -p 'test_bench_claim_check.py'
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "bench_claim_check.py"

CLEAN_CLAIMS = (
    "# Claims\n\n"
    "- Export is 30% faster at p50 (evidence: `runs/export.log`)\n"
    "- Import median 41 ms over 7 runs [evidence](runs/import.log)\n"
    "- Search p50 12 ms in `runs/search.log`\n"
)


class BenchClaimCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "repo"
        self.root.mkdir()

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_evidence(self) -> None:
        for rel in ("runs/export.log", "runs/import.log", "runs/search.log"):
            self.write(rel, "evidence\n")

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(proc.stdout)
        return data


class TestCleanClaims(BenchClaimCase):
    def test_every_claim_evidenced_exits_0(self) -> None:
        self.write_evidence()
        claims = self.write("claims.md", CLEAN_CLAIMS)
        proc = self.run_cli("--root", str(self.root), "--claims", str(claims))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(set(result), {"claims", "counts"})
        self.assertEqual(
            result["counts"], {"evidenced": 3, "total": 3, "unproven": 0}
        )
        self.assertEqual(
            [c["status"] for c in result["claims"]],
            ["evidenced", "evidenced", "evidenced"],
        )
        self.assertEqual(
            [c["evidence_path"] for c in result["claims"]],
            ["runs/export.log", "runs/import.log", "runs/search.log"],
        )
        self.assertEqual(
            result["claims"][0]["text"], "Export is 30% faster at p50"
        )

    def test_output_is_sorted_and_deterministic(self) -> None:
        self.write_evidence()
        claims = self.write("claims.md", CLEAN_CLAIMS)
        first = self.run_cli("--root", str(self.root), "--claims", str(claims))
        second = self.run_cli("--root", str(self.root), "--claims", str(claims))
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout)
        self.assertEqual(
            first.stdout,
            json.dumps(self.payload(first), indent=2, sort_keys=True) + "\n",
        )

    def test_json_claims_document(self) -> None:
        self.write_evidence()
        claims = self.write(
            "claims.json",
            json.dumps([
                {"text": "JSON claim", "evidence_path": "runs/export.log"},
                {"claim": "Alias claim", "evidence": "runs/search.log"},
            ]),
        )
        proc = self.run_cli("--root", str(self.root), "--claims", str(claims))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(
            result["counts"], {"evidenced": 2, "total": 2, "unproven": 0}
        )
        self.assertEqual(result["claims"][1]["text"], "Alias claim")
        self.assertEqual(
            result["claims"][1]["evidence_path"], "runs/search.log"
        )


class TestUnprovenClaims(BenchClaimCase):
    def test_missing_evidence_file_is_unproven_exit_1(self) -> None:
        self.write_evidence()
        claims = self.write(
            "claims.md",
            "- Export is 30% faster (evidence: `runs/missing.log`)\n"
            "- Search is faster (evidence: `runs/search.log`)\n",
        )
        proc = self.run_cli("--root", str(self.root), "--claims", str(claims))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(
            result["counts"], {"evidenced": 1, "total": 2, "unproven": 1}
        )
        self.assertEqual(result["claims"][0]["status"], "unproven")
        self.assertEqual(
            result["claims"][0]["evidence_path"], "runs/missing.log"
        )
        self.assertEqual(result["claims"][1]["status"], "evidenced")

    def test_claim_without_evidence_marker_is_unproven_exit_1(self) -> None:
        self.write_evidence()
        claims = self.write("claims.md", "- Import got faster\n")
        proc = self.run_cli("--root", str(self.root), "--claims", str(claims))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        result = self.payload(proc)
        self.assertEqual(result["claims"][0]["status"], "unproven")
        self.assertIsNone(result["claims"][0]["evidence_path"])
        self.assertEqual(
            result["counts"], {"evidenced": 0, "total": 1, "unproven": 1}
        )

    def test_evidence_escaping_root_is_unproven(self) -> None:
        outside = self.write("../outside.log", "evidence\n")
        self.assertTrue(outside.is_file())
        claims = self.write(
            "claims.md", "- Escape claim (evidence: `../outside.log`)\n"
        )
        proc = self.run_cli("--root", str(self.root), "--claims", str(claims))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(self.payload(proc)["claims"][0]["status"], "unproven")


class TestUsage(BenchClaimCase):
    def test_missing_claims_file_exits_2(self) -> None:
        proc = self.run_cli(
            "--root", str(self.root), "--claims", str(self.tmp / "nope.md")
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("error", json.loads(proc.stderr))

    def test_missing_root_exits_2(self) -> None:
        claims = self.write("claims.md", CLEAN_CLAIMS)
        proc = self.run_cli(
            "--root", str(self.tmp / "nope"), "--claims", str(claims)
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--root", proc.stderr)

    def test_missing_claims_flag_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--claims", proc.stderr)

    def test_malformed_json_claims_exit_2(self) -> None:
        claims = self.write("claims.json", "not json\n")
        proc = self.run_cli("--root", str(self.root), "--claims", str(claims))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("error", json.loads(proc.stderr))

    def test_malformed_json_shape_exits_2(self) -> None:
        claims = self.write("claims.json", json.dumps({"nope": []}))
        proc = self.run_cli("--root", str(self.root), "--claims", str(claims))
        self.assertEqual(proc.returncode, 2)

    def test_empty_claims_document_exits_2(self) -> None:
        claims = self.write("claims.md", "# Claims\n")
        proc = self.run_cli("--root", str(self.root), "--claims", str(claims))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("no claims", proc.stderr)


class TestSelfTest(BenchClaimCase):
    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)
        self.assertNotIn("FAIL", proc.stdout)


if __name__ == "__main__":
    unittest.main()
