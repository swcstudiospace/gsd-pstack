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
- `unsafe-deserialization`     calls to `pickle.load`/`pickle.loads`,
                                `_pickle.load`/`_pickle.loads`, or
                                `marshal.load`/`marshal.loads`
- `unsafe-yaml-load`           `yaml.unsafe_load`, or `yaml.load` without a safe Loader
- `insecure-tempfile`          `tempfile.mktemp()` (predictable name race)

Deserialization/tempfile/yaml names resolve only through imports and
module/function assignment aliases visible at the call site (scope and
definition order respected, reassignment invalidates); an unimported
duck-typed root with the same spelling is not flagged.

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
from typing import Dict, Iterable, List, NamedTuple, Sequence, Set, cast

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


_UNSAFE_DESERIALIZERS = {
    "pickle.load",
    "pickle.loads",
    "_pickle.load",
    "_pickle.loads",
    "marshal.load",
    "marshal.loads",
}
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
    "_pickle": ("load", "loads"),
    "marshal": ("load", "loads"),
    "yaml": ("load", "unsafe_load", "SafeLoader", "CSafeLoader", "BaseLoader"),
    "tempfile": ("mktemp",),
}
_STAR_IMPORT_ALL: Dict[str, Set[str] | None] = {
    "pickle": {"PickleError", "PicklingError", "UnpicklingError", "dump", "dumps", "load", "loads"},
    "_pickle": None,
    "marshal": None,
    "yaml": None,
    "tempfile": {
        "BlockingIOError",
        "NamedTemporaryFile",
        "TemporaryDirectory",
        "TemporaryFile",
        "gettempdir",
        "gettempcacheprefix",
        "mkdtemp",
        "mkstemp",
        "mktemp",
        "SpooledTemporaryFile",
    },
}
_STAR_IMPORT_CACHE: Dict[str, Dict[str, str]] = {}


def _known_star_bindings(module: str) -> Dict[str, str]:
    """Deterministic star-import bindings; never imports scanned code.

    Hardcoded ``__all__`` for pickle/tempfile (``None`` = no ``__all__``
    filtering, fall back to the public dangerous names above).
    """
    if module in _STAR_IMPORT_CACHE:
        return _STAR_IMPORT_CACHE[module]
    bindings = {attr: f"{module}.{attr}" for attr in _STAR_IMPORT_ATTRS.get(module, ())}
    allowed = _STAR_IMPORT_ALL.get(module)
    if allowed is not None:
        bindings = {name: target for name, target in bindings.items() if name in allowed}
    _STAR_IMPORT_CACHE[module] = bindings
    return bindings


def _node_pos(node: ast.AST) -> tuple[int, int]:
    return (getattr(node, "lineno", 0), getattr(node, "col_offset", 0))


def _node_end_pos(node: ast.AST) -> tuple[int, int]:
    return (
        getattr(node, "end_lineno", None) or getattr(node, "lineno", 0) or 0,
        getattr(node, "end_col_offset", None) or getattr(node, "col_offset", 0) or 0,
    )


def _target_names(node: ast.AST) -> List[str]:
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, ast.Starred):
        return _target_names(node.value)
    if isinstance(node, (ast.Tuple, ast.List)):
        names: List[str] = []
        for elt in node.elts:
            names.extend(_target_names(elt))
        return names
    return []


def _const_str(node: ast.AST) -> str:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""


def _const_int(node: ast.AST) -> int | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        val = _const_int(node.operand)
        return -val if val is not None else None
    return None


def _map_from(
    value: ast.AST,
    mod_aliases: Dict[str, str],
    nm_aliases: Dict[str, str],
    d_aliases: Dict[str, Dict[str, ast.AST]],
) -> Dict[str, ast.AST] | None:
    """Dict/container-as-dict snapshot: str keys for dicts, str(int) for lists."""
    if isinstance(value, ast.Dict):
        result: Dict[str, ast.AST] = {}
        for key_node, val_node in zip(value.keys, value.values):
            if key_node is None:
                unpacked = _map_from(val_node, mod_aliases, nm_aliases, d_aliases)
                if unpacked is not None and not isinstance(val_node, (ast.List, ast.Tuple)):
                    result.update(unpacked)
                else:
                    for existing in list(result):
                        result[existing] = ast.IfExp(
                            test=ast.Constant(value=True),
                            body=cast("ast.expr", result[existing]),
                            orelse=ast.Name(id="\x00missing"),
                        )
                continue
            if not _const_str(key_node):
                return None
            result[_const_str(key_node)] = val_node
        return result
    if isinstance(value, (ast.List, ast.Tuple)):
        return {str(i): elt for i, elt in enumerate(value.elts)}
    if isinstance(value, ast.Name) and value.id in d_aliases:
        return dict(d_aliases[value.id])
    if isinstance(value, ast.IfExp):
        left = _map_from(value.body, mod_aliases, nm_aliases, d_aliases)
        right = _map_from(value.orelse, mod_aliases, nm_aliases, d_aliases)
        if left is None and right is None:
            return None
        merged: Dict[str, ast.AST] = {}
        for key in set(left or {}) | set(right or {}):
            lv = (left or {}).get(key)
            rv = (right or {}).get(key)
            if lv is None and rv is None:
                continue
            if lv is None:
                # Missing/unknown on the true branch: may be absent or unsafe.
                merged[key] = ast.IfExp(test=value.test, body=ast.Name(id="\x00missing"), orelse=cast("ast.expr", rv))
            elif rv is None:
                merged[key] = ast.IfExp(test=value.test, body=cast("ast.expr", lv), orelse=ast.Name(id="\x00missing"))
            elif lv is rv:
                merged[key] = lv
            else:
                merged[key] = ast.IfExp(test=value.test, body=cast("ast.expr", lv), orelse=cast("ast.expr", rv))
        return merged
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "dict":
        if value.func.id in mod_aliases or value.func.id in nm_aliases:
            return None
        result = {}
        for arg in value.args:
            arg_map = _map_from(arg, mod_aliases, nm_aliases, d_aliases)
            if arg_map is None:
                return None
            result.update(arg_map)
        for kw in value.keywords:
            if kw.arg is None:
                unpacked = _map_from(kw.value, mod_aliases, nm_aliases, d_aliases)
                if unpacked is not None and not isinstance(kw.value, (ast.List, ast.Tuple)):
                    result.update(unpacked)
                else:
                    for existing in list(result):
                        result[existing] = ast.IfExp(
                            test=ast.Constant(value=True),
                            body=cast("ast.expr", result[existing]),
                            orelse=ast.Name(id="\x00missing"),
                        )
                continue
            result[kw.arg] = kw.value
        return result
    return None


