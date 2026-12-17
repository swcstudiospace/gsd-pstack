#!/usr/bin/env python3
"""Deterministic production-code pattern gate (phase 60, stdlib only).

Rules (exit 0 ok, 1 violations, 2 usage/io error):

Python (AST) — scanned in `core_app` and `omp-plugin/scripts` (or given paths):
- `bare-except`            `except:` catches BaseException
- `swallowed-exception`    `except Exception` whose body is only pass/continue
- `mutable-default`        list/dict/set literal or call as a default argument
- `eval-exec`              calls to eval()/exec()
- `shell-true`             a call with literal `shell=True`
- `open-without-encoding`  text-mode open() without `encoding=`
- `assert-in-product`      assert statements (stripped under `python -O`)

Web assets (`*.js`, `*.html`):
- `dom-html-sink`           innerHTML/outerHTML assignment, insertAdjacentHTML,
                              document.write
- `js-eval`                 eval() or new Function()

Allowlist: an inline marker `# noqa: code-quality(<rule>)` (Python) or
`// noqa: code-quality(<rule>)` / `/* noqa: code-quality(<rule>) */` (JS/HTML)
on the offending line or the line before suppresses that rule only. There is no
path-based allowlist. `--self-test` seeds each rule in a temp directory and
proves clean/allowlisted input passes.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
import tempfile
from pathlib import Path
from typing import Callable, List, NamedTuple, Sequence, Set

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TARGETS = (ROOT / "core_app", ROOT / "omp-plugin" / "scripts")
_SUFFIXES = {".py", ".js", ".html"}
_SKIP_PARTS = {"__pycache__", ".git"}

_MARKER_RE = re.compile(r"(?:#|//|/\*)\s*noqa:\s*code-quality\(([^)]*)\)")
_MUTABLE_CALLS = {"list", "dict", "set"}
_WEB_RULES = (
    (
        "dom-html-sink",
        re.compile(
            r"\.(?:innerHTML|outerHTML)\s*=|insertAdjacentHTML\s*\(|document\.write\s*\("
        ),
        "HTML sink; use textContent/text nodes",
    ),
    (
        "js-eval",
        re.compile(r"(?<![A-Za-z0-9_$.])eval\s*\(|new\s+Function\s*\("),
        "dynamic code execution",
    ),
)


class Violation(NamedTuple):
    path: str
    lineno: int
    rule: str
    message: str


def _marker_rules(lines: Sequence[str], lineno: int, end_lineno: int) -> Set[str]:
    rules: Set[str] = set()
    start = max(1, lineno - 1)
    end = min(len(lines), max(lineno, end_lineno))
    for idx in range(start, end + 1):
        for match in _MARKER_RE.finditer(lines[idx - 1]):
            for part in match.group(1).split(","):
                name = part.strip()
                if name:
                    rules.add(name)
    return rules


def _is_mutable_default(node: ast.AST) -> bool:
    if isinstance(node, (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)):
        return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id in _MUTABLE_CALLS
    return False


def check_python(path: Path, text: str) -> List[Violation]:
    """AST rules over one Python source text."""
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as exc:
        return [Violation(str(path), exc.lineno or 1, "parse-error", exc.msg)]
    lines = text.splitlines()
    out: List[Violation] = []

    def flag(node: ast.AST, rule: str, message: str, lineno: int | None = None) -> None:
        start = lineno if lineno is not None else getattr(node, "lineno", 1)
        end = getattr(node, "end_lineno", None) or start
        if rule in _marker_rules(lines, start, end):
            return
        out.append(Violation(str(path), start, rule, message))

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            if node.type is None:
                flag(node, "bare-except", "bare except catches BaseException; name the exception type")
            elif isinstance(node.type, ast.Name) and node.type.id == "Exception":
                if node.body and all(isinstance(stmt, (ast.Pass, ast.Continue)) for stmt in node.body):
                    flag(
                        node,
                        "swallowed-exception",
                        "except Exception swallows the failure; narrow, handle, or add a noqa marker",
                    )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defaults = list(node.args.defaults) + [
                d for d in node.args.kw_defaults if d is not None
            ]
            for default in defaults:
                if _is_mutable_default(default):
                    flag(default, "mutable-default", "mutable default argument is shared across calls",
                         lineno=getattr(default, "lineno", node.lineno))
        elif isinstance(node, ast.Assert):
            flag(node, "assert-in-product", "assert is stripped under python -O; raise explicitly")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec"):
                flag(node, "eval-exec", f"{node.func.id}() executes arbitrary text")
            for kw in node.keywords:
                if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                    flag(node, "shell-true", "shell=True; pass an argv list or add a noqa marker")
            if isinstance(node.func, ast.Name) and node.func.id == "open":
                keywords = {kw.arg: kw.value for kw in node.keywords if kw.arg}
                if "encoding" in keywords:
                    continue
                mode_node = keywords.get("mode")
                if mode_node is None and len(node.args) >= 2:
                    mode_node = node.args[1]
                if mode_node is None:
                    mode = "r"
                elif isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
                    mode = mode_node.value
                else:
                    continue
                if "b" in mode:
                    continue
                flag(node, "open-without-encoding", "text-mode open() without encoding= is locale-dependent")
    return sorted(out, key=lambda v: (v.lineno, v.rule))


def check_web(path: Path, text: str) -> List[Violation]:
    """Text rules over one JS/HTML asset."""
    lines = text.splitlines()
    out: List[Violation] = []
    for lineno, line in enumerate(lines, 1):
        markers = _marker_rules(lines, lineno, lineno)
        for rule, pattern, message in _WEB_RULES:
            if rule in markers:
                continue
            if pattern.search(line):
                out.append(Violation(str(path), lineno, rule, message))
    return out


def _iter_files(targets: Sequence[Path]) -> List[Path]:
    files: List[Path] = []
    for target in targets:
        path = Path(target)
        if not path.exists():
            raise FileNotFoundError(str(path))
        if path.is_file():
            if path.suffix in _SUFFIXES:
                files.append(path)
            continue
        for child in sorted(path.rglob("*")):
            if not child.is_file() or child.suffix not in _SUFFIXES:
                continue
            if any(part in _SKIP_PARTS for part in child.parts):
                continue
            files.append(child)
    return sorted(set(files))


def scan(targets: Sequence[Path]) -> tuple[int, List[Violation]]:
    files = _iter_files(targets)
    violations: List[Violation] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            violations.append(Violation(str(path), 1, "read-error", str(exc)))
            continue
        if path.suffix == ".py":
            violations.extend(check_python(path, text))
        else:
            violations.extend(check_web(path, text))
    return len(files), violations


def _run_self_test() -> int:
    checks: List[bool] = []
    failures: List[str] = []

    def check(condition: bool, message: str) -> None:
        checks.append(bool(condition))
        if not condition:
            failures.append(message)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        bad_py = root / "bad.py"
        bad_py.write_text(
            "def bare():\n"
            "    try:\n"
            "        return 1\n"
            "    except:\n"
            "        return 0\n\n"
            "def swallowed():\n"
            "    try:\n"
            "        return 1\n"
            "    except Exception:\n"
            "        pass\n\n"
            "def mutable(x=[]):\n"
            "    return x\n\n"
            "def dynamic(text):\n"
            "    return eval(text)\n\n"
            "def shell(cmd):\n"
            "    return run(cmd, shell=True)\n\n"
            "def read(path):\n"
            "    return open(path)\n\n"
            "def invariant(x):\n"
            "    assert x\n",
            encoding="utf-8",
        )
        found = {v.rule for v in check_python(bad_py, bad_py.read_text(encoding="utf-8"))}
        expected = {
            "bare-except", "swallowed-exception", "mutable-default",
            "eval-exec", "shell-true", "open-without-encoding", "assert-in-product",
        }
        check(expected <= found, f"missing python rules: {sorted(expected - found)}")

        clean_py = root / "clean.py"
        clean_text = (
            "def ok():\n"
            "    try:\n"
            "        return 1\n"
            "    except Exception:  # noqa: code-quality(swallowed-exception) - best effort\n"
            "        pass\n"
            "def binary(path):\n"
            "    return open(path, 'rb')\n"
            "def encoded(path):\n"
            "    return open(path, encoding='utf-8')\n"
        )
        clean_py.write_text(clean_text, encoding="utf-8")
        clean_violations = check_python(clean_py, clean_text)
        check(clean_violations == [], f"clean python flagged: {clean_violations}")

        bad_js = root / "bad.js"
        bad_js.write_text("el.innerHTML = x;\neval(code);\n", encoding="utf-8")
        web_found = {v.rule for v in check_web(bad_js, bad_js.read_text(encoding="utf-8"))}
        check({"dom-html-sink", "js-eval"} <= web_found, f"missing web rules: {web_found}")

        good_js = root / "good.js"
        good_text = (
            "el.innerHTML = x; // noqa: code-quality(dom-html-sink) - trusted template\n"
            "el.textContent = y;\n"
        )
        good_js.write_text(good_text, encoding="utf-8")
        check(check_web(good_js, good_text) == [], "web allowlist marker failed")

        broken = root / "broken.py"
        broken.write_text("def bad(:\n", encoding="utf-8")
        syntax = check_python(broken, broken.read_text(encoding="utf-8"))
        check(len(syntax) == 1 and syntax[0].rule == "parse-error",
              f"syntax error not reported: {syntax}")

        count, violations = scan([root])
        check(count == 5, f"file discovery count {count}")
        check({v.rule for v in violations} >= expected | {"dom-html-sink", "js-eval", "parse-error"},
              "scan did not surface all seeded rules")

    if failures:
        for message in failures:
            print(f"SELF-TEST FAIL: {message}", file=sys.stderr)
        return 1
    print(f"SELF-TEST OK ({len(checks)} checks)")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="code_quality.py",
        description="Deterministic production-code pattern gate.",
    )
    parser.add_argument("paths", nargs="*", help="files or directories to scan")
    parser.add_argument("--self-test", action="store_true", help="run seeded checks")
    args = parser.parse_args(argv)
    if args.self_test:
        return _run_self_test()
    targets = [Path(p) for p in args.paths] if args.paths else list(DEFAULT_TARGETS)
    try:
        count, violations = scan(targets)
    except FileNotFoundError as exc:
        print(f"code-quality: path not found: {exc}", file=sys.stderr)
        return 2
    for violation in violations:
        print(f"{violation.path}:{violation.lineno}: {violation.rule}: {violation.message}")
    if violations:
        print(f"code-quality: {len(violations)} violation(s)", file=sys.stderr)
        return 1
    print(f"code-quality: ok ({count} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
