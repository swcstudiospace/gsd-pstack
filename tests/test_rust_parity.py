"""Differential tests: each subcommand that only Rust has ported, against the Python script it replaces.

Run with the built binary:
    GSD_RUST=rust/target/release/gsd python3 -m unittest tests.test_rust_parity

`gsd` behaves as Python 3.11 and 3.12 do, which is what CI runs these on. The cases where newer versions
differ (a loop of links, a suffix after several dots, a folder that can't be looked into) are skipped there.
"""

import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"
OLDER_PYTHON = sys.version_info < (3, 13)


@unittest.skipUnless(os.environ.get("GSD_RUST"), "GSD_RUST is not set")
class CodebaseInventoryParity(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "root"
        self.root.mkdir()

    def write(self, rel: str, data: bytes = b"data\n", root: Path | None = None) -> None:
        path = (root or self.root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def link(self, rel: str, target: str | Path) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)

    def shut(self, path: Path, mode: int = 0) -> None:
        path.chmod(mode)
        self.addCleanup(path.chmod, 0o700)

    def run_both(self, *args: str) -> tuple[subprocess.CompletedProcess[bytes], subprocess.CompletedProcess[bytes]]:
        commands = (
            [sys.executable, str(SCRIPTS / "codebase_inventory.py")],
            [str(Path(os.environ["GSD_RUST"]).resolve()), "codebase-inventory"],
        )
        python, ported = (subprocess.run([*c, *args], cwd=self.base, capture_output=True) for c in commands)
        return python, ported

    def assert_same(self, *args: str) -> bytes:
        python, ported = self.run_both(*args)
        self.assertEqual(ported.returncode, python.returncode, (args, ported.stderr, python.stderr))
        self.assertEqual(ported.stdout, python.stdout, args)
        return ported.stdout

    def inventory(self) -> bytes:
        return self.assert_same("--root", str(self.root))

    def test_files_extensions_checkouts_and_git_folders(self) -> None:
        for rel in ("a.py", "B.PY", "c.tar.GZ", ".gitignore", "plain", "sub/deep/d.Md", "sub/.git/config"):
            self.write(rel)
        for rel in ("a-b", "a/b", "a.d/e", "sizes/empty"):
            self.write(rel, b"")
        self.write(".git/config")
        self.write("module/.git", b"gitdir: elsewhere\n")
        self.write("module/inside.py")
        self.write("linked-git-folder/keep")
        (self.root / "linked-git-folder" / ".git").mkdir()
        (self.root / "empty-folder").mkdir()
        self.inventory()

    def test_a_git_file_at_the_root_is_a_file(self) -> None:
        self.write(".git", b"gitdir: x\n")
        self.assertIn(b'".git"', self.inventory())

    def test_an_empty_tree(self) -> None:
        self.inventory()

    def test_names_that_need_escaping(self) -> None:
        for name in ("café.TXT", "emoji-\U0001f600.\U0001f600", "quote\"'.q", "back\\slash", "new\nline", "a.\u0130"):
            self.write(name)
        for raw in (b"\xff.\xfe", b"a.B\xc0", b"\xe2\x82A"):
            self.write(os.fsdecode(raw))
        self.inventory()

    def test_links_inside_the_root(self) -> None:
        self.write("real/file.txt")
        self.link("to-file.md", "real/file.txt")
        self.link("to-folder", "real")
        self.link("real/sibling", "../real")
        self.assertIn(b"resolves to ancestor", self.inventory())

    def test_links_that_are_findings(self) -> None:
        self.write("outside/secret", root=self.base)
        self.write("real/file")
        self.link("escape-file", self.base / "outside" / "secret")
        self.link("escape-folder", "../outside")
        self.link("escape-missing", self.base / "nowhere")
        self.link("up", ".")
        self.link("real/top", "..")
        self.link("broken", "gone")
        self.link("through-a-file", "real/file/below")
        self.link("long", "x" * 300)
        self.link("quote'd", "../it's outside")
        self.assertIn(b"broken_symlink", self.inventory())

    @unittest.skipUnless(OLDER_PYTHON, "Python 3.13 reports a loop differently")
    def test_loops_of_links(self) -> None:
        self.link("self", "self")
        self.link("one", "two")
        self.link("two", "one")
        self.link("below", "self/x")
        self.link("with'quote", "with'quote")
        # Python stops at the first loop it meets and keeps the rest of the target by name.
        self.link("outer", "self/../one/x")
        self.link("folder/deep", "../self/y/..")
        self.assertIn(b"Symlink loop from", self.inventory())

    @unittest.skipUnless(OLDER_PYTHON, "Python 3.14 reads a different suffix")
    def test_suffixes_after_several_dots(self) -> None:
        for name in ("..a", "...", "x.", "a..", ".a.b"):
            self.write(name)
        self.inventory()

    def test_neither_a_file_nor_a_folder(self) -> None:
        os.mkfifo(self.root / "pipe")
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(self.root / "sock"))
            self.link("to-pipe", "pipe")
            self.assertIn(b"unsupported_file_type", self.inventory())

    @unittest.skipIf(os.geteuid() == 0, "root can read anything")
    def test_a_root_that_cant_be_listed(self) -> None:
        self.write("x")
        self.shut(self.root)
        self.assertIn(b"unreadable_dir", self.inventory())

    @unittest.skipIf(os.geteuid() == 0, "root can read anything")
    def test_a_root_whose_entries_cant_be_looked_at(self) -> None:
        # Readable but not searchable: the entries are listed and their sizes can't be read.
        self.write("only")
        self.shut(self.root, 0o400)
        python, ported = self.run_both("--root", str(self.root))
        self.assertEqual((ported.returncode, ported.stdout), (python.returncode, python.stdout))

    @unittest.skipIf(os.geteuid() == 0, "root can read anything")
    @unittest.skipUnless(OLDER_PYTHON, "Python 3.14 reports a folder it can't look into")
    def test_a_folder_that_cant_be_looked_into_fails(self) -> None:
        # The script stops on the `.git` check below such a folder, and prints nothing.
        self.write("shut/x")
        self.write("open/y")
        self.shut(self.root / "shut")
        self.assertEqual(self.inventory(), b"")

    @unittest.skipIf(os.geteuid() == 0, "root can read anything")
    def test_a_link_into_a_folder_that_cant_be_looked_into(self) -> None:
        self.write("shut/x", root=self.base)
        self.link("into-shut", "../shut/x")
        self.link("back", "../root/hidden")
        self.shut(self.base / "shut")
        self.inventory()

    def test_roots(self) -> None:
        self.write("a")
        (self.base / "alias").symlink_to("root")
        for root in ("root", "root/", "alias", "root/../alias", str(self.root)):
            with self.subTest(root=root):
                self.assert_same("--root", root)
                self.assert_same(f"--root={root}")
        self.assert_same("--root", "gone", "--root", "root")

    def test_usage_errors(self) -> None:
        self.write("a")
        for args in (
            (),
            ("--root",),
            ("--root", ""),
            ("--root="),
            ("--root", "gone"),
            ("--root", "root/a"),
            ("--root", "root/a/"),
            ("--root", "-x"),
            ("--root", "--self-test"),
            ("--roo", "root"),
            ("root",),
            ("--root", "root", "extra"),
            ("--self-test=1",),
        ):
            args = (args,) if isinstance(args, str) else args
            with self.subTest(args=args):
                self.assert_same(*args)

    def test_help_exits_zero(self) -> None:
        for args in (("-h",), ("--help",), ("--root", "gone", "-h")):
            with self.subTest(args=args):
                python, ported = self.run_both(*args)
                self.assertEqual((python.returncode, ported.returncode), (0, 0))

    def test_this_repository(self) -> None:
        self.assert_same("--root", str(REPO_ROOT / "omp-plugin"))


if __name__ == "__main__":
    unittest.main()