_DANGEROUS_CANONICALS = _UNSAFE_DESERIALIZERS | {
    "yaml.load",
    "yaml.unsafe_load",
    "tempfile.mktemp",
    "yaml.UnsafeLoader",
    "yaml.CUnsafeLoader",
}
_MODULE_ROOTS = {"pickle", "_pickle", "marshal", "yaml", "tempfile"}


def _pick_canonicals(canonicals: List[str]) -> str:
    for cand in canonicals:
        if cand in _DANGEROUS_CANONICALS:
            return cand
    for cand in canonicals:
        if cand in _MODULE_ROOTS:
            return cand
    if canonicals and all(canonicals):
        if len(set(canonicals)) == 1:
            return canonicals[0]
        if all(c in _SAFE_YAML_LOADERS for c in canonicals):
            return canonicals[0]
        if all(c in _MODULE_ROOTS for c in canonicals):
            return canonicals[0]
    return ""


def _arg_names(args: ast.arguments) -> List[str]:
    names = [a.arg for a in args.posonlyargs + args.args + args.kwonlyargs]
    if args.vararg:
        names.append(args.vararg.arg)
    if args.kwarg:
        names.append(args.kwarg.arg)
    return names


def _default_pairs(args: ast.arguments) -> List[tuple[str, ast.AST]]:
    pairs: List[tuple[str, ast.AST]] = []
    positional = args.posonlyargs + args.args
    if args.defaults:
        pairs.extend((a.arg, d) for a, d in zip(positional[-len(args.defaults) :], args.defaults))
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        if default is not None:
            pairs.append((arg.arg, default))
    return pairs


_Event = tuple[tuple[int, int], int, str, object, bool]
_CallInfo = tuple[tuple[int, ...], tuple[int, int], tuple[int, ...]]


