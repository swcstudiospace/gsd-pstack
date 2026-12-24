"""Stdlib unittest suite for omp-plugin/scripts/codebase_inventory.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
no network, no writes outside temp dirs. Symlink fixtures are created
deterministically with Path.symlink_to (skipped only if the host
refuses symlink creation outright).
Run: python3 -m unittest tests.test_codebase_inventory
  or: python3 -m unittest discover -s tests -p 'test_codebase_inventory.py'
"""

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "codebase_inventory.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "codebase_inventory_under_test", SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


codebase_inventory = _load()


class InventoryCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "repo"

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def link(self, target: str | Path, rel: str, is_dir: bool=False) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.symlink_to(target, target_is_directory=is_dir)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"host refuses symlink creation: {exc}")
        return path

    def inventory(self) -> dict[str, Any]:
        result: dict[str, Any] = codebase_inventory.inventory(self.root)
        return result

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )


class TestCleanTree(InventoryCase):
    def write_clean_tree(self) -> None:
        self.write("a.py", "aa\n")
        self.write("b.md", "b\n")
        self.write(".gitignore", "x\n")
        self.write("sub/c.PY", "cccc")
        self.write("sub/deep/d.txt", "dd\n")
        self.write(".git/config", "g\n")

    def test_exact_files_by_ext_and_totals(self) -> None:
        self.write_clean_tree()
        result = self.inventory()
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["submodules"], [])
        self.assertEqual(result["symlinks"], [])
        self.assertEqual(
            result["files"],
            [
                {"bytes": 2, "ext": "", "path": ".gitignore"},
                {"bytes": 3, "ext": ".py", "path": "a.py"},
                {"bytes": 2, "ext": ".md", "path": "b.md"},
                {"bytes": 4, "ext": ".py", "path": "sub/c.PY"},
                {"bytes": 3, "ext": ".txt", "path": "sub/deep/d.txt"},
            ],
        )
        self.assertEqual(
            result["by_ext"],
            {
                "": {"bytes": 2, "files": 1},
                ".md": {"bytes": 2, "files": 1},
                ".py": {"bytes": 7, "files": 2},
                ".txt": {"bytes": 3, "files": 1},
            },
        )
        self.assertEqual(result["totals"], {"bytes": 14, "files": 5})

    def test_git_dir_excluded_at_any_depth(self) -> None:
        self.write_clean_tree()
        self.write("sub/.git/objects/packfile", "pack\n")
        result = self.inventory()
        paths = [f["path"] for f in result["files"]]
        self.assertFalse(
            any(".git" in Path(path).parts for path in paths), paths
        )
        self.assertEqual(result["totals"]["files"], 5)

    def test_paths_sorted_and_deterministic(self) -> None:
        self.write_clean_tree()
        first = self.inventory()
        second = self.inventory()
        self.assertEqual(first, second)
        paths = [f["path"] for f in first["files"]]
        self.assertEqual(paths, sorted(paths))

    def test_empty_tree_inventories_to_zero(self) -> None:
        self.root.mkdir(parents=True)
        result = self.inventory()
        self.assertEqual(result["files"], [])
        self.assertEqual(result["by_ext"], {})
        self.assertEqual(result["totals"], {"bytes": 0, "files": 0})
        self.assertEqual(result["findings"], [])


class TestSubmodule(InventoryCase):
    def test_git_file_dir_listed_not_descended(self) -> None:
        self.write("top.py", "t\n")
        self.write("submod/.git", "gitdir: ../.git/modules/submod\n")
        self.write("submod/inner.py", "inner\n")
        self.write("pkg/sub/.git", "gitdir: ../../.git/modules/sub\n")
        self.write("pkg/sub/deep.py", "deep\n")
        result = self.inventory()
        self.assertEqual(result["submodules"], ["pkg/sub", "submod"])
        self.assertEqual(
            [f["path"] for f in result["files"]], ["top.py"]
        )
        self.assertEqual(result["totals"], {"bytes": 2, "files": 1})
        self.assertEqual(result["findings"], [])

    def test_nested_repo_with_git_dir_is_descended(self) -> None:
        # A directory holding a .git *directory* is an independent
        # checkout, not a submodule: descend, but prune its .git dir.
        self.write("nested/code.py", "c\n")
        self.write("nested/.git/config", "g\n")
        result = self.inventory()
        self.assertEqual(result["submodules"], [])
        self.assertEqual(
            [f["path"] for f in result["files"]], ["nested/code.py"]
        )
        self.assertEqual(result["findings"], [])


