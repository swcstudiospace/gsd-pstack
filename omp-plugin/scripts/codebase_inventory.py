#!/usr/bin/env python3
"""Read-only codebase inventory for a directory tree (row 9, codebase-inventory).

Walks ``--root`` in sorted order and emits one sorted deterministic
JSON object on stdout::

    {"by_ext": {ext: {"bytes": int, "files": int}},
     "files": [{"bytes": int, "ext": str, "path": str}, ...],
     "findings": [{"code": str, "detail": str, "path": str}, ...],
     "submodules": [str, ...],
     "symlinks": [str, ...],
     "totals": {"bytes": int, "files": int}}

Semantics (all paths repo-relative POSIX, every list sorted):

* Only file metadata is read (``stat`` sizes); file contents are never
  opened, so the walk is fast and needs no network.
* Directories named ``.git`` are pruned at any depth.
* A child directory containing a ``.git`` *file* (a submodule or
  linked worktree checkout) is listed in ``submodules`` and is not
  descended into, so none of its files are counted.  A ``.git`` file
  directly in the root is inventoried as a regular file.
* ``ext`` is the single lowercased suffix including the dot
  (``.py``), or ``""`` when the name has none (dotfiles such as
  ``.gitignore`` therefore group under ``""``).
* Symlinks are never descended into as directories: a symlink to a
  file inside the root is inventoried under the link's own path and
  extension with the target's size; a symlink to a directory inside
  the root is listed in ``symlinks`` and not followed (its target's
  files are counted once, under their real paths).

Findings (closed set ``CODES``; any finding makes the exit code 1
while the partial inventory is still emitted as JSON):

``unreadable_dir`` / ``unreadable_file``
    ``scandir``/``stat`` raised ``OSError`` for the path.
``symlink_escaping_root``
    The symlink resolves outside the resolved root.
``symlink_loop``
    The symlink cannot be resolved (ELOOP) or is a symlink to a
    directory that is the root or an ancestor of the link's parent
    directory, so following it would cycle.
``broken_symlink``
    The symlink target does not exist.
``unsupported_file_type``
    Neither a regular file nor a directory (fifo, socket, device).

Exit codes: 0 = inventory emitted with no findings, 1 = findings
listed, 2 = usage error (missing/invalid ``--root``; error JSON on
stderr).  ``--self-test`` builds tempfile fixtures and exits 0 iff
every expectation holds.  Read-only: writes nothing, no network.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

CODES = (
    "broken_symlink",
    "symlink_escaping_root",
    "symlink_loop",
    "unreadable_dir",
    "unreadable_file",
    "unsupported_file_type",
)


def _issue(code: str, path: str, detail: str) -> dict[str, Any]:
    return {"code": code, "path": path, "detail": detail}


def _within(path: Path, base: Path) -> bool:
    try:
        path.relative_to(base)
    except ValueError:
        return False
    return True


def _ext(name: str) -> str:
    suffix = Path(name).suffix
    return suffix.lower() if suffix else ""


def _entry_is_dir(entry: os.DirEntry[str], follow_symlinks: bool) -> bool:
    try:
        return entry.is_dir(follow_symlinks=follow_symlinks)
    except OSError:
        return False


def _entry_is_file(entry: os.DirEntry[str], follow_symlinks: bool) -> bool:
    try:
        return entry.is_file(follow_symlinks=follow_symlinks)
    except OSError:
        return False


def inventory(root: Path) -> dict[str, Any]:
    """Inventory ``root``; assumes ``root`` is an existing directory."""
    root_resolved = Path(root).resolve()
    files: list[dict[str, Any]] = []
    submodules: list[str] = []
    symlinks: list[str] = []
    findings: list[dict[str, Any]] = []

    stack: list[tuple[Path, str]] = [(root_resolved, "")]
    while stack:
        dir_path, rel_dir = stack.pop()
        try:
            with os.scandir(dir_path) as iterator:
                entries = sorted(iterator, key=lambda e: e.name)
        except OSError as exc:
            findings.append(
                _issue("unreadable_dir", rel_dir or ".", str(exc))
            )
            continue

        subdirs: list[tuple[Path, str]] = []
        for entry in entries:
            rel = entry.name if not rel_dir else f"{rel_dir}/{entry.name}"

            if entry.name == ".git" and _entry_is_dir(entry, False):
                continue

            if entry.is_symlink():
                try:
                    resolved = Path(entry.path).resolve()
                except (OSError, RuntimeError) as exc:
                    findings.append(
                        _issue(
                            "symlink_loop", rel,
                            f"cannot resolve symlink: {exc}",
                        )
                    )
                    continue
                if not _within(resolved, root_resolved):
                    findings.append(
                        _issue(
                            "symlink_escaping_root", rel,
                            f"resolves to '{resolved.as_posix()}' "
                            "outside the root",
                        )
                    )
                    continue
                try:
                    target_is_dir = entry.is_dir(follow_symlinks=True)
                except OSError as exc:
                    findings.append(
                        _issue(
                            "symlink_loop", rel,
                            f"cannot resolve symlink: {exc}",
                        )
                    )
                    continue
                if target_is_dir:
                    if resolved == dir_path or resolved in dir_path.parents:
                        findings.append(
                            _issue(
                                "symlink_loop", rel,
                                "resolves to ancestor "
                                f"'{resolved.as_posix()}'",
                            )
                        )
                    else:
                        symlinks.append(rel)
                    continue
                try:
                    target_is_file = entry.is_file(follow_symlinks=True)
                except OSError as exc:
                    findings.append(
                        _issue(
                            "symlink_loop", rel,
                            f"cannot resolve symlink: {exc}",
                        )
                    )
                    continue
                if target_is_file:
                    try:
                        size = entry.stat(follow_symlinks=True).st_size
                    except OSError as exc:
                        findings.append(
                            _issue("unreadable_file", rel, str(exc))
                        )
                        continue
                    files.append(
                        {"bytes": size, "ext": _ext(entry.name), "path": rel}
                    )
                    continue
                findings.append(
                    _issue(
                        "broken_symlink", rel,
                        "symlink target does not exist",
                    )
                )
                continue

            if _entry_is_dir(entry, False):
                if (Path(entry.path) / ".git").is_file():
                    submodules.append(rel)
                else:
                    subdirs.append((Path(entry.path), rel))
                continue

            if _entry_is_file(entry, False):
                try:
                    size = entry.stat(follow_symlinks=False).st_size
                except OSError as exc:
                    findings.append(_issue("unreadable_file", rel, str(exc)))
                    continue
                files.append(
                    {"bytes": size, "ext": _ext(entry.name), "path": rel}
                )
                continue

            findings.append(
                _issue(
                    "unsupported_file_type", rel,
                    "not a regular file or directory",
                )
            )

        # LIFO stack: push reversed so dirs are visited in sorted order.
        stack.extend(reversed(subdirs))

    files.sort(key=lambda f: f["path"])
    findings.sort(key=lambda i: (i["code"], i["path"], i["detail"]))

    by_ext: dict[str, dict[str, Any]] = {}
    for record in files:
        slot = by_ext.setdefault(record["ext"], {"bytes": 0, "files": 0})
        slot["bytes"] += record["bytes"]
        slot["files"] += 1
    by_ext = {ext: by_ext[ext] for ext in sorted(by_ext)}

    return {
        "by_ext": by_ext,
        "files": files,
        "findings": findings,
        "submodules": sorted(submodules),
        "symlinks": sorted(symlinks),
        "totals": {
            "bytes": sum(f["bytes"] for f in files),
            "files": len(files),
        },
    }


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)

        # Clean tree: .git pruned, submodule (.git file) listed not
        # descended, symlink-to-dir listed not followed, symlink-to-file
        # inventoried under the link name.
        clean = tmp / "clean"
        _write(clean, "a.py", "aa\n")
        _write(clean, "b.md", "b\n")
        _write(clean, ".gitignore", "x\n")
        _write(clean, "sub/c.PY", "cccc")
        _write(clean, "real/d.txt", "dd\n")
        _write(clean, ".git/config", "g\n")
        _write(clean, "submod/.git", "gitdir: ../.git/modules/submod\n")
        _write(clean, "submod/inner.py", "inner\n")
        try:
            (clean / "linkdir").symlink_to("real")
            (clean / "linkfile.py").symlink_to("a.py")
        except OSError as exc:
            expect(False, f"clean: symlink fixtures creatable ({exc})")
        result = inventory(clean)
        expect(result["findings"] == [], "clean: no findings")
        expect(
            result["files"] == [
                {"bytes": 2, "ext": "", "path": ".gitignore"},
                {"bytes": 3, "ext": ".py", "path": "a.py"},
                {"bytes": 2, "ext": ".md", "path": "b.md"},
                {"bytes": 3, "ext": ".py", "path": "linkfile.py"},
                {"bytes": 3, "ext": ".txt", "path": "real/d.txt"},
                {"bytes": 4, "ext": ".py", "path": "sub/c.PY"},
            ],
            "clean: exact sorted files",
        )
        expect(
            result["by_ext"] == {
                "": {"bytes": 2, "files": 1},
                ".md": {"bytes": 2, "files": 1},
                ".py": {"bytes": 10, "files": 3},
                ".txt": {"bytes": 3, "files": 1},
            },
            "clean: exact by_ext",
        )
        expect(
            result["totals"] == {"bytes": 17, "files": 6},
            "clean: exact totals",
        )
        expect(
            result["submodules"] == ["submod"],
            "clean: submodule listed, not descended",
        )
        expect(
            result["symlinks"] == ["linkdir"],
            "clean: internal symlink-to-dir listed, not followed",
        )
        expect(
            inventory(clean) == result, "clean: deterministic on re-run"
        )

        # Escaping symlinks: file and dir links resolving outside root.
        outside = tmp / "outside.txt"
        outside.write_text("out\n", encoding="utf-8")
        outside_dir = tmp / "outside-dir"
        _write(outside_dir, "secret.txt", "s\n")
        esc = tmp / "escaping"
        _write(esc, "ok.txt", "ok\n")
        try:
            (esc / "esc-file.txt").symlink_to(outside)
            (esc / "esc-dir").symlink_to(outside_dir, target_is_directory=True)
        except OSError as exc:
            expect(False, f"escaping: symlink fixtures creatable ({exc})")
        esc_result = inventory(esc)
        expect(
            [f["code"] for f in esc_result["findings"]]
            == ["symlink_escaping_root", "symlink_escaping_root"],
            "escaping: both links flagged",
        )
        expect(
            [f["path"] for f in esc_result["files"]] == ["ok.txt"],
            "escaping: escaping links excluded from files",
        )

        # Loop and broken symlinks.
        loop = tmp / "loop"
        _write(loop, "ok.txt", "ok\n")
        try:
            (loop / "up").symlink_to(".", target_is_directory=True)
            (loop / "broken").symlink_to("nope.txt")
            (loop / "self").symlink_to("self")
        except OSError as exc:
            expect(False, f"loop: symlink fixtures creatable ({exc})")
        loop_result = inventory(loop)
        loop_codes = {f["code"] for f in loop_result["findings"]}
        expect("symlink_loop" in loop_codes, "loop: ancestor link flagged")
        expect(
            "broken_symlink" in loop_codes, "loop: broken link flagged"
        )
        self_findings = [
            f for f in loop_result["findings"] if f["path"] == "self"
        ]
        expect(
            len(self_findings) == 1
            and self_findings[0]["code"] in {
                "symlink_loop", "broken_symlink",
            },
            "loop: self-referential link flagged exactly once",
        )

        # CLI exits: clean 0, findings 1, usage 2.
        ok_proc = subprocess.run(
            [sys.executable, str(script), "--root", str(clean)],
            capture_output=True, text=True, check=False,
        )
        expect(ok_proc.returncode == 0, "cli-clean: exits 0")
        try:
            payload = json.loads(ok_proc.stdout)
            expect(
                payload["totals"] == {"bytes": 17, "files": 6}
                and payload["findings"] == [],
                "cli-clean: JSON shape",
            )
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-clean: JSON shape")

        dirty_proc = subprocess.run(
            [sys.executable, str(script), "--root", str(esc)],
            capture_output=True, text=True, check=False,
        )
        expect(dirty_proc.returncode == 1, "cli-escaping: exits 1")
        try:
            payload = json.loads(dirty_proc.stdout)
            expect(
                payload["findings"][0]["code"] == "symlink_escaping_root",
                "cli-escaping: JSON findings on stdout",
            )
        except (ValueError, KeyError, TypeError, IndexError):
            expect(False, "cli-escaping: JSON findings on stdout")

        loop_proc = subprocess.run(
            [sys.executable, str(script), "--root", str(loop)],
            capture_output=True, text=True, check=False,
        )
        expect(loop_proc.returncode == 1, "cli-loop: exits 1, no crash")
        try:
            payload = json.loads(loop_proc.stdout)
            expect(
                [f["path"] for f in payload["findings"]
                 if f["path"] == "self"] != [],
                "cli-loop: self-referential finding on stdout",
            )
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-loop: self-referential finding on stdout")

        for label, argv in (
            ("cli-no-root-arg", []),
            ("cli-missing-root", ["--root", str(tmp / "no-such-dir")]),
        ):
            proc = subprocess.run(
                [sys.executable, str(script), *argv],
                capture_output=True, text=True, check=False,
            )
            expect(
                proc.returncode == 2 and proc.stdout == "",
                f"{label}: exits 2, error on stderr only",
            )

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only codebase inventory for a directory tree; "
        "prints sorted JSON {files, by_ext, totals, submodules, "
        "symlinks, findings} to stdout. Output is always JSON.",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog="Non-interactive by default and read-only: the walk writes "
        "nothing, follows no symlinked directories, and is idempotent. "
        "Exit codes: 0 = inventory emitted, no findings, "
        "1 = findings listed (unreadable path, escaping/looping/broken "
        "symlink), 2 = usage error. --self-test exits 0 on pass, "
        "1 on failure.\n"
        "Examples:\n"
        "  codebase_inventory.py --root .\n"
        "  codebase_inventory.py --root /path/to/repo",
    )
    parser.add_argument(
        "--root", default=None, metavar="DIR",
        help="directory tree to inventory (required)",
    )
    parser.add_argument(
        "--self-test", action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    if not args.root:
        parser.error("--root is required")
    root = Path(args.root)
    if not root.is_dir():
        print(
            json.dumps(
                {"error": f"root '{args.root}' does not exist or is "
                          "not a directory"}
            ),
            file=sys.stderr,
        )
        return 2

    result = inventory(root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