def _collect_alias_scopes(
    tree: ast.AST, star_exports: Dict[str, Dict[str, str]] | None = None
) -> tuple[Dict[int, List[_Event]], Dict[int, _CallInfo]]:
    """Collect import/assignment events per lexical scope plus each Call's scope chain.

    Events are replayed per call site (see ``_aliases_at``) so an alias only
    applies in scopes enclosing the call and only after its definition;
    a later reassignment to a non-canonical value invalidates it.
    """
    events: Dict[int, List[_Event]] = {}
    call_info: Dict[int, _CallInfo] = {}
    class_scopes: Set[int] = set()
    seq = [0]
    next_scope = [1]

    def without_class_scopes(chain: tuple[int, ...]) -> tuple[int, ...]:
        return tuple(s for s in chain if s not in class_scopes)

    visit_may = [False]

    def add(scope: int, pos: tuple[int, int], kind: str, payload: object, may: bool | None = None) -> None:
        events.setdefault(scope, []).append((pos, seq[0], kind, payload, visit_may[0] if may is None else may))
        seq[0] += 1

    def _const_key(node: ast.AST) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        idx = _const_int(node)
        return str(idx) if idx is not None else None

    def _collect_dict_mutation(node: ast.Call, scope: int) -> None:
        func = node.func
        if not isinstance(func, ast.Attribute) or not isinstance(func.value, ast.Name):
            return
        dict_name = func.value.id
        pos = _node_end_pos(node)
        if func.attr == "update":
            updates: List[tuple[str, ast.AST]] = []
            unknown = False
            for arg in node.args:
                if isinstance(arg, ast.Dict):
                    for key_node, val_node in zip(arg.keys, arg.values):
                        key = _const_key(key_node) if key_node is not None else None
                        if key is None:
                            unknown = True
                        else:
                            updates.append((key, val_node))
                elif isinstance(arg, ast.Name):
                    if updates or unknown:
                        unknown = True
                    else:
                        add(scope, pos, "dict_update_from", (dict_name, arg.id))
                else:
                    unknown = True
            for kw in node.keywords:
                if kw.arg is None:
                    unknown = True
                else:
                    updates.append((kw.arg, kw.value))
            if unknown:
                add(scope, pos, "dict_invalidate", (dict_name,))
            elif updates:
                add(scope, pos, "dict_update", (dict_name, tuple(updates)))
        elif func.attr == "pop":
            key = _const_key(node.args[0]) if node.args else None
            if key is None:
                add(scope, pos, "dict_invalidate", (dict_name,))
            else:
                add(scope, pos, "dict_del", (dict_name, key))
        elif func.attr == "clear":
            add(scope, pos, "dict_clear", (dict_name,))
        elif func.attr in ("setdefault", "popitem"):
            add(scope, pos, "dict_invalidate", (dict_name,))
        elif func.attr == "append":
            if node.args:
                add(scope, pos, "dict_append", (dict_name, node.args[0]))
        elif func.attr == "extend":
            if node.args:
                add(scope, pos, "dict_extend", (dict_name, node.args[0]))

    def _snapshot_dict_map(
        value: ast.AST,
        mod_aliases: Dict[str, str],
        nm_aliases: Dict[str, str],
        d_aliases: Dict[str, Dict[str, ast.AST]],
    ) -> Dict[str, ast.AST] | None:
        if isinstance(value, ast.Dict):
            result: Dict[str, ast.AST] = {}
            for key_node, val_node in zip(value.keys, value.values):
                if key_node is None or not _const_str(key_node):
                    return None
                result[_const_str(key_node)] = val_node
            return result
        if isinstance(value, ast.Name) and value.id in d_aliases:
            return dict(d_aliases[value.id])
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "dict":
            if value.func.id in mod_aliases or value.func.id in nm_aliases:
                return None
            result = {}
            for arg in value.args:
                arg_map = _snapshot_dict_map(arg, mod_aliases, nm_aliases, d_aliases)
                if arg_map is None:
                    return None
                result.update(arg_map)
            for kw in value.keywords:
                if kw.arg is None:
                    return None
                result[kw.arg] = kw.value
            return result
        return None

    def _resolved_default_events(
        new_scope: int,
        chain: tuple[int, ...],
        pos: tuple[int, int],
        fargs: ast.arguments,
        unfiltered: tuple[int, ...],
    ) -> None:
        # Defaults are evaluated at definition time in the enclosing scope
        # (class scopes included), but unfiltered (call-time) outer scopes
        # may gain events after this def before the outer is called.
        # Defer resolution to replay time (see "assign_default"), when
        # collection is complete and those later events are visible.
        pairs = _default_pairs(fargs)
        if not pairs:
            return
        for param, default_expr in pairs:
            add(new_scope, _node_pos(default_expr), "assign_default", (param, default_expr, chain, pos, unfiltered))

    def visit_function(
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        scope: int,
        chain: tuple[int, ...],
        unfiltered: tuple[int, ...] = (),
    ) -> None:
        add(scope, _node_pos(node), "invalidate", (node.name,))
        for dec in node.decorator_list:
            visit(dec, scope, chain, unfiltered)
        fargs = node.args
        for default_node in list(fargs.defaults) + [d for d in fargs.kw_defaults if d is not None]:
            visit(default_node, scope, chain, unfiltered)
        all_args = fargs.posonlyargs + fargs.args + fargs.kwonlyargs
        if fargs.vararg:
            all_args = all_args + [fargs.vararg]
        if fargs.kwarg:
            all_args = all_args + [fargs.kwarg]
        for arg in all_args:
            if arg.annotation is not None:
                visit(arg.annotation, scope, chain, unfiltered)
        returns = getattr(node, "returns", None)
        if returns is not None:
            visit(returns, scope, chain, unfiltered)
        new_scope = next_scope[0]
        next_scope[0] += 1
        add(new_scope, _node_pos(node), "invalidate", tuple(_arg_names(fargs)), may=False)
        _resolved_default_events(new_scope, chain, _node_pos(node), fargs, unfiltered)
        # Function bodies do not capture class scope, and name lookup in a
        # body happens at call time, so enclosing scopes are deferred
        # (unfiltered by position) relative to calls in the body.
        body_chain = without_class_scopes(chain)
        for stmt in node.body:
            visit(stmt, new_scope, body_chain + (new_scope,), body_chain)

    def visit(
        node: ast.AST, scope: int, chain: tuple[int, ...], unfiltered: tuple[int, ...] = (), conditional: bool = False
    ) -> None:
        visit_may[0] = conditional
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            visit_function(node, scope, chain, unfiltered)
            return
        if isinstance(node, ast.ClassDef):
            add(scope, _node_pos(node), "invalidate", (node.name,))
            for dec in node.decorator_list:
                visit(dec, scope, chain, unfiltered)
            for base in node.bases:
                visit(base, scope, chain, unfiltered)
            for kw in node.keywords:
                visit(kw.value, scope, chain, unfiltered)
            new_scope = next_scope[0]
            next_scope[0] += 1
            class_scopes.add(new_scope)
            for stmt in node.body:
                visit(stmt, new_scope, chain + (new_scope,), unfiltered)
            return
        if isinstance(node, ast.Lambda):
            for default in list(node.args.defaults) + [d for d in node.args.kw_defaults if d is not None]:
                visit(default, scope, chain, unfiltered)
            new_scope = next_scope[0]
            next_scope[0] += 1
            add(new_scope, _node_pos(node), "invalidate", tuple(_arg_names(node.args)), may=False)
            _resolved_default_events(new_scope, chain, _node_pos(node), node.args, unfiltered)
            body_chain = without_class_scopes(chain)
            visit(node.body, new_scope, body_chain + (new_scope,), body_chain)
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            comp_scope = next_scope[0]
            next_scope[0] += 1
            bound: List[str] = []
            for gen in node.generators:
                bound.extend(_target_names(gen.target))
            add(comp_scope, _node_pos(node), "invalidate", tuple(bound))
            comp_chain = without_class_scopes(chain) + (comp_scope,)
            for index, gen in enumerate(node.generators):
                if index == 0:
                    visit(gen.iter, scope, chain, unfiltered)
                else:
                    visit(gen.iter, comp_scope, comp_chain, unfiltered)
                visit(gen.target, comp_scope, comp_chain, unfiltered)
                for cond in gen.ifs:
                    visit(cond, comp_scope, comp_chain, unfiltered)
            if isinstance(node, ast.DictComp):
                visit(node.key, comp_scope, comp_chain, unfiltered)
                visit(node.value, comp_scope, comp_chain, unfiltered)
            else:
                visit(node.elt, comp_scope, comp_chain, unfiltered)
            return
        if isinstance(node, ast.Call):
            call_info[id(node)] = (chain, _node_pos(node), unfiltered)
            _collect_dict_mutation(node, scope)
        pos = _node_pos(node)
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    add(scope, pos, "module", (alias.asname, alias.name))
                else:
                    top = alias.name.split(".")[0]
                    add(scope, pos, "module", (top, top))
        elif isinstance(node, ast.ImportFrom):
            if node.level or not node.module:
                pass
            else:
                for alias in node.names:
                    if alias.name == "*":
                        # Bind only names the module actually exports via
                        # __all__ (when defined). Binding is per-name, so a
                        # later assignment to the module name (pickle = len)
                        # leaves star-imported loads intact, and assigning
                        # to loads itself invalidates only loads.
                        bindings = (star_exports or {}).get(node.module)
                        if bindings is None:
                            bindings = _known_star_bindings(node.module)
                        for attr, canonical in bindings.items():
                            add(scope, pos, "name", (attr, canonical))
                    else:
                        add(scope, pos, "name", (alias.asname or alias.name, f"{node.module}.{alias.name}"))
        elif isinstance(node, ast.Assign):
            apos = _node_end_pos(node.value)
            for target in node.targets:
                if isinstance(target, ast.Name):
                    add(scope, apos, "assign", (target.id, node.value))
                elif isinstance(target, (ast.Tuple, ast.List)):
                    add(scope, apos, "assign_targets", ((target,), node.value))
                elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
                    add(scope, apos, "dict_set", (target.value.id, _const_key(target.slice), node.value))
                else:
                    add(scope, apos, "invalidate", tuple(_target_names(target)))
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.value is not None:
                add(scope, _node_end_pos(node.value), "assign", (node.target.id, node.value))
            elif isinstance(node.target, ast.Name):
                pass
            elif (
                isinstance(node.target, ast.Subscript)
                and isinstance(node.target.value, ast.Name)
                and node.value is not None
            ):
                add(
                    scope,
                    _node_end_pos(node.value),
                    "dict_set",
                    (node.target.value.id, _const_key(node.target.slice), node.value),
                )
            else:
                add(
                    scope,
                    _node_end_pos(node.value) if node.value is not None else pos,
                    "invalidate",
                    tuple(_target_names(node.target)),
                )
        elif isinstance(node, ast.AugAssign):
            apos = _node_end_pos(node.value)
            if isinstance(node.target, ast.Subscript) and isinstance(node.target.value, ast.Name):
                add(scope, apos, "dict_invalidate", (node.target.value.id,))
            else:
                add(scope, apos, "invalidate", tuple(_target_names(node.target)))
        elif isinstance(node, ast.NamedExpr) and isinstance(node.target, ast.Name):
            add(scope, _node_end_pos(node.value), "assign", (node.target.id, node.value))
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            add(scope, _node_end_pos(node.iter), "invalidate", tuple(_target_names(node.target)))
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    add(scope, _node_end_pos(item.context_expr), "invalidate", tuple(_target_names(item.optional_vars)))
        elif isinstance(node, ast.ExceptHandler):
            if node.name:
                add(
                    scope,
                    _node_end_pos(node.type) if node.type is not None else pos,
                    "invalidate",
                    (node.name,),
                )
        elif isinstance(node, ast.MatchAs):
            if node.name:
                add(scope, pos, "invalidate", (node.name,))
        elif isinstance(node, ast.MatchStar):
            if node.name:
                add(scope, pos, "invalidate", (node.name,))
        elif isinstance(node, ast.MatchMapping):
            if node.rest:
                add(scope, pos, "invalidate", (node.rest,))
        elif isinstance(node, ast.Delete):
            for target in node.targets:
                if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
                    add(scope, pos, "dict_del", (target.value.id, _const_key(target.slice)))
                else:
                    add(scope, pos, "invalidate", tuple(_target_names(target)))
        for child in ast.iter_child_nodes(node):
            child_cond = conditional
            if isinstance(node, (ast.If, ast.While, ast.For, ast.AsyncFor)):
                if any(child is s for s in list(node.body) + list(node.orelse)):
                    child_cond = True
            elif isinstance(node, ast.Try) or type(node).__name__ == "TryStar":
                if any(
                    child is s for s in list(getattr(node, "body", [])) + list(getattr(node, "orelse", []))
                ) or isinstance(child, ast.ExceptHandler):
                    child_cond = True
            elif isinstance(node, ast.IfExp):
                if child is node.body or child is node.orelse:
                    child_cond = True
            elif isinstance(node, ast.BoolOp):
                if node.values and child is not node.values[0]:
                    child_cond = True
            elif isinstance(node, ast.Match):
                if isinstance(child, ast.match_case):
                    child_cond = True
            elif isinstance(node, ast.match_case):
                child_cond = True
            visit(child, scope, chain, unfiltered, child_cond)

    visit(tree, 0, (0,))
    for scope_events in events.values():
        scope_events.sort(key=lambda e: (e[0], e[1]))
    return events, call_info


