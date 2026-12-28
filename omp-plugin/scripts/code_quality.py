#!/usr/bin/env python3
"""Deterministic production-code pattern gate (phase 60, stdlib only).

Rules (exit 0 ok, 1 violations, 2 usage/io error):

Python (AST) — scanned in `core_app` and `omp-plugin/scripts` (or given paths):
- `bare-except`                `except:` catches BaseException
- `swallowed-exception`        `except Exception/BaseException` whose body is
                                only pass/continue/Ellipsis (incl. tuple types)
- `mutable-default`            list/dict/set literal or comprehension/call as a
                                default argument
- `eval-exec`                  calls to eval()/exec()
- `shell-true`                 a call with literal `shell=True`
- `open-without-encoding`      text-mode open() without a non-None `encoding=`
- `path-text-without-encoding` Path.read_text()/write_text() without encoding
- `assert-in-product`          assert statements (stripped under `python -O`)
- `unsafe-deserialization`     calls to `pickle.load`/`pickle.loads` or `marshal.load`/`marshal.loads`
- `unsafe-yaml-load`           `yaml.unsafe_load`, or `yaml.load` without a safe Loader
- `insecure-tempfile`          `tempfile.mktemp()` (predictable name race)

Web assets (`*.js`, `*.html`):
- `dom-html-sink`               innerHTML/outerHTML `=` or `+=` assignment
                                (not ==/===), insertAdjacentHTML, document.write
- `js-eval`                     eval() or new Function()

Allowlist: a real comment on the offending line or the line before —
`# code-quality: allow[<rule>]` in Python (comments tokenized, strings ignored)
or `// code-quality: allow[<rule>]` / `/* code-quality: allow[<rule>] */` in
JS/HTML (string literals ignored). A marker suppresses only the named rule(s),
comma-separated.
There is no path-based allowlist. `--self-test` seeds each rule in a temp
directory and proves clean/allowlisted input passes.
"""

from __future__ import annotations

import argparse
import ast
import io
import re
import sys
import tempfile
import tokenize
from pathlib import Path
from typing import Dict, List, NamedTuple, Sequence, Set

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TARGETS = (ROOT / "core_app", ROOT / "omp-plugin" / "scripts")
_SUFFIXES = {".py", ".js", ".html"}
_SKIP_PARTS = {"__pycache__", ".git"}

