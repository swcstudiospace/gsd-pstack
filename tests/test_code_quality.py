"""Phase 60: deterministic code-quality pattern gate."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "omp-plugin" / "scripts" / "code_quality.py"


def run_gate(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True, text=True, cwd=str(ROOT), timeout=60,
    )


class CodeQualityTests(unittest.TestCase):
    def test_self_test_passes(self):
        res = run_gate("--self-test")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("SELF-TEST OK", res.stdout)

    def test_repository_is_clean(self):
        res = run_gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("code-quality: ok (", res.stdout)

    def test_seeded_violations_reported_and_allowlist_suppresses(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bad.py").write_text(
                "def read(p):\n"
                "    return open(p)\n"
                "def bad():\n"
                "    assert True\n",
                encoding="utf-8")
            (root / "bad.js").write_text("node.innerHTML = x;\n", encoding="utf-8")
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            for rule in ("open-without-encoding", "assert-in-product", "dom-html-sink"):
                self.assertIn(rule, res.stdout)

            clean = root / "clean"
            clean.mkdir()
            (clean / "ok.py").write_text(
                "def read(p):\n"
                "    return open(p, encoding='utf-8')  # noqa: code-quality(open-without-encoding)\n",
                encoding="utf-8")
            (clean / "ok.js").write_text(
                "node.innerHTML = x; // noqa: code-quality(dom-html-sink) - static template\n",
                encoding="utf-8")
            res2 = run_gate(str(clean))
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

    def test_parse_error_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "broken.py").write_text("def bad(:\n", encoding="utf-8")
            res = run_gate(tmp)
            self.assertEqual(res.returncode, 1)
            self.assertIn("parse-error", res.stdout)

    def test_missing_path_is_usage_error(self):
        res = run_gate("/no/such/path-for-code-quality")
        self.assertEqual(res.returncode, 2)
        self.assertIn("path not found", res.stderr)


if __name__ == "__main__":
    unittest.main()