def _aliases_at(
    chain: tuple[int, ...],
    pos: tuple[int, int],
    events: Dict[int, List[_Event]],
    unfiltered: tuple[int, ...] = (),
    cache: Dict[object, object] | None = None,
) -> tuple[Dict[str, str], Dict[str, str], Dict[str, Dict[str, ast.AST]]]:
    """Replay events visible at a call site.

    Scopes in ``unfiltered`` lie outside the innermost deferred
    (function/lambda) boundary: their bindings are resolved at call
    time, so position does not filter them, and their events only add to
    what a name may hold. All other scopes apply only events before
    ``pos``.
    """
    unfiltered_set = set(unfiltered)
    module_aliases: Dict[str, str] = {}
    name_aliases: Dict[str, str] = {}
    dict_aliases: Dict[str, Dict[str, ast.AST]] = {}
    # Incremental cursor: reuse state at an earlier pos for same chain.
    incr_key: object = ("incr", chain, unfiltered, id(events)) if cache is not None else None
    incr_entry = cache.get(incr_key) if cache is not None else None
    use_incr = (
        isinstance(incr_entry, tuple)
        and len(incr_entry) == 6
        and isinstance(incr_entry[0], tuple)
        and pos >= incr_entry[0]
    )
    pointers: Dict[int, int] = {}
    stored_replay_scopes: tuple[int, ...] | None = None
    if use_incr and cache is not None:
        _, module_aliases, name_aliases, dict_aliases, pointers, stored_replay_scopes = incr_entry  # type: ignore[misc]
        pointers = dict(pointers)
        del cache[incr_key]

    def _copy_state() -> tuple[Dict[str, str], Dict[str, str], Dict[str, Dict[str, ast.AST]]]:
        memo2: Dict[int, Dict[str, ast.AST]] = {}
        copied: Dict[str, Dict[str, ast.AST]] = {}
        for kk, vv in dict_aliases.items():
            if id(vv) not in memo2:
                memo2[id(vv)] = dict(vv)
            copied[kk] = memo2[id(vv)]
        return dict(module_aliases), dict(name_aliases), copied

    def invalidate(names: Iterable[str]) -> None:
        for name in names:
            module_aliases.pop(name, None)
            name_aliases.pop(name, None)
            dict_aliases.pop(name, None)

    def invalidate_dict(name: str) -> None:
        # An unknown mutation of a dict object affects every variable
        # aliasing that same object, not only the named one.
        obj = dict_aliases.get(name)
        if obj is None:
            dict_aliases.pop(name, None)
            return
        for key in [k for k, v in dict_aliases.items() if v is obj]:
            dict_aliases.pop(key, None)

    def dict_map_from(value: ast.AST) -> Dict[str, ast.AST] | None:
        return _map_from(value, module_aliases, name_aliases, dict_aliases)

    def apply_assign(target: str, value: ast.AST) -> None:
        shared_dict = dict_aliases.get(value.id) if isinstance(value, ast.Name) else None
        dict_map = dict_map_from(value)
        if isinstance(value, ast.Name) and value.id in module_aliases and value.id not in name_aliases:
            module_aliases[target] = module_aliases[value.id]
            name_aliases.pop(target, None)
        else:
            canonical = _resolve_dotted(value, module_aliases, name_aliases, dict_aliases)
            if canonical:
                name_aliases[target] = canonical
                module_aliases.pop(target, None)
            else:
                invalidate((target,))
        if shared_dict is not None:
            dict_aliases[target] = shared_dict
        elif dict_map is not None:
            dict_aliases[target] = dict_map
        else:
            dict_aliases.pop(target, None)

    def _may_merge_value(old_v: ast.AST, new_v: ast.AST) -> ast.AST:
        if old_v is new_v:
            return old_v
        return ast.IfExp(test=ast.Constant(value=True), body=cast("ast.expr", old_v), orelse=cast("ast.expr", new_v))

    def _may_assign_name(target: str, new_name: str | None, new_module: str | None) -> None:
        new_eff = new_module or new_name or ""
        old_eff = name_aliases.get(target) or module_aliases.get(target, "")
        if new_eff and (new_eff in _DANGEROUS_CANONICALS or new_eff in _MODULE_ROOTS):
            if new_module:
                module_aliases[target] = new_module
                name_aliases.pop(target, None)
            else:
                name_aliases[target] = new_eff
                module_aliases.pop(target, None)
        elif old_eff:
            return
        elif new_module:
            module_aliases[target] = new_module
            name_aliases.pop(target, None)
        elif new_name:
            name_aliases[target] = new_name
            module_aliases.pop(target, None)
        else:
            invalidate((target,))

    def _may_assign(target: str, value: ast.AST) -> None:
        shared = dict_aliases.get(value.id) if isinstance(value, ast.Name) else None
        dmap = dict_map_from(value)
        if isinstance(value, ast.Name) and value.id in module_aliases and value.id not in name_aliases:
            _may_assign_name(target, None, module_aliases[value.id])
        else:
            _may_assign_name(target, _resolve_dotted(value, module_aliases, name_aliases, dict_aliases) or None, None)
        if shared is not None:
            if target in dict_aliases and dict_aliases[target] is not shared:
                merged = dict(dict_aliases[target])
                for k2, v2 in shared.items():
                    merged[k2] = _may_merge_value(merged[k2], v2) if k2 in merged else v2
                dict_aliases[target] = merged
            else:
                dict_aliases[target] = shared
        elif dmap is not None:
            if target in dict_aliases:
                merged = dict(dict_aliases[target])
                for k2, v2 in dmap.items():
                    merged[k2] = _may_merge_value(merged[k2], v2) if k2 in merged else v2
                dict_aliases[target] = merged
            else:
                dict_aliases[target] = dmap

    def _may_dict_set(dname: str, dkey: str, dvalue: ast.AST) -> None:
        cur = dict_aliases.get(dname)
        if cur is None:
            dict_aliases[dname] = {dkey: dvalue}
        elif dkey in cur:
            cur[dkey] = _may_merge_value(cur[dkey], dvalue)
        else:
            cur[dkey] = dvalue

    def _may_dict_invalidate(dname: str) -> None:
        obj = dict_aliases.get(dname)
        if obj is None:
            return
        for k2 in list(obj):
            obj[k2] = _may_merge_value(obj[k2], ast.Name(id="\x00missing"))

    def _apply_may(kind: str, payload: object) -> None:
        if kind == "module":
            local2, canon2 = cast(tuple[str, str], payload)
            _may_assign_name(local2, None, canon2)
            if local2 not in dict_aliases:
                pass
        elif kind == "name":
            local2, canon2 = cast(tuple[str, str], payload)
            _may_assign_name(local2, canon2, None)
        elif kind == "invalidate":
            return
        elif kind == "assign":
            tgt2, val2 = cast(tuple[str, ast.AST], payload)
            _may_assign(tgt2, val2)
        elif kind == "assign_targets":
            tgts2, val2 = cast(tuple[tuple[ast.AST, ...], ast.AST], payload)
            tnode2 = tgts2[0]
            if (
                isinstance(tnode2, (ast.Tuple, ast.List))
                and isinstance(val2, (ast.Tuple, ast.List))
                and len(val2.elts) == len(tnode2.elts)
            ):
                for et2, ev2 in zip(tnode2.elts, val2.elts):
                    if isinstance(et2, ast.Name):
                        _may_assign(et2.id, ev2)
            return
        elif kind == "dict_set":
            dn2, dk2, dv2 = cast(tuple[str, str | None, ast.AST], payload)
            if dk2 is None:
                _may_dict_invalidate(dn2)
            else:
                _may_dict_set(dn2, dk2, dv2)
        elif kind == "dict_del":
            dn2, dk2 = cast(tuple[str, str | None], payload)
            cur2 = dict_aliases.get(dn2)
            if cur2 is not None and dk2 is not None and dk2 in cur2:
                cur2[dk2] = _may_merge_value(cur2[dk2], ast.Name(id="\x00missing"))
            elif dk2 is None:
                _may_dict_invalidate(dn2)
        elif kind == "dict_update":
            dn2, ups2 = cast(tuple[str, tuple[tuple[str, ast.AST], ...]], payload)
            for kk2, vv2 in ups2:
                _may_dict_set(dn2, kk2, vv2)
        elif kind == "dict_update_from":
            dn2, src2 = cast(tuple[str, str], payload)
            if src2 != dn2 and src2 in dict_aliases:
                for kk2, vv2 in list(dict_aliases[src2].items()):
                    _may_dict_set(dn2, kk2, vv2)
            elif src2 != dn2:
                _may_dict_invalidate(dn2)
        elif kind == "dict_clear":
            (dn2,) = cast(tuple[str], payload)
            _may_dict_invalidate(dn2)
        elif kind == "dict_invalidate":
            (dn2,) = cast(tuple[str], payload)
            _may_dict_invalidate(dn2)

    prefix_len = (
        len(unfiltered)
        if cache is not None and unfiltered and chain[: len(unfiltered)] == unfiltered and len(unfiltered) < len(chain)
        else 0
    )
    replay_scopes = stored_replay_scopes if use_incr and stored_replay_scopes is not None else chain
    if prefix_len and not use_incr and cache is not None:
        pkey = ("prefix", unfiltered, id(events))
        if pkey not in cache:
            pm, pn, pd = _aliases_at(unfiltered, (10**9, 10**9), events, unfiltered, None)
            _memo2: Dict[int, Dict[str, ast.AST]] = {}
            _pd2: Dict[str, Dict[str, ast.AST]] = {}
            for _k3, _v3 in pd.items():
                if id(_v3) not in _memo2:
                    _memo2[id(_v3)] = dict(_v3)
                _pd2[_k3] = _memo2[id(_v3)]
            cache[pkey] = (dict(pm), dict(pn), _pd2)
        pm2, pn2, pd2 = cast("tuple[Dict[str, str], Dict[str, str], Dict[str, Dict[str, ast.AST]]]", cache[pkey])
        module_aliases.update(pm2)
        name_aliases.update(pn2)
        # Preserve shared-dict identity via memo copy.
        memo: Dict[int, Dict[str, ast.AST]] = {}
        for k2, v2 in pd2.items():
            if id(v2) not in memo:
                memo[id(v2)] = dict(v2)
            dict_aliases[k2] = memo[id(v2)]
        replay_scopes = chain[prefix_len:]
    for scope in replay_scopes:
        _start_idx = pointers.get(scope, 0)
        for _ei, (epos, _seq, kind, payload, may) in enumerate(events.get(scope, ())):
            if _ei < _start_idx:
                continue
            if scope not in unfiltered_set and epos >= pos:
                break
            pointers[scope] = _ei + 1
            # A deferred body can run at any point after its definition, so no
            # rebinding in an enclosing scope is certain to hide a dangerous name.
            if (may or scope in unfiltered_set) and kind in (
                "module",
                "name",
                "invalidate",
                "assign",
                "assign_targets",
                "dict_set",
                "dict_del",
                "dict_update",
                "dict_update_from",
                "dict_clear",
                "dict_invalidate",
            ):
                _apply_may(kind, payload)
                continue
            if kind == "module":
                local, canonical_name = cast(tuple[str, str], payload)
                module_aliases[local] = canonical_name
                name_aliases.pop(local, None)
                dict_aliases.pop(local, None)
            elif kind == "name":
                local, canonical_name = cast(tuple[str, str], payload)
                name_aliases[local] = canonical_name
                module_aliases.pop(local, None)
                dict_aliases.pop(local, None)
            elif kind == "invalidate":
                invalidate(cast(Iterable[str], payload))
            elif kind == "assign_resolved":
                param, canonical, dmap = cast(tuple[str, str, Dict[str, ast.AST] | None], payload)
                invalidate((param,))
                if canonical:
                    name_aliases[param] = canonical
                if dmap is not None:
                    dict_aliases[param] = dict(dmap)
            elif kind == "assign_default":
                param, default_expr, def_chain, def_pos, def_unfiltered = cast(
                    tuple[str, ast.AST, tuple[int, ...], tuple[int, int], tuple[int, ...]], payload
                )
                default_key = ("default", id(default_expr))
                if cache is not None and default_key in cache:
                    canonical2, dmap2 = cache[default_key]  # type: ignore[misc]
                else:
                    sm, sn, sd = _aliases_at(def_chain, def_pos, events, def_unfiltered, cache)
                    canonical2 = _resolve_dotted(default_expr, sm, sn, sd)
                    dmap2 = _map_from(default_expr, sm, sn, sd)
                    if cache is not None:
                        cache[default_key] = (canonical2, dict(dmap2) if dmap2 is not None else None)
                invalidate((param,))
                if canonical2:
                    name_aliases[param] = canonical2
                if dmap2 is not None:
                    dict_aliases[param] = dict(dmap2)
            elif kind == "dict_append":
                dname2, dvalue2 = cast(tuple[str, ast.AST], payload)
                cur = dict_aliases.setdefault(dname2, {})
                cur[str(len(cur))] = dvalue2
            elif kind == "dict_extend":
                dname2, darg2 = cast(tuple[str, ast.AST], payload)
                ext_map = dict_map_from(darg2)
                if ext_map is not None:
                    cur = dict_aliases.setdefault(dname2, {})
                    vals = [
                        ext_map[k]
                        for k in sorted(ext_map, key=lambda x: (0, int(x)) if x.lstrip("-").isdigit() else (1, x))
                    ]
                    base = len(cur)
                    for off, element in enumerate(vals):
                        cur[str(base + off)] = element
            elif kind == "assign":
                target, value = cast(tuple[str, ast.AST], payload)
                apply_assign(target, value)
            elif kind == "assign_targets":
                targets, value = cast(tuple[tuple[ast.AST, ...], ast.AST], payload)
                target_node = targets[0]
                if (
                    isinstance(target_node, (ast.Tuple, ast.List))
                    and isinstance(value, (ast.Tuple, ast.List))
                    and len(value.elts) == len(target_node.elts)
                ):
                    for elt_target, elt_value in zip(target_node.elts, value.elts):
                        if isinstance(elt_target, ast.Name):
                            apply_assign(elt_target.id, elt_value)
                        else:
                            invalidate(_target_names(elt_target))
                else:
                    invalidate(_target_names(target_node))
            elif kind == "dict_set":
                dname, dkey, dvalue = cast(tuple[str, str | None, ast.AST], payload)
                if dkey is None:
                    invalidate_dict(dname)
                elif dname in dict_aliases:
                    dict_aliases[dname][dkey] = dvalue
                else:
                    dict_aliases[dname] = {dkey: dvalue}
            elif kind == "dict_del":
                dname, dkey = cast(tuple[str, str | None], payload)
                if dkey is None:
                    invalidate_dict(dname)
                elif dname in dict_aliases:
                    dict_aliases[dname].pop(dkey, None)
            elif kind == "dict_update":
                dname, updates = cast(tuple[str, tuple[tuple[str, ast.AST], ...]], payload)
                dict_aliases.setdefault(dname, {}).update(dict(updates))
            elif kind == "dict_update_from":
                dname, source = cast(tuple[str, str], payload)
                if source == dname:
                    pass
                elif source in dict_aliases:
                    if dname in dict_aliases:
                        dict_aliases[dname].update(dict_aliases[source])
                    else:
                        dict_aliases[dname] = dict(dict_aliases[source])
                else:
                    invalidate_dict(dname)
            elif kind == "dict_clear":
                (dname,) = cast(tuple[str], payload)
                if dname in dict_aliases:
                    dict_aliases[dname].clear()
                else:
                    dict_aliases[dname] = {}
            elif kind == "dict_invalidate":
                (dname,) = cast(tuple[str], payload)
                invalidate_dict(dname)
    if incr_key is not None and cache is not None:
        _existing = cache.get(incr_key)
        if use_incr or not isinstance(_existing, tuple) or len(_existing) != 6 or pos >= _existing[0]:
            cache[incr_key] = (pos, module_aliases, name_aliases, dict_aliases, dict(pointers), tuple(replay_scopes))
        return _copy_state()
    return module_aliases, name_aliases, dict_aliases