_PY_MARKER_RE = re.compile(r"#\s*code-quality:\s*allow\[([^\]]*)\]")
_WEB_MARKER_RE = re.compile(r"(?://|/\*)\s*code-quality:\s*allow\[([^\]]*)\]")
_MUTABLE_CALLS = {"list", "dict", "set"}
_WEB_RULES = (
    (
        "dom-html-sink",
        re.compile(r"\.(?:innerHTML|outerHTML)\s*(?:\+?=)(?!=)|insertAdjacentHTML\s*\(|document\.write\s*\("),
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


def _rule_names(text: str, pattern: re.Pattern[str]) -> Set[str]:
    out: Set[str] = set()
    for match in pattern.finditer(text):
        for part in match.group(1).split(","):
            name = part.strip()
            if name:
                out.add(name)
    return out


def _python_comment_markers(text: str) -> Dict[int, Set[str]]:
    markers: Dict[int, Set[str]] = {}
    try:
        tokens = tokenize.generate_tokens(io.StringIO(text).readline)
        for tok in tokens:
            if tok.type == tokenize.COMMENT:
                found = _rule_names(tok.string, _PY_MARKER_RE)
                if found:
                    markers.setdefault(tok.start[0], set()).update(found)
    except (tokenize.TokenError, IndentationError):
        return markers
    return markers


def _web_comment_text(line: str) -> str:
    """Return only the JS comment portion of one line (string-safe)."""
    out: List[str] = []
    quote = ""
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = ""
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            i += 1
            continue
        if ch == "/" and i + 1 < n and line[i + 1] == "/":
            out.append(line[i:])
            break
        if ch == "/" and i + 1 < n and line[i + 1] == "*":
            end = line.find("*/", i + 2)
            out.append(line[i : end + 2] if end != -1 else line[i:])
            break
        i += 1
    return "".join(out)


def _is_mutable_default(node: ast.AST) -> bool:
    if isinstance(node, (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)):
        return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id in _MUTABLE_CALLS
    return False


def _exception_type_names(node: ast.AST | None) -> Set[str]:
    if node is None:
        return set()
    if isinstance(node, ast.Name):
        return {node.id}
    if isinstance(node, ast.Tuple):
        names: Set[str] = set()
        for elt in node.elts:
            if isinstance(elt, ast.Name):
                names.add(elt.id)
        return names
    return set()


def _is_noop_body(body: Sequence[ast.stmt]) -> bool:
    if not body:
        return False
    for stmt in body:
        if isinstance(stmt, (ast.Pass, ast.Continue)):
            continue
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis:
            continue
        return False
    return True


def _is_none_constant(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value is None


def _open_has_encoding(node: ast.Call) -> bool:
    keywords = {kw.arg: kw.value for kw in node.keywords if kw.arg}
    if "encoding" in keywords:
        return not _is_none_constant(keywords["encoding"])
    if len(node.args) >= 4:
        return not _is_none_constant(node.args[3])
    return False


def _path_text_has_encoding(node: ast.Call) -> bool:
    keywords = {kw.arg: kw.value for kw in node.keywords if kw.arg}
    if "encoding" in keywords:
        return not _is_none_constant(keywords["encoding"])
    attr = node.func.attr if isinstance(node.func, ast.Attribute) else ""
    if attr == "read_text" and node.args:
        return not _is_none_constant(node.args[0])
    if attr == "write_text" and len(node.args) >= 2:
        return not _is_none_constant(node.args[1])
    return False


_UNSAFE_DESERIALIZERS = {"pickle.load", "pickle.loads", "marshal.load", "marshal.loads"}
_SAFE_YAML_LOADERS = {
    "yaml.SafeLoader",
    "yaml.CSafeLoader",
    "yaml.BaseLoader",
    "yaml.loader.SafeLoader",
    "yaml.loader.CSafeLoader",
    "yaml.loader.BaseLoader",
}
_STAR_IMPORT_ATTRS = {
    "pickle": ("load", "loads"),
    "marshal": ("load", "loads"),
    "yaml": ("load", "unsafe_load", "SafeLoader", "CSafeLoader", "BaseLoader"),
    "tempfile": ("mktemp",),
}


def _import_aliases(tree: ast.AST) -> tuple[Dict[str, str], Dict[str, str]]:
    """Map local names to canonical dotted names from imports/assignments.

    ``import pickle as p`` -> module alias ``p -> pickle``; ``from pickle
    import loads as ld`` -> name alias ``ld -> pickle.loads``. Simple
    ``name = module.func`` assignments are resolved the same way.
    """
    module_aliases: Dict[str, str] = {}
    name_aliases: Dict[str, str] = {}
    nodes = sorted(ast.walk(tree), key=lambda n: (getattr(n, "lineno", 0), getattr(n, "col_offset", 0)))
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    module_aliases[alias.asname] = alias.name
                else:
                    top = alias.name.split(".")[0]
                    module_aliases[top] = top
        elif isinstance(node, ast.ImportFrom):
            if node.level or not node.module:
                continue
            for alias in node.names:
                if alias.name == "*":
                    for attr in _STAR_IMPORT_ATTRS.get(node.module, ()):
                        name_aliases[attr] = f"{node.module}.{attr}"
                else:
                    name_aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    # Resolve simple assignments (including chains) against the import maps.
    for _ in range(3):
        changed = False
        for node in nodes:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                target, value = node.targets[0].id, node.value
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
                target, value = node.target.id, node.value
            else:
                continue
            canonical = _canonical_dotted(value, module_aliases, name_aliases)
            if canonical and canonical != target and name_aliases.get(target) != canonical:
                name_aliases[target] = canonical
                changed = True
        if not changed:
            break
    return module_aliases, name_aliases


def _canonical_dotted(
    expr: ast.AST,
    module_aliases: Dict[str, str] | None = None,
    name_aliases: Dict[str, str] | None = None,
) -> str:
    """Canonical ``module.attr`` for a Name/Attribute expression, else ``""``.

    A bare Name resolves through from-import/assignment aliases; an
    Attribute chain resolves its root through module aliases, falling back
    to the literal root when unimported (e.g. ``yaml.SafeLoader``).
    """
    module_aliases = module_aliases or {}
    name_aliases = name_aliases or {}
    if isinstance(expr, ast.Name):
        return name_aliases.get(expr.id, expr.id)
    if isinstance(expr, ast.Attribute):
        parts: List[str] = []
        cur: ast.AST = expr
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if not isinstance(cur, ast.Name):
            return ""
        root = name_aliases.get(cur.id) or module_aliases.get(cur.id, cur.id)
        return ".".join([root, *reversed(parts)])
    return ""


def _dotted_call_name(
    node: ast.Call,
    module_aliases: Dict[str, str] | None = None,
    name_aliases: Dict[str, str] | None = None,
) -> str:
    """Return the canonical ``module.function`` for a call, else ``""``."""
    if isinstance(node.func, ast.Name):
        return (name_aliases or {}).get(node.func.id, "")
    canonical = _canonical_dotted(node.func, module_aliases, name_aliases)
    # Only a chain rooted at a Name is a module call; _canonical_dotted
    # already requires that, but a plain local name must not masquerade.
    return canonical if isinstance(node.func, ast.Attribute) else ""


def _yaml_loader_is_safe(
    node: ast.Call,
    module_aliases: Dict[str, str] | None = None,
    name_aliases: Dict[str, str] | None = None,
) -> bool:
    """True when ``yaml.load`` names a safe Loader (keyword or positional).

    The Loader must resolve to a yaml loader by its canonical dotted name,
    so a same-named class from elsewhere (``evil.SafeLoader``, a local
    ``SafeLoader``) does not pass.
    """
    module_aliases = module_aliases or {}
    name_aliases = name_aliases or {}
    candidate: ast.AST | None = None
    for kw in node.keywords:
        if kw.arg == "Loader":
            candidate = kw.value
            break
    if candidate is None and len(node.args) >= 2:
        candidate = node.args[1]
    if candidate is None:
        return False
    if isinstance(candidate, ast.Name):
        # A bare name is safe only via a from-import/assignment that
        # resolves to yaml's loader, never by spelling alone.
        return name_aliases.get(candidate.id, "") in _SAFE_YAML_LOADERS
    return _canonical_dotted(candidate, module_aliases, name_aliases) in _SAFE_YAML_LOADERS


def check_python(path: Path, text: str) -> List[Violation]:
    """AST rules over one Python source text."""
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as exc:
        return [Violation(str(path), exc.lineno or 1, "parse-error", exc.msg)]
    comments = _python_comment_markers(text)
    module_aliases, name_aliases = _import_aliases(tree)
    out: List[Violation] = []

    def flag(node: ast.AST, rule: str, message: str, lineno: int | None = None) -> None:
        start = lineno if lineno is not None else getattr(node, "lineno", 1)
        if rule in comments.get(start, set()) or rule in comments.get(start - 1, set()):
            return
        out.append(Violation(str(path), start, rule, message))

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            names = _exception_type_names(node.type)
            if node.type is None:
                flag(node, "bare-except", "bare except catches BaseException; name the exception type")
            elif names & {"Exception", "BaseException"} and _is_noop_body(node.body):
                flag(
                    node,
                    "swallowed-exception",
                    "except Exception swallows the failure; narrow, handle, or add an allow marker",
                )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defaults = list(node.args.defaults) + [d for d in node.args.kw_defaults if d is not None]
            for default in defaults:
                if _is_mutable_default(default):
                    flag(
                        default,
                        "mutable-default",
                        "mutable default argument is shared across calls",
                        lineno=getattr(default, "lineno", node.lineno),
                    )
        elif isinstance(node, ast.Assert):
            flag(node, "assert-in-product", "assert is stripped under python -O; raise explicitly")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec"):
                flag(node, "eval-exec", f"{node.func.id}() executes arbitrary text")
            dotted = _dotted_call_name(node, module_aliases, name_aliases)
            if dotted in _UNSAFE_DESERIALIZERS:
                flag(node, "unsafe-deserialization", f"{dotted}() deserializes untrusted bytes into objects")
            if dotted == "yaml.unsafe_load" or (
                dotted == "yaml.load" and not _yaml_loader_is_safe(node, module_aliases, name_aliases)
            ):
                flag(node, "unsafe-yaml-load", "yaml load without a safe Loader; use yaml.safe_load")
            if dotted == "tempfile.mktemp":
                flag(node, "insecure-tempfile", "tempfile.mktemp() is race-prone; use mkstemp/NamedTemporaryFile")
            for kw in node.keywords:
                if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                    flag(node, "shell-true", "shell=True; pass an argv list or add an allow marker")
            if isinstance(node.func, ast.Name) and node.func.id == "open":
                keywords = {kw.arg: kw.value for kw in node.keywords if kw.arg}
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
                if not _open_has_encoding(node):
                    flag(node, "open-without-encoding", "text-mode open() without encoding= is locale-dependent")
            if isinstance(node.func, ast.Attribute) and node.func.attr in ("read_text", "write_text"):
                if not _path_text_has_encoding(node):
                    flag(
                        node, "path-text-without-encoding", "read_text/write_text without encoding= is locale-dependent"
                    )
    return sorted(out, key=lambda v: (v.lineno, v.rule))


def check_web(path: Path, text: str) -> List[Violation]:
    """Text rules over one JS/HTML asset (comments only for markers)."""
    lines = text.splitlines()
    markers: List[Set[str]] = [set()]
    for line in lines:
        markers.append(_rule_names(_web_comment_text(line), _WEB_MARKER_RE))
    out: List[Violation] = []
    for lineno, line in enumerate(lines, 1):
        allowed = markers[lineno] | markers[lineno - 1]
        for rule, pattern, message in _WEB_RULES:
            if rule in allowed:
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
        text = path.read_text(encoding="utf-8")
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
        bad_text = (
            "import pickle as _p\n"
            "from pickle import loads as _loads\n"
            "import marshal\n"
            "import yaml as _y\n"
            "import evil\n"
            "from tempfile import mktemp as _mktemp\n"
            "class SafeLoader:\n"
            "    pass\n\n"
            "def bare():\n"
            "    try:\n"
            "        return 1\n"
            "    except:\n"
            "        return 0\n\n"
            "def swallowed():\n"
            "    try:\n"
            "        return 1\n"
            "    except Exception:\n"
            "        ...\n\n"
            "def swallowed_base():\n"
            "    try:\n"
            "        return 1\n"
            "    except (BaseException,):\n"
            "        pass\n\n"
            "def mutable(x=[]):\n"
            "    return x\n\n"
            "def dynamic(text):\n"
            "    return eval(text)\n\n"
            "def shell(cmd):\n"
            "    return run(cmd, shell=True)\n\n"
            "def read(path):\n"
            "    return open(path)\n\n"
            "def read_none(path):\n"
            "    return open(path, encoding=None)\n\n"
            "def path_read(p):\n"
            "    return p.read_text()\n\n"
            "def invariant(x):\n"
            "    assert x\n\n"
            "def untrusted(raw):\n"
            "    return pickle.loads(raw)\n\n"
            "def config(raw):\n"
            "    return yaml.load(raw)\n\n"
            "def unsafe_config(raw):\n"
            "    return yaml.unsafe_load(raw)\n\n"
            "def temp_name():\n"
            "    return tempfile.mktemp()\n\n"
            "def aliased(raw):\n"
            "    return _p.loads(raw)\n\n"
            "def from_imported(raw):\n"
            "    return _loads(raw)\n\n"
            "def marshal_file(stream):\n"
            "    return marshal.load(stream)\n\n"
            "def aliased_yaml(raw):\n"
            "    return _y.load(raw)\n\n"
            "def evil_loader(raw):\n"
            "    return _y.load(raw, Loader=evil.SafeLoader)\n\n"
            "def local_loader(raw):\n"
            "    return yaml.load(raw, Loader=SafeLoader)\n\n"
            "def aliased_temp():\n"
            "    return _mktemp()\n"
        )
        bad_py.write_text(bad_text, encoding="utf-8")
        found = {v.rule for v in check_python(bad_py, bad_text)}
        expected = {
            "bare-except",
            "swallowed-exception",
            "mutable-default",
            "eval-exec",
            "shell-true",
            "open-without-encoding",
            "path-text-without-encoding",
            "assert-in-product",
            "unsafe-deserialization",
            "unsafe-yaml-load",
            "insecure-tempfile",
        }
        check(expected <= found, f"missing python rules: {sorted(expected - found)}")

        clean_py = root / "clean.py"
        clean_text = (
            "import yaml as _yaml\n"
            "from yaml import SafeLoader as _SafeLoader\n"
            "def explained(x):\n"
            "    # code-quality: allow[assert-in-product] - previous-line marker\n"
            "    assert x\n"
            "def ok():\n"
            "    try:\n"
            "        return 1\n"
            "    except Exception:  # code-quality: allow[swallowed-exception] - best effort\n"
            "        pass\n"
            "def binary(path):\n"
            "    return open(path, 'rb')\n"
            "def encoded(path):\n"
            "    return open(path, 'r', -1, 'utf-8')\n"
            "def wrote(p, data):\n"
            "    p.write_text(data, encoding='utf-8')\n"
            "def safe_yaml(raw):\n"
            "    return yaml.load(raw, Loader=yaml.SafeLoader)\n"
            "def positional_yaml(raw):\n"
            "    return yaml.load(raw, yaml.SafeLoader)\n"
            "def aliased_yaml(raw):\n"
            "    return _yaml.load(raw, _SafeLoader)\n"
            "def aliased_yaml_kw(raw):\n"
            "    return _yaml.load(raw, Loader=_yaml.SafeLoader)\n"
            "def safe_temp():\n"
            "    return tempfile.mkstemp()\n"
        )
        clean_py.write_text(clean_text, encoding="utf-8")
        clean_violations = check_python(clean_py, clean_text)
        check(clean_violations == [], f"clean python flagged: {clean_violations}")

        # A marker for one rule must not hide another rule on the same line.
        mixed = "def both(path):\n    return open(path)  # code-quality: allow[assert-in-product]\n"
        mixed_found = {v.rule for v in check_python(root / "mixed.py", mixed)}
        check(mixed_found == {"open-without-encoding"}, f"rule-specific marker failed: {mixed_found}")

        bad_js = root / "bad.js"
        bad_web = (
            "if (el.innerHTML == expected) {}\n"
            "el.innerHTML += html;\n"
            "el.innerHTML = html;\n"
            "eval(code);\n"
            "const decoy = '// code-quality: allow[dom-html-sink]';\n"
            "el.innerHTML = other;\n"
        )
        bad_js.write_text(bad_web, encoding="utf-8")
        web_violations = check_web(bad_js, bad_web)
        web_rules = {v.rule for v in web_violations}
        check({"dom-html-sink", "js-eval"} <= web_rules, f"missing web rules: {web_rules}")
        dom_lines = [v.lineno for v in web_violations if v.rule == "dom-html-sink"]
        check(dom_lines == [2, 3, 6], f"dom-html-sink line selection wrong: {dom_lines}")

        good_js = root / "good.js"
        good_text = (
            "// code-quality: allow[dom-html-sink] - previous line\n"
            "el.innerHTML = x;\n"
            "el.textContent = y;\n"
            "el.innerHTML = z; /* code-quality: allow[dom-html-sink] - inline */\n"
        )
        good_js.write_text(good_text, encoding="utf-8")
        check(check_web(good_js, good_text) == [], "web allowlist marker failed")

        good_html = root / "good.html"
        good_html.write_text(
            "<!-- x -->\n<script>el.innerHTML = x; /* code-quality: allow[dom-html-sink] */</script>\n",
            encoding="utf-8",
        )
        check(check_web(good_html, good_html.read_text(encoding="utf-8")) == [], "html block marker failed")

        broken = root / "broken.py"
        broken.write_text("def bad(:\n", encoding="utf-8")
        syntax = check_python(broken, broken.read_text(encoding="utf-8"))
        check(len(syntax) == 1 and syntax[0].rule == "parse-error", f"syntax error not reported: {syntax}")

        count, violations = scan([root])
        check(count == 6, f"file discovery count {count}")
        check(
            {v.rule for v in violations} >= expected | {"dom-html-sink", "js-eval", "parse-error"},
            "scan did not surface all seeded rules",
        )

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
    except (OSError, UnicodeDecodeError) as exc:
        print(f"code-quality: io error: {exc}", file=sys.stderr)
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
