#!/usr/bin/env python3
"""Read-only blast-radius scan over a text/import reference graph.

Mirrors the upstream blast-radius skill's "what could this break"
question as a host-independent, stdlib-only script: given a repo
tree (--root) and the changed paths (--changed, one per line), it
builds a reference graph over the tree and reports every file that
transitively references a changed file.

Edges (file -> files it references)
-----------------------------------
text: a path-like token in the file whose longest suffix matching a
  tree path resolves to that path (covers ``src/a.py`` mentions and
  absolute-ish ``/repo/src/a.py`` tokens).
quoted relative specs: ``"./b.ts"`` / ``'../lib/core.py'`` imports
  and requires, resolved against the referencing file with common
  extension and ``/index`` candidates.
python imports (``.py`` files, via ast): absolute and relative
  ``import`` / ``from`` statements resolved to module files under
  the root or the referencing file's directory.

Files containing a NUL byte in their head are treated as binary and
skipped for reference extraction (still graph nodes). A file that
cannot be read as UTF-8 is an ``unreadable_file`` finding.

Output (sorted, deterministic)
------------------------------
changed: the requested changed paths, normalized, sorted-unique
  (absent ones included; each absent one is a finding).
affected: ``[{"path", "via", "depth"}]`` sorted by (depth, path);
  depth is the shortest reference-chain length to a changed file
  and via is the intermediate file on that chain (the changed file
  itself at depth 1).
counts: ``{"affected", "by_depth", "changed", "files",
  "references"}`` -- affected total, per-depth totals, requested
  changed count, tree file count, total reference edges.
findings: ``changed_absent`` (changed path not a file in the tree),
  ``unreadable_file``, ``dangling_ref`` (a quoted relative spec, a
  relative Python import, or an absolute Python import into a
  top-level package present in the tree, resolving to no file),
  ``empty_changed`` (the changed file lists no paths).

Exit codes
----------
0 -- scan complete, no findings (or a passing --self-test).
1 -- findings listed (or a failing --self-test).
2 -- usage error (argparse, missing --root/--changed, nonexistent
     root, unreadable --changed file). Errors go to stderr as JSON.

Read-only: the script writes nothing outside --self-test temp dirs.
"""

from __future__ import annotations

import argparse
import ast
import collections
import json
import os
import posixpath
import re
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

SKIP_DIRS = {
    ".git", ".hg", ".svn", "__pycache__", "node_modules", ".venv",
    "venv", ".tox", ".mypy_cache", ".pytest_cache", "dist", "build",
}
TOKEN_RE = re.compile(r"[A-Za-z0-9_.\-/]+")
QUOTED_REL_RE = re.compile(r"""(['"])(\.{1,2}/[^'"\n]+)\1""")
EXT_CANDIDATES = (
    "", ".js", ".ts", ".tsx", ".jsx", ".mjs", ".cjs", ".json",
    ".py", ".md", ".txt",
)

CODES = (
    "changed_absent",
    "dangling_ref",
    "empty_changed",
    "unreadable_file",
)


def _finding(code: str, path: str, detail: str) -> dict[str, str]:
    return {"code": code, "path": path, "detail": detail}


def _norm_entry(entry: str) -> str:
    entry = entry.strip()
    while entry.startswith("./"):
        entry = entry[2:]
    if not entry:
        return entry
    return posixpath.normpath(entry)


def _resolve_relative(source_rel: str, spec: str, nodes: set[str]) -> tuple[list[str], str]:
    """Resolve a ./ ../ spec against source_rel's directory.

    Returns (found_paths, base) where base is the normalized target
    path (possibly outside the tree, starting with ``../``).
    """
    base_dir = posixpath.dirname(source_rel)
    base = posixpath.normpath(posixpath.join(base_dir, spec))
    if base == ".":
        base = ""
    if base == ".." or base.startswith("../"):
        return [], base
    candidates = [base]
    candidates += [base + ext for ext in EXT_CANDIDATES[1:]]
    candidates += [base + "/index" + ext for ext in EXT_CANDIDATES]
    found = [c for c in candidates if c in nodes]
    return found, base