def _dynamic_module(expr: ast.AST, module_aliases: Dict[str, str], name_aliases: Dict[str, str]) -> str:
    """Module named by ``__import__('pickle')``/``import_module('pickle')``, else ``""``."""
    if not isinstance(expr, ast.Call) or not expr.args:
        return ""
    func = expr.func
    is_import = False
    if isinstance(func, ast.Name):
        is_import = func.id == "__import__" or name_aliases.get(func.id) == "importlib.import_module"
    elif isinstance(func, ast.Attribute):
        is_import = _resolve_dotted(func, module_aliases, name_aliases) == "importlib.import_module"
    return _const_str(expr.args[0]) if is_import else ""


def _branch_canonicals(
    expr: ast.AST,
    module_aliases: Dict[str, str],
    name_aliases: Dict[str, str],
    dict_aliases: Dict[str, Dict[str, ast.AST]] | None = None,
) -> List[str]:
    if isinstance(expr, ast.IfExp):
        return _branch_canonicals(expr.body, module_aliases, name_aliases, dict_aliases) + _branch_canonicals(
            expr.orelse, module_aliases, name_aliases, dict_aliases
        )
    if isinstance(expr, ast.BoolOp):
        out: List[str] = []
        for v in expr.values:
            out.extend(_branch_canonicals(v, module_aliases, name_aliases, dict_aliases))
        return out
    return [_resolve_dotted(expr, module_aliases, name_aliases, dict_aliases)]


