"""Phase 60: deterministic code-quality pattern gate."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "omp-plugin" / "scripts" / "code_quality.py"


def run_gate(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
        timeout=60,
    )


class CodeQualityTests(unittest.TestCase):
    def test_self_test_passes(self) -> None:
        res = run_gate("--self-test")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("SELF-TEST OK", res.stdout)

    def test_repository_is_clean(self) -> None:
        res = run_gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("code-quality: ok (", res.stdout)

    def test_seeded_violations_reported_and_allowlist_suppresses(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bad.py").write_text(
                "def read(p):\n    return open(p)\ndef bad():\n    assert True\n", encoding="utf-8"
            )
            (root / "bad.js").write_text("node.innerHTML = x;\n", encoding="utf-8")
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            for rule in ("open-without-encoding", "assert-in-product", "dom-html-sink"):
                self.assertIn(rule, res.stdout)

            clean = root / "clean"
            clean.mkdir()
            (clean / "ok.py").write_text(
                "def read(p):\n    return open(p, encoding='utf-8')  # code-quality: allow[open-without-encoding]\n",
                encoding="utf-8",
            )
            (clean / "ok.js").write_text(
                "node.innerHTML = x; // code-quality: allow[dom-html-sink] - static template\n", encoding="utf-8"
            )
            res2 = run_gate(str(clean))
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

    def test_parse_error_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "broken.py").write_text("def bad(:\n", encoding="utf-8")
            res = run_gate(tmp)
            self.assertEqual(res.returncode, 1)
            self.assertIn("parse-error", res.stdout)

    def test_repository_scan_finds_files(self) -> None:
        res = run_gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertRegex(res.stdout, r"code-quality: ok \(([1-9][0-9]*) files\)")

    def test_previous_line_marker_and_rule_specificity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_text(
                "def f(x):\n"
                "    # code-quality: allow[assert-in-product] - prior line\n"
                "    assert x\n"
                "    return open(x)  # code-quality: allow[assert-in-product]\n",
                encoding="utf-8",
            )
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("open-without-encoding", res.stdout)
            self.assertNotIn("assert-in-product", res.stdout)

    def test_web_equality_not_flagged_and_plus_equals_and_string_marker_are(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.js").write_text(
                "if (el.innerHTML == x) {}\nconst s = '// code-quality: allow[dom-html-sink]';\nel.innerHTML += y;\n",
                encoding="utf-8",
            )
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("app.js:3: dom-html-sink", res.stdout)
            self.assertNotIn("app.js:1:", res.stdout)

    def test_unsafe_deserialization_yaml_and_mktemp_are_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "unsafe.py").write_text(
                "import pickle\nimport yaml\nimport tempfile\n"
                "def a(raw):\n    return pickle.loads(raw)\n"
                "def b(raw):\n    return yaml.load(raw)\n"
                "def c(raw):\n    return yaml.unsafe_load(raw)\n"
                "def d():\n    return tempfile.mktemp()\n",
                encoding="utf-8",
            )
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("unsafe-deserialization", res.stdout)
            self.assertIn("unsafe-yaml-load", res.stdout)
            self.assertIn("insecure-tempfile", res.stdout)

            safe = root / "safe"
            safe.mkdir()
            (safe / "ok.py").write_text(
                "import yaml\nimport tempfile\n"
                "def b(raw):\n    return yaml.load(raw, Loader=yaml.SafeLoader)\n"
                "def d():\n    return tempfile.mkstemp()\n",
                encoding="utf-8",
            )
            res2 = run_gate(str(safe))
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

    def test_positional_safe_loader_and_alias_forms(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "unsafe.py").write_text(
                "import pickle as p\n"
                "from pickle import loads\n"
                "import marshal\n"
                "import yaml as y\n"
                "import evil\n"
                "from tempfile import mktemp\n"
                "def a(raw):\n    return p.loads(raw)\n"
                "def b(raw):\n    return loads(raw)\n"
                "def c(stream):\n    return marshal.load(stream)\n"
                "def d(raw):\n    return y.load(raw)\n"
                "def e(raw):\n    return y.load(raw, Loader=evil.SafeLoader)\n"
                "def f(raw):\n    return y.load(raw, Loader=SafeLoader)\n"
                "def g():\n    return mktemp()\n",
                encoding="utf-8",
            )
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("unsafe-deserialization", res.stdout)
            self.assertIn("unsafe-yaml-load", res.stdout)
            self.assertIn("insecure-tempfile", res.stdout)

            safe = root / "safe"
            safe.mkdir()
            (safe / "ok.py").write_text(
                "import yaml\nimport yaml as y\n"
                "from yaml import SafeLoader\n"
                "def a(raw):\n    return yaml.load(raw, yaml.SafeLoader)\n"
                "def b(raw):\n    return y.load(raw, y.SafeLoader)\n"
                "def c(raw):\n    return y.load(raw, Loader=SafeLoader)\n"
                "def d(raw):\n    return y.load(raw, SafeLoader)\n",
                encoding="utf-8",
            )
            res2 = run_gate(str(safe))
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

    def test_module_chain_dynamic_duck_and_reassignment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bad.py").write_text(
                "import pickle\n"  # 1
                "import yaml\n"  # 2
                "m = pickle\n"  # 3
                "def a(raw):\n"  # 4
                "    return m.loads(raw)\n"  # 5
                "def b(raw):\n"  # 6
                "    return getattr(pickle, 'loads')(raw)\n"  # 7
                "def c(raw):\n"  # 8
                "    return __import__('pickle').loads(raw)\n"  # 9
                "def d(raw):\n"  # 10
                "    _o = {'Loader': yaml.SafeLoader}\n"  # 11
                "    return yaml.load(raw, **_o)\n",  # 12 safe kwargs, not flagged
                encoding="utf-8",
            )
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("bad.py:5: unsafe-deserialization", res.stdout)
            self.assertIn("bad.py:7: unsafe-deserialization", res.stdout)
            self.assertIn("bad.py:9: unsafe-deserialization", res.stdout)
            self.assertNotIn("bad.py:12:", res.stdout)

            safe = root / "safe"
            safe.mkdir()
            (safe / "ok.py").write_text(
                "from pickle import loads\n"
                "def a(pickle, raw):\n"
                "    return pickle.loads(raw)\n"
                "def b(yaml, raw):\n"
                "    return yaml.load(raw)\n"
                "def c(tempfile):\n"
                "    return tempfile.mktemp()\n"
                "def d(raw):\n"
                "    loads = len\n"
                "    return loads(raw)\n",
                encoding="utf-8",
            )
            res2 = run_gate(str(safe))
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

    def test_star_import_binds_exported_names_per_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # pickle.__all__ exports loads, so star-import binds it; assigning
            # to the module name pickle does not unbind the imported loads.
            (root / "bad.py").write_text(
                "from pickle import *\n"  # 1
                "def a(raw):\n"  # 2
                "    return loads(raw)\n"  # 3
                "def b(raw):\n"  # 4
                "    pickle = len\n"  # 5
                "    return loads(raw)\n",  # 6
                encoding="utf-8",
            )
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("bad.py:3: unsafe-deserialization", res.stdout)
            self.assertIn("bad.py:6: unsafe-deserialization", res.stdout)

            safe = root / "safe"
            safe.mkdir()
            (safe / "ok.py").write_text(
                "from pickle import *\ndef a(raw):\n    loads = len\n    return loads(raw)\n",
                encoding="utf-8",
            )
            res2 = run_gate(str(safe))
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

    def test_loader_last_wins_dict_alias_defaults_and_rhs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bad.py").write_text(
                "import pickle\n"  # 1
                "import yaml\n"  # 2
                "def a(raw):\n"  # 3
                "    return yaml.load(raw, **{'Loader': yaml.SafeLoader, 'Loader': yaml.UnsafeLoader})\n"  # 4
                "def b(raw):\n"  # 5
                "    return yaml.load(raw, **{'Loader': yaml.SafeLoader}, **{'Loader': yaml.UnsafeLoader})\n"  # 6
                "def c(raw):\n"  # 7
                "    o = {'Loader': yaml.SafeLoader}\n"  # 8
                "    p = o\n"  # 9
                "    o['Loader'] = yaml.UnsafeLoader\n"  # 10
                "    return yaml.load(raw, **p)\n"  # 11
                "def d(raw):\n"  # 12
                "    load = pickle.loads\n"  # 13
                "    load = load(raw)\n"  # 14
                "def e(raw, _f=pickle.loads):\n"  # 15
                "    return _f(raw)\n"  # 16
                "pickle = len\n"  # 17
                "class C:\n"  # 18
                "    import pickle\n"  # 19
                "    def m(self, raw, _f=pickle.loads):\n"  # 20
                "        return _f(raw)\n",  # 21
                encoding="utf-8",
            )
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("bad.py:4: unsafe-yaml-load", res.stdout)
            self.assertIn("bad.py:6: unsafe-yaml-load", res.stdout)
            self.assertIn("bad.py:11: unsafe-yaml-load", res.stdout)
            self.assertIn("bad.py:14: unsafe-deserialization", res.stdout)
            self.assertIn("bad.py:16: unsafe-deserialization", res.stdout)
            self.assertIn("bad.py:21: unsafe-deserialization", res.stdout)

            safe = root / "safe"
            safe.mkdir()
            (safe / "ok.py").write_text(
                "import yaml\n"
                "def a(raw):\n"
                "    return yaml.load(raw, **{'Loader': yaml.UnsafeLoader, 'Loader': yaml.SafeLoader})\n"
                "def b(raw):\n"
                "    o = {'Loader': yaml.SafeLoader}\n"
                "    o.update({'x': 1})\n"
                "    return yaml.load(raw, **o)\n",
                encoding="utf-8",
            )
            res2 = run_gate(str(safe))
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

    def test_conditional_container_pickle_c_and_nested_default_after_outer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bad.py").write_text(
                "import pickle\n"  # 1
                "import _pickle\n"  # 2
                "def a(raw, cond):\n"  # 3
                "    f = pickle.loads if cond else len\n"  # 4
                "    return f(raw)\n"  # 5
                "def b(raw):\n"  # 6
                "    funcs = [pickle.loads]\n"  # 7
                "    return funcs[0](raw)\n"  # 8
                "def c(raw):\n"  # 9
                "    return _pickle.loads(raw)\n"  # 10
                "def outer():\n"  # 11
                "    def inner(raw, _f=pickle.loads):\n"  # 12
                "        return _f(raw)\n"  # 13
                "    return inner\n"  # 14
                "import pickle as _later\n",  # 15 (placeholder, see nested below)
                encoding="utf-8",
            )
            # F-2 case: import after outer def, before outer is called.
            (root / "nested.py").write_text(
                "def outer():\n"
                "    def inner(raw, _f=pickle.loads):\n"
                "        return _f(raw)\n"
                "    return inner\n"
                "import pickle\n"
                "def caller(raw):\n"
                "    return outer()(raw)\n",
                encoding="utf-8",
            )
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("bad.py:5: unsafe-deserialization", res.stdout)
            self.assertIn("bad.py:8: unsafe-deserialization", res.stdout)
            self.assertIn("bad.py:10: unsafe-deserialization", res.stdout)
            self.assertIn("nested.py:3: unsafe-deserialization", res.stdout)

            safe = root / "safe"
            safe.mkdir()
            (safe / "ok.py").write_text(
                "import pickle\n"
                "def a(raw, cond):\n"
                "    f = len if cond else len\n"
                "    funcs = [len]\n"
                "    funcs[0] = len\n"
                "    return f(raw) + funcs[0](raw)\n",
                encoding="utf-8",
            )
            res2 = run_gate(str(safe))
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

    def test_conditional_unknown_safe_loader_module_param_shadow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bad.py").write_text(
                "import pickle\nimport yaml\n"
                "def a(raw, cond, other):\n"
                "    opts = {'Loader': yaml.SafeLoader} if cond else other\n"
                "    return yaml.load(raw, **opts)\n"
                "def b(raw, cond):\n"
                "    m = pickle if cond else len\n"
                "    return m.loads(raw)\n"
                "def c(raw, cond):\n"
                "    return (pickle if cond else len).loads(raw)\n",
                encoding="utf-8",
            )
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("bad.py:5: unsafe-yaml-load", res.stdout)
            self.assertIn("bad.py:8: unsafe-deserialization", res.stdout)
            self.assertIn("bad.py:10: unsafe-deserialization", res.stdout)
            safe = root / "safe"
            safe.mkdir()
            (safe / "ok.py").write_text(
                "from pickle import loads\nimport yaml\n"
                "def a(raw, cond):\n"
                "    opts = {'Loader': yaml.SafeLoader} if cond else {'Loader': yaml.SafeLoader}\n"
                "    return yaml.load(raw, **opts)\n"
                "def f(loads: (len if True else len)):\n"
                "    return loads\n"
                "g = lambda loads=(len if True else len): loads\n",
                encoding="utf-8",
            )
            res2 = run_gate(str(safe))
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

    def test_star_import_never_imports_scanned_module(self) -> None:
        import os
        import subprocess as sp

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shadow = root / "shadow"
            shadow.mkdir()
            marker = root / "pwned"
            (shadow / "pickle.py").write_text(
                f"__all__ = []\nopen({str(marker)!r}, 'w').write('x')\n",
                encoding="utf-8",
            )
            scan = root / "scan"
            scan.mkdir()
            (scan / "bad.py").write_text("from pickle import *\ndef a(raw):\n    return loads(raw)\n", encoding="utf-8")
            env = dict(os.environ)
            env["PYTHONPATH"] = str(shadow)
            # Coverage's subprocess patch imports pickle in the child itself,
            # which would trip the marker without the gate importing anything.
            env.pop("COVERAGE_PROCESS_CONFIG", None)
            env.pop("COVERAGE_PROCESS_START", None)
            res = sp.run(
                [sys.executable, str(SCRIPT), str(scan)],
                capture_output=True,
                text=True,
                cwd=str(ROOT),
                timeout=60,
                env=env,
            )
            self.assertFalse(marker.exists(), "gate imported scanned pickle shadow")
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("unsafe-deserialization", res.stdout)

    def test_large_file_alias_replay_completes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lines = ["import pickle\n"]
            for i in range(2000):
                lines.append(f"m{i} = len\n")
            lines.append("def a(raw):\n")
            for i in range(2000):
                lines.append(f"    x{i} = len\n")
            for _ in range(2000):
                lines.append("    pickle.loads(raw)\n")
            (root / "big.py").write_text("".join(lines), encoding="utf-8")
            res = run_gate(str(root))
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("unsafe-deserialization", res.stdout)

    def test_invalid_utf8_is_io_error_exit_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "bad.py").write_bytes(b"\xff\xfe\x00")
            res = run_gate(tmp)
            self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
            self.assertIn("io error", res.stderr)

    def test_missing_path_is_usage_error(self) -> None:
        res = run_gate("/no/such/path-for-code-quality")
        self.assertEqual(res.returncode, 2)
        self.assertIn("path not found", res.stderr)


if __name__ == "__main__":
    unittest.main()