def _module_candidates(base_dir_rel: str, dotted: str) -> list[str]:
    parts = [p for p in dotted.split(".") if p]
    if not parts:
        return []
    rel = "/".join(parts)
    joined = f"{base_dir_rel}/{rel}" if base_dir_rel else rel
    return [joined + ".py", joined + "/__init__.py"]


def _python_edges(source_rel: str, text: str, nodes: set[str],
                  top_levels: set[str]) -> tuple[set[str], list[str]]:
    """Return (targets, dangling_details) from Python import statements."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return set(), []
    source_dir = posixpath.dirname(source_rel)
    targets: set[str] = set()
    dangling: list[str] = []

    def resolve(base_dirs: list[str], dotted: str) -> list[str]:
        found: list[str] = []
        for base_dir in base_dirs:
            for candidate in _module_candidates(base_dir, dotted):
                if candidate in nodes:
                    found.append(candidate)
        return found

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found = resolve(["", source_dir], alias.name)
                targets.update(found)
                top = alias.name.split(".")[0]
                if not found and top in top_levels:
                    dangling.append(
                        f"import '{alias.name}' resolves to an absent module")
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                package_parts = source_dir.split("/") if source_dir else []
                for _ in range(node.level - 1):
                    if package_parts:
                        package_parts.pop()
                base_dir = "/".join(package_parts)
                module = node.module or ""
                found = resolve([base_dir], module) if module else []
                for alias in node.names:
                    sub = f"{module}.{alias.name}" if module else alias.name
                    found += resolve([base_dir], sub)
                targets.update(found)
                if not found:
                    written = "." * node.level + module
                    dangling.append(
                        f"relative import '{written}' resolves to an "
                        f"absent module")
            else:
                module = node.module or ""
                found = resolve(["", source_dir], module)
                for alias in node.names:
                    found += resolve(
                        ["", source_dir], f"{module}.{alias.name}")
                targets.update(found)
                top = module.split(".")[0] if module else ""
                if not found and top in top_levels:
                    dangling.append(
                        f"import '{module}' resolves to an absent module")
    return targets, dangling


def _text_edges(source_rel: str, text: str, nodes: set[str]) -> set[str]:
    """Return tree paths referenced by path-like tokens in text."""
    targets: set[str] = set()
    for token in TOKEN_RE.findall(text):
        token = token.lstrip("/")
        while token.startswith("./"):
            token = token[2:]
        if not token:
            continue
        parts = token.split("/")
        if ".." in parts:
            continue  # resolved via the quoted-relative-spec leg
        parts = [p for p in parts if p not in ("", ".")]
        for index in range(len(parts)):
            suffix = "/".join(parts[index:])
            if suffix in nodes:
                targets.add(suffix)
                break  # longest matching suffix only
    targets.discard(source_rel)
    return targets


def _collect_files(root: Path) -> list[str]:
    """Return sorted relative posix paths of every file under root."""
    files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            rel = (Path(dirpath) / name).relative_to(root).as_posix()
            files.append(rel)
    return sorted(files)


def scan_tree(root: Path, changed_entries: list[str]) -> dict[str, Any]:
    """Return the blast-radius payload for root and changed entries."""
    files = _collect_files(root)
    nodes = set(files)
    top_levels = {rel.split("/")[0] for rel in files}
    # A top-level module file ``pkg.py`` also names package ``pkg``.
    for rel in files:
        path = PurePosixPath(rel)
        if path.suffix.lower() == ".py":
            top_levels.add(path.with_suffix("").as_posix().split("/")[0])

    findings: list[dict[str, str]] = []
    texts: dict[str, str] = {}
    for rel in files:
        try:
            data = (root / rel).read_bytes()
        except OSError as exc:
            findings.append(_finding(
                "unreadable_file", rel,
                f"cannot read file: {exc.strerror or exc}"))
            continue
        if b"\x00" in data[:8192]:
            continue  # binary: a node, but with no text references
        try:
            texts[rel] = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            findings.append(_finding(
                "unreadable_file", rel, f"cannot read file as UTF-8: {exc}"))

    references: dict[str, set[str]] = {}
    total_edges = 0
    for rel in files:
        text = texts.get(rel)
        if text is None:
            references[rel] = set()
            continue
        targets = _text_edges(rel, text, nodes)
        seen_specs: set[str] = set()
        for match in QUOTED_REL_RE.finditer(text):
            spec = match.group(2)
            if spec in seen_specs:
                continue
            seen_specs.add(spec)
            found, base = _resolve_relative(rel, spec, nodes)
            targets.update(found)
            if not found:
                if base == ".." or base.startswith("../"):
                    detail = (f"reference '{spec}' resolves outside "
                               f"the tree")
                else:
                    detail = (f"reference '{spec}' resolves to '{base}' "
                               f"which is absent from the tree")
                findings.append(_finding("dangling_ref", rel, detail))
        if PurePosixPath(rel).suffix.lower() == ".py":
            py_targets, py_dangling = _python_edges(
                rel, text, nodes, top_levels)
            targets.update(py_targets)
            for detail in py_dangling:
                findings.append(_finding("dangling_ref", rel, detail))
        targets.discard(rel)
        references[rel] = targets
        total_edges += len(targets)

    changed = sorted({_norm_entry(e) for e in changed_entries if e.strip()})
    changed = [c for c in changed if c]
    if not changed:
        findings.append(_finding(
            "empty_changed", "", "changed file lists no paths"))
    present: list[str] = []
    for entry in changed:
        if entry in nodes:
            present.append(entry)
        else:
            findings.append(_finding(
                "changed_absent", entry,
                "changed path is absent from the tree as a file"))

    dependents: collections.defaultdict[str, set[str]] = collections.defaultdict(set)
    for source, targets in references.items():
        for target in targets:
            dependents[target].add(source)

    depth = {path: 0 for path in present}
    via: dict[str, str] = {}
    queue = collections.deque(sorted(present))
    while queue:
        current = queue.popleft()
        for dependent in sorted(dependents.get(current, ())):
            if dependent not in depth:
                depth[dependent] = depth[current] + 1
                via[dependent] = current
                queue.append(dependent)

    affected: list[dict[str, Any]] = [
        {"path": path, "via": via[path], "depth": depth[path]}
        for path in depth if depth[path] > 0
    ]
    affected.sort(key=lambda item: (item["depth"], item["path"]))
    by_depth: dict[str, int] = {}
    for item in affected:
        key = str(item["depth"])
        by_depth[key] = by_depth.get(key, 0) + 1

    findings.sort(key=lambda f: (f["code"], f["path"], f["detail"]))
    return {
        "affected": affected,
        "changed": changed,
        "counts": {
            "affected": len(affected),
            "by_depth": {k: by_depth[k] for k in sorted(by_depth, key=int)},
            "changed": len(changed),
            "files": len(files),
            "references": total_edges,
        },
        "findings": findings,
    }


def read_changed(path: str | Path) -> list[str]:
    """Return the changed entries (one per line; blanks/# skipped)."""
    text = Path(path).read_text(encoding="utf-8")
    entries: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            entries.append(line)
    return entries


def _write(root: Path, rel: str, text: str | bytes) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def _fixture_tree(tmp: Path, name: str, dirty: bool=False) -> Path:
    repo = tmp / name
    _write(repo, "lib/core.py", "def f():\n    return 1\n")
    _write(repo, "lib/util.py", "from lib.core import f\n\n\ndef g():\n    return f()\n")
    _write(repo, "app/main.py", "from lib.util import g\n")
    _write(repo, "app/readme.py", "# notes\n# see lib/core.py for the core logic\n")
    _write(repo, "app/other.py", "VALUE = 1\n")
    _write(repo, "web/ui.ts", 'import { f } from "../lib/core.py";\n')
    if dirty:
        _write(repo, "web/dangling.ts", 'import { y } from "./gone.ts";\n')
        _write(repo, "app/bad.py", b"\xff\xfe not utf-8\n")
    return repo


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: object, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)
        clean = _fixture_tree(tmp, "clean")
        result = scan_tree(clean, ["lib/core.py"])
        expected_affected = [
            {"path": "app/readme.py", "via": "lib/core.py", "depth": 1},
            {"path": "lib/util.py", "via": "lib/core.py", "depth": 1},
            {"path": "web/ui.ts", "via": "lib/core.py", "depth": 1},
            {"path": "app/main.py", "via": "lib/util.py", "depth": 2},
        ]
        expect(result["affected"] == expected_affected,
               "clean: exact affected set")
        expect(result["changed"] == ["lib/core.py"], "clean: changed echo")
        expect(result["counts"]["by_depth"] == {"1": 3, "2": 1},
               "clean: exact by_depth counts")
        expect(result["counts"]["affected"] == 4, "clean: affected count")
        expect(result["findings"] == [], "clean: no findings")
        expect(scan_tree(clean, ["lib/core.py"]) == result,
               "clean: deterministic on re-run")

        dirty = _fixture_tree(tmp, "dirty", dirty=True)
        dirty_result = scan_tree(dirty, ["lib/core.py", "lib/missing.py"])
        dirty_findings = {(f["code"], f["path"]) for f in dirty_result["findings"]}
        expect(("changed_absent", "lib/missing.py") in dirty_findings,
               "dirty: changed_absent fires")
        expect(("dangling_ref", "web/dangling.ts") in dirty_findings,
               "dirty: dangling_ref fires")
        expect(("unreadable_file", "app/bad.py") in dirty_findings,
               "dirty: unreadable_file fires")
        expect(dirty_result["affected"] == expected_affected,
               "dirty: affected set unchanged")

        def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run([sys.executable, str(script), *args],
                                  capture_output=True, text=True, check=False)

        changed_file = _write(tmp, "changed.txt", "lib/core.py\n")
        ok = run_cli("--root", str(clean), "--changed", str(changed_file))
        expect(ok.returncode == 0, "cli-clean: exits 0")
        try:
            payload = json.loads(ok.stdout)
            expect(payload["affected"] == expected_affected
                   and payload["findings"] == [], "cli-clean: JSON shape")
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-clean: JSON shape")

        absent_file = _write(tmp, "absent.txt", "lib/missing.py\n")
        expect(run_cli("--root", str(clean), "--changed",
                       str(absent_file)).returncode == 1,
               "cli-absent-changed: exits 1")
        empty_file = _write(tmp, "empty.txt", "\n# nothing\n")
        expect(run_cli("--root", str(clean), "--changed",
                       str(empty_file)).returncode == 1,
               "cli-empty-changed: exits 1")
        expect(run_cli("--root", str(tmp / "nope"), "--changed",
                       str(changed_file)).returncode == 2,
               "cli-missing-root: exits 2")
        expect(run_cli("--root", str(clean), "--changed",
                       str(tmp / "nope.txt")).returncode == 2,
               "cli-missing-changed-file: exits 2")
        expect(run_cli().returncode == 2, "cli-no-args: exits 2")
    return 1 if failures else 0


def _usage_error(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only blast-radius scan: given changed paths, "
        "report everything that transitively references them; prints "
        "sorted JSON to stdout.",
        epilog="Exit codes: 0 = scan complete, no findings, "
        "1 = findings (absent changed path, unreadable file, dangling "
        "reference), 2 = usage error. "
        "--self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument("--root", default=None,
                        help="repo root to scan (required)")
    parser.add_argument("--changed", default=None,
                        help="file listing changed paths, one per line "
                        "(required)")
    parser.add_argument("--self-test", action="store_true",
                        help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if not args.root:
        parser.error("--root is required")
    if not args.changed:
        parser.error("--changed is required")
    root = Path(args.root)
    if not root.is_dir():
        return _usage_error(
            f"root '{root.as_posix()}' does not exist or is not a directory"
        )
    try:
        changed_entries = read_changed(args.changed)
    except (OSError, UnicodeDecodeError) as exc:
        return _usage_error(f"cannot read changed file: {exc}")

    result = scan_tree(root, changed_entries)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