def _resolve_dotted(
    expr: ast.AST,
    module_aliases: Dict[str, str],
    name_aliases: Dict[str, str],
    dict_aliases: Dict[str, Dict[str, ast.AST]] | None = None,
) -> str:
    """Canonical dotted name for Name/Attribute/Subscript/dynamic expressions.

    Roots must resolve through the given import/assignment aliases; there
    is no literal fallback, so an unimported duck-typed ``pickle``/``yaml``
    root does not resolve.
    """
    if isinstance(expr, ast.Name):
        return name_aliases.get(expr.id) or module_aliases.get(expr.id, "")
    if isinstance(expr, ast.Attribute):
        parts: List[str] = []
        cur: ast.AST = expr
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        base = _resolve_dotted(cur, module_aliases, name_aliases, dict_aliases)
        if not base:
            return ""
        return ".".join([base, *reversed(parts)])
    if isinstance(expr, ast.IfExp):
        return _pick_canonicals(_branch_canonicals(expr, module_aliases, name_aliases, dict_aliases))
    if isinstance(expr, ast.BoolOp):
        return _pick_canonicals(_branch_canonicals(expr, module_aliases, name_aliases, dict_aliases))
    if isinstance(expr, ast.Subscript) and isinstance(expr.value, ast.Attribute) and expr.value.attr == "__dict__":
        base = _resolve_dotted(expr.value.value, module_aliases, name_aliases, dict_aliases)
        attr = _const_str(expr.slice)
        return f"{base}.{attr}" if base and attr else ""
    if isinstance(expr, ast.Subscript):
        dict_aliases = dict_aliases or {}
        idx = _const_int(expr.slice)
        skey = _const_str(expr.slice)
        elements: List[ast.AST] | None = None
        mapping: Dict[str, ast.AST] | None = None
        if isinstance(expr.value, (ast.List, ast.Tuple)):
            elements = list(expr.value.elts)
        elif isinstance(expr.value, ast.Dict):
            for kn, vn in zip(expr.value.keys, expr.value.values):
                if kn is not None and _const_str(kn) == skey and skey:
                    return _resolve_dotted(vn, module_aliases, name_aliases, dict_aliases)
            return ""
        elif isinstance(expr.value, ast.Name) and expr.value.id in dict_aliases:
            mapping = dict_aliases[expr.value.id]
        if elements is not None:
            if idx is not None:
                return (
                    _resolve_dotted(elements[idx], module_aliases, name_aliases, dict_aliases)
                    if -len(elements) <= idx < len(elements)
                    else ""
                )
            return _pick_canonicals([_resolve_dotted(e, module_aliases, name_aliases, dict_aliases) for e in elements])
        if mapping is not None:
            if skey and skey in mapping:
                return _resolve_dotted(mapping[skey], module_aliases, name_aliases, dict_aliases)
            if idx is not None:
                if str(idx) in mapping:
                    return _resolve_dotted(mapping[str(idx)], module_aliases, name_aliases, dict_aliases)
                int_keys = [k for k in mapping if k.lstrip("-").isdigit()]
                if int_keys and all(str(i) in mapping for i in range(len(int_keys))):
                    nidx = idx + len(int_keys) if idx < 0 else idx
                    if str(nidx) in mapping:
                        return _resolve_dotted(mapping[str(nidx)], module_aliases, name_aliases, dict_aliases)
                return ""
            return _pick_canonicals(
                [_resolve_dotted(v, module_aliases, name_aliases, dict_aliases) for v in mapping.values()]
            )
        return ""
    if isinstance(expr, ast.Call):
        module = _dynamic_module(expr, module_aliases, name_aliases)
        if module:
            return module
        if isinstance(expr.func, ast.Name) and expr.func.id == "getattr" and len(expr.args) >= 2:
            base = _resolve_dotted(expr.args[0], module_aliases, name_aliases)
            attr = _const_str(expr.args[1])
            return f"{base}.{attr}" if base and attr else ""
    return ""