class TestSymlinks(InventoryCase):
    def test_symlink_to_dir_inside_listed_not_followed(self) -> None:
        self.write("real/d.txt", "dd\n")
        self.link("real", "linkdir", is_dir=True)
        result = self.inventory()
        self.assertEqual(result["symlinks"], ["linkdir"])
        self.assertEqual(result["findings"], [])
        self.assertEqual(
            [f["path"] for f in result["files"]], ["real/d.txt"]
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_symlink_to_file_inside_counted_under_link_name(self) -> None:
        self.write("a.py", "aa\n")
        self.link("a.py", "link.py")
        result = self.inventory()
        self.assertEqual(result["findings"], [])
        self.assertEqual(
            result["files"],
            [
                {"bytes": 3, "ext": ".py", "path": "a.py"},
                {"bytes": 3, "ext": ".py", "path": "link.py"},
            ],
        )

    def test_symlink_escaping_root_file_and_dir(self) -> None:
        outside = self.tmp / "outside.txt"
        outside.write_text("out\n", encoding="utf-8")
        outside_dir = self.tmp / "outside-dir"
        outside_dir.mkdir()
        (outside_dir / "secret.txt").write_text("s\n", encoding="utf-8")
        self.write("ok.txt", "ok\n")
        self.link(outside, "esc-file.txt")
        self.link(outside_dir, "esc-dir", is_dir=True)
        result = self.inventory()
        self.assertEqual(
            [(f["code"], f["path"]) for f in result["findings"]],
            [
                ("symlink_escaping_root", "esc-dir"),
                ("symlink_escaping_root", "esc-file.txt"),
            ],
        )
        self.assertEqual(
            [f["path"] for f in result["files"]], ["ok.txt"]
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(
            payload["findings"][0]["code"], "symlink_escaping_root"
        )

    def test_symlink_loop_to_ancestor(self) -> None:
        self.write("ok.txt", "ok\n")
        self.link(".", "up", is_dir=True)
        result = self.inventory()
        self.assertEqual(
            [(f["code"], f["path"]) for f in result["findings"]],
            [("symlink_loop", "up")],
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)

    def test_self_referential_symlink_is_a_finding(self) -> None:
        self.write("ok.txt", "ok\n")
        self.link("self", "self")
        result = self.inventory()
        self.assertEqual(len(result["findings"]), 1)
        # Resolution of a self-loop may raise (ELOOP) or degrade to an
        # unresolvable path depending on the Python version; both are
        # findings, never a silent pass or a crash.
        self.assertIn(
            result["findings"][0]["code"],
            {"symlink_loop", "broken_symlink"},
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)

    def test_broken_symlink(self) -> None:
        self.write("ok.txt", "ok\n")
        self.link("nope.txt", "broken")
        result = self.inventory()
        self.assertEqual(
            [(f["code"], f["path"]) for f in result["findings"]],
            [("broken_symlink", "broken")],
        )
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)


class TestUnreadableDir(InventoryCase):
    # chmod 000 is ineffective as root, so patch os.scandir to raise
    # PermissionError for the locked dir -- the same OSError the real
    # filesystem would raise, reliable under any euid (mirrors the
    # planning_health unreadable-dir tests).

    def _flaky_scandir(self) -> Callable[..., Iterator[os.DirEntry[str]]]:
        real_scandir = os.scandir

        def flaky(path: str=".") -> Iterator[os.DirEntry[str]]:
            if Path(path).name == "locked":
                raise PermissionError(
                    13, "Permission denied", str(path)
                )
            return real_scandir(path)

        return flaky

    def test_unreadable_dir_reports_finding_and_exits_1(self) -> None:
        self.write("ok.txt", "ok\n")
        self.write("locked/secret.txt", "s\n")
        flaky = self._flaky_scandir()
        with mock.patch.object(os, "scandir", flaky):
            result = self.inventory()
        self.assertEqual(
            [(f["code"], f["path"]) for f in result["findings"]],
            [("unreadable_dir", "locked")],
        )
        self.assertEqual(
            [f["path"] for f in result["files"]], ["ok.txt"]
        )

        buf = io.StringIO()
        with mock.patch.object(os, "scandir", flaky):
            with contextlib.redirect_stdout(buf):
                rc = codebase_inventory.main(["--root", str(self.root)])
        self.assertEqual(rc, 1)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["findings"][0]["code"], "unreadable_dir")


class TestCli(InventoryCase):
    def test_clean_tree_exits_0_with_exact_totals(self) -> None:
        self.write("a.py", "aa\n")
        self.write("b.md", "b\n")
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["totals"], {"bytes": 5, "files": 2})
        self.assertEqual(payload["findings"], [])

    def test_stdout_byte_identical_on_rerun(self) -> None:
        self.write("a.py", "aa\n")
        self.write("sub/b.py", "bb\n")
        first = self.run_cli("--root", str(self.root))
        second = self.run_cli("--root", str(self.root))
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout)

    def test_missing_root_argument_exits_2(self) -> None:
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_nonexistent_root_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.tmp / "no-such-dir"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("does not exist", proc.stderr)

    def test_root_that_is_a_file_exits_2(self) -> None:
        file_path = self.write("plain.txt", "x\n")
        proc = self.run_cli("--root", str(file_path))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_unknown_flag_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.root), "--bogus")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_help_exits_0(self) -> None:
        proc = self.run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--root", proc.stdout)

    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
