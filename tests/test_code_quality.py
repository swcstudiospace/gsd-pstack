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
                "    return open(p, encoding='utf-8')  # code-quality: allow[open-without-encoding]\n",
                encoding="utf-8")
            (clean / "ok.js").write_text(
                "node.innerHTML = x; // code-quality: allow[dom-html-sink] - static template\n",
                encoding="utf-8")
            res2 = run_gate(str(clean))
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

    def test_parse_error_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "broken.py").write_text("def bad(:\n", encoding="utf-8")
            res = run_gate(tmp)
            self.assertEqual(res.returncode, 1)
            self.assertIn("parse-error", res.stdout)

    def test_repository_scan_finds_files(self):
        res = run_gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertRegex(res.stdout, r"code-quality: ok \(([1-9][0-9]*) files\)")

    def test_previous_line_marker_and_rule_specificity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_text(
                "def f(x):\n"
                "    # code-quality: allow[assert-in-product] - prior line\n"
                "    assert x\n"
                "    return open(x)  # code-quality: allow[assert-in-product]\n",
                encoding="utf-8")
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("open-without-encoding", res.stdout)
            self.assertNotIn("assert-in-product", res.stdout)

    def test_web_equality_not_flagged_and_plus_equals_and_string_marker_are(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.js").write_text(
                "if (el.innerHTML == x) {}\n"
                "const s = '// code-quality: allow[dom-html-sink]';\n"
                "el.innerHTML += y;\n",
                encoding="utf-8")
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("app.js:3: dom-html-sink", res.stdout)
            self.assertNotIn("app.js:1:", res.stdout)

    def test_invalid_utf8_is_io_error_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "bad.py").write_bytes(b"\xff\xfe\x00")
            res = run_gate(tmp)
            self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
            self.assertIn("io error", res.stderr)

    def test_legacy_noqa_marker_still_suppresses(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "legacy.py").write_text(
                "def f(x):\n"
                "    assert x  # noqa: code-quality(assert-in-product)\n"
                "    return open(x)  # noqa: code-quality(assert-in-product)\n",
                encoding="utf-8")
            (root / "legacy.js").write_text(
                "el.innerHTML = x; // noqa: code-quality(dom-html-sink)\n",
                encoding="utf-8")
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("open-without-encoding", res.stdout)
            self.assertNotIn("assert-in-product", res.stdout)
            self.assertNotIn("dom-html-sink", res.stdout)

    def test_missing_path_is_usage_error(self):
        res = run_gate("/no/such/path-for-code-quality")
        self.assertEqual(res.returncode, 2)
        self.assertIn("path not found", res.stderr)


if __name__ == "__main__":
    unittest.main()