def _canonical_dotted(
    expr: ast.AST,
    module_aliases: Dict[str, str] | None = None,
    name_aliases: Dict[str, str] | None = None,
    dict_aliases: Dict[str, Dict[str, ast.AST]] | None = None,
) -> str:
    """Canonical ``module.attr`` for a Name/Attribute expression, else ``""``.

    A bare Name resolves only through from-import/assignment aliases
    (never by spelling); an Attribute chain resolves only when its root
    is a known module/name alias visible at the call site.
    """
    module_aliases = module_aliases or {}
    name_aliases = name_aliases or {}
    if isinstance(expr, ast.Name):
        return name_aliases.get(expr.id, "")
    return _resolve_dotted(expr, module_aliases, name_aliases, dict_aliases)


def _dotted_call_name(
    node: ast.Call,
    module_aliases: Dict[str, str] | None = None,
    name_aliases: Dict[str, str] | None = None,
    dict_aliases: Dict[str, Dict[str, ast.AST]] | None = None,
) -> str:
    """Return the canonical ``module.function`` for a call, else ``""``."""
    return _resolve_dotted(node.func, module_aliases or {}, name_aliases or {}, dict_aliases)


def _yaml_loader_is_safe(
    node: ast.Call,
    module_aliases: Dict[str, str] | None = None,
    name_aliases: Dict[str, str] | None = None,
    dict_aliases: Dict[str, Dict[str, ast.AST]] | None = None,
) -> bool:
    """True when ``yaml.load`` names a safe Loader (keyword, positional, or ``**`` mapping).

    The Loader must resolve to a yaml loader by its canonical dotted name,
    so a same-named class from elsewhere (``evil.SafeLoader``, a local
    ``SafeLoader``) does not pass.
    """
    module_aliases = module_aliases or {}
    name_aliases = name_aliases or {}
    dict_aliases = dict_aliases or {}

    def from_mapping(expr: ast.AST) -> tuple[ast.AST | None, bool]:
        if isinstance(expr, ast.Dict):
            loader: ast.AST | None = None
            known = True
            for key_node, val_node in zip(expr.keys, expr.values):
                if key_node is None:
                    sub_loader, sub_known = from_mapping(val_node)
                    if sub_known and sub_loader is not None:
                        loader = sub_loader
                        known = True
                    elif not sub_known:
                        loader = None
                        known = False
                    continue
                key = _const_str(key_node)
                if key == "Loader":
                    loader = val_node
                    known = True
                elif not key:
                    known = False
            return loader, known
        if isinstance(expr, ast.Name) and expr.id in dict_aliases:
            return dict_aliases[expr.id].get("Loader"), True
        return None, False

    candidate: ast.AST | None = None
    seen = False
    unknown = False
    if len(node.args) >= 2:
        candidate = node.args[1]
        seen = True
    for kw in node.keywords:
        if kw.arg == "Loader":
            candidate = kw.value
            seen = True
            unknown = False
        elif kw.arg is None:
            loader, known = from_mapping(kw.value)
            if not known:
                candidate = None
                seen = False
                unknown = True
            elif loader is not None:
                candidate = loader
                seen = True
                unknown = False
    if unknown or not seen or candidate is None:
        return False
    if isinstance(candidate, ast.Name):
        # A bare name is safe only via a from-import/assignment that
        # resolves to yaml's loader, never by spelling alone.
        return name_aliases.get(candidate.id, "") in _SAFE_YAML_LOADERS
    return _canonical_dotted(candidate, module_aliases, name_aliases, dict_aliases) in _SAFE_YAML_LOADERS


def check_python(path: Path, text: str) -> List[Violation]:
    """AST rules over one Python source text."""
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as exc:
        return [Violation(str(path), exc.lineno or 1, "parse-error", exc.msg)]
    comments = _python_comment_markers(text)
    alias_events, call_info = _collect_alias_scopes(tree)
    alias_cache: Dict[object, object] = {}
    exact_cache: Dict[_CallInfo, tuple[Dict[str, str], Dict[str, str], Dict[str, Dict[str, ast.AST]]]] = {}

    def aliases_for(node: ast.Call) -> tuple[Dict[str, str], Dict[str, str], Dict[str, Dict[str, ast.AST]]]:
        chain, pos, unfiltered = call_info.get(id(node), ((0,), _node_pos(node), ()))
        key = (chain, pos, unfiltered)
        if key not in exact_cache:
            exact_cache[key] = _aliases_at(chain, pos, alias_events, unfiltered, alias_cache)
        return exact_cache[key]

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
            module_aliases, name_aliases, dict_aliases = aliases_for(node)
            dotted = _dotted_call_name(node, module_aliases, name_aliases, dict_aliases)
            if dotted in _UNSAFE_DESERIALIZERS:
                flag(node, "unsafe-deserialization", f"{dotted}() deserializes untrusted bytes into objects")
            if dotted == "yaml.unsafe_load" or (
                dotted == "yaml.load" and not _yaml_loader_is_safe(node, module_aliases, name_aliases, dict_aliases)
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
            "import pickle\n"
            "import pickle as _p\n"
            "from pickle import loads as _loads\n"
            "import marshal\n"
            "import yaml\n"
            "import yaml as _y\n"
            "import tempfile\n"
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
            "    return _mktemp()\n\n"
            "def module_chain(raw):\n"
            "    _m = pickle\n"
            "    return _m.loads(raw)\n\n"
            "def dynamic(raw):\n"
            "    return getattr(pickle, 'loads')(raw)\n\n"
            "def default_alias(raw, _f=pickle.loads):\n"
            "    return _f(raw)\n"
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
            "import yaml\n"
            "import yaml as _yaml\n"
            "import tempfile\n"
            "from pickle import loads as _loads_alias\n"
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
            "def duck_typed(pickle, yaml, tempfile):\n"
            "    return pickle.loads(yaml.load(tempfile.mktemp()))\n"
            "def reassigned(raw):\n"
            "    _loads_alias = len\n"
            "    return _loads_alias(raw)\n"
            "def kwargs_yaml(raw):\n"
            "    _opts = {'Loader': yaml.SafeLoader}\n"
            "    return yaml.load(raw, **_opts)\n"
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
