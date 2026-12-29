"""Differential tests: each subcommand ported to Rattle or Rust against the Python script it replaces.

Run with a built binary, from Rust (`rust/target/release/gsd`) or from Rattle:
    GSD_TOOLS=rattle/bazel-bin/gsd/gsd python3 -m unittest tests.test_rattle_parity
On a processor without AVX2, point GSD_TOOLS at a wrapper that runs it under `qemu-x86_64 -cpu max`.
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"


@unittest.skipUnless(os.environ.get("GSD_TOOLS"), "GSD_TOOLS is not set")
class HarnessDriftParity(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.source = self.base / "source"
        self.mirror = self.base / "mirror"

    def write(self, root: Path, rel: str, data: bytes = b"same\n") -> None:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def assert_same(self, *args: str, cwd: Path | None = None) -> bytes:
        where = cwd or self.base
        python = subprocess.run(
            [sys.executable, str(SCRIPTS / "harness_drift.py"), *args], cwd=where, capture_output=True
        )
        ported = subprocess.run(
            [str(Path(os.environ["GSD_TOOLS"]).resolve()), "harness-drift", *args], cwd=where, capture_output=True
        )
        self.assertEqual(ported.returncode, python.returncode, (args, ported.stderr, python.stderr))
        self.assertEqual(ported.stdout, python.stdout, args)
        return ported.stdout

    def roots(self) -> tuple[str, str, str, str]:
        return ("--source-root", str(self.source), "--mirror-root", str(self.mirror))

    def test_every_bucket_and_nesting(self) -> None:
        self.write(self.source, "skills/changed/SKILL.md", b"a\n")
        self.write(self.mirror, "skills/changed/SKILL.md", b"b\n")
        self.write(self.source, "skills/same/SKILL.md")
        self.write(self.mirror, "skills/same/SKILL.md")
        self.write(self.source, "skills/a/b/c/SKILL.md")
        self.write(self.mirror, "skills/only-mirror/SKILL.md")
        self.write(self.source, "skills/ignored/README.md")
        self.write(self.source, "agents/.hidden")
        self.write(self.source, "agents/nested/helper.md")
        self.write(self.mirror, "agents/nested/helper.md", b"different")
        # "a-b" sorts before "a/b", which a walk in directory order would not give.
        self.write(self.source, "agents/a-b")
        self.write(self.source, "agents/a/b")
        self.assert_same(*self.roots())

    def test_digests_at_block_boundaries(self) -> None:
        for size in (0, 1, 55, 56, 63, 64, 65, 119, 120, 128, 65535, 65536, 65537, 200_000):
            body = bytes(index % 251 for index in range(size))
            self.write(self.source, f"agents/size-{size}", body)
            self.write(self.mirror, f"agents/size-{size}", body + b"!")
        self.assert_same(*self.roots())

    def test_names_that_need_escaping(self) -> None:
        for name in ("café", "emoji-\U0001f600", 'quote"d', "back\\slash", "tab\tbed", "new\nline", "del\x7f"):
            self.write(self.source, f"agents/{name}")
        # Bytes that are not UTF-8: Python writes each as a lone surrogate and sorts by it.
        for raw in (b"\xff", b"\xc0\xaf", b"\xe2\x82A", b"\xed\xa0\x80"):
            self.write(self.source, os.fsdecode(b"agents/raw-" + raw))
        self.assert_same(*self.roots())

    def test_symbolic_links_and_odd_entries(self) -> None:
        self.write(self.base, "outside/deep/SKILL.md")
        self.write(self.source, "skills/real/SKILL.md")
        self.write(self.source, "agents/real")
        (self.source / "skills" / "linked-dir").symlink_to(self.base / "outside")
        (self.source / "agents" / "linked-file").symlink_to(self.source / "agents" / "real")
        (self.source / "agents" / "dangling").symlink_to(self.base / "nowhere")
        (self.source / "skills" / "folder" / "SKILL.md").mkdir(parents=True)
        self.write(self.source, "skills/folder/SKILL.md/SKILL.md")
        self.assert_same(*self.roots())

    def test_links_that_lead_outside_the_root_are_followed(self) -> None:
        # harness_drift.py reads through them, so a port that didn't would report another inventory.
        self.write(self.base, "outside/secret")
        self.write(self.base, "shared/x/SKILL.md")
        (self.source / "agents").mkdir(parents=True)
        (self.source / "agents" / "linked").symlink_to(self.base / "outside" / "secret")
        (self.source / "skills").symlink_to(self.base / "shared")
        self.assertIn(b'"source": 2', self.assert_same(*self.roots()))

    def test_roots(self) -> None:
        self.write(self.source, "skills/x/SKILL.md")
        self.write(self.source, "agents/y")
        missing = str(self.base / "gone")
        self.assert_same("--source", str(self.source / "skills"), "--mirror", str(self.source / "agents"))
        self.assert_same(f"--source-root={self.source}", f"--mirror-root={missing}", "--json")
        self.assert_same("--source-root", "source", "--mirror-root", "gone")
        self.assert_same("--repo", missing)
        self.assert_same()
        self.write(self.base, "repo/plugins/pstack/skills/x/SKILL.md")
        self.write(self.base, "repo/plugins/harness/pstack/claude-code/agents/z")
        self.assert_same("--repo", "repo")
        self.assert_same(cwd=self.base / "repo")

    def test_this_repository(self) -> None:
        self.assert_same("--repo", str(REPO_ROOT))

    def test_empty_values_and_paths_through_missing_folders(self) -> None:
        self.write(self.source, "agents/y")
        self.assert_same("--repo=")
        self.assert_same("--repo", "", "--source-root", "", "--mirror-root=")
        self.assert_same("--source-root", "missing/../source", "--mirror-root", "source/./agents/..")
        self.assert_same("--source-root", "source/agents/", "--mirror-root", "//" + str(self.source))

    def test_root_through_a_dangling_link(self) -> None:
        self.write(self.source, "agents/y")
        (self.base / "link").symlink_to("gone/../source")
        (self.base / "chain").symlink_to("link")
        self.assert_same("--source-root", "link", "--mirror-root", "chain")
        # `..` after a link to something missing pops from where the link leads, not from the link.
        (self.base / "far").symlink_to("gone/inner")
        self.write(self.source, "skills/x/SKILL.md")
        for root in ("far/../../source", "chain/../source", "far/../../link"):
            with self.subTest(root=root):
                self.assertIn(b'"source": 2', self.assert_same("--source-root", root, "--mirror-root", "mirror"))

    @unittest.skipIf(os.geteuid() == 0, "root can read any file")
    def test_unreadable_file_fails_without_control_bytes(self) -> None:
        self.write(self.source, "agents/a\x1bb")
        self.write(self.mirror, "agents/a\x1bb")
        (self.source / "agents" / "a\x1bb").chmod(0)
        ported = subprocess.run(
            [str(Path(os.environ["GSD_TOOLS"]).resolve()), "harness-drift", *self.roots()], capture_output=True
        )
        python = subprocess.run([sys.executable, str(SCRIPTS / "harness_drift.py"), *self.roots()], capture_output=True)
        self.assertEqual((ported.returncode, python.returncode), (1, 1))
        self.assertEqual(ported.stdout, b"")
        self.assertNotIn(b"\x1b", ported.stderr)

    def test_help_wins_over_a_later_word(self) -> None:
        for args in (("-h", "x"), ("-h", "--nope")):
            with self.subTest(args=args):
                ported = subprocess.run(
                    [str(Path(os.environ["GSD_TOOLS"]).resolve()), "harness-drift", *args],
                    cwd=self.base,
                    capture_output=True,
                )
                python = subprocess.run(
                    [sys.executable, str(SCRIPTS / "harness_drift.py"), *args], cwd=self.base, capture_output=True
                )
                self.assertEqual((ported.returncode, python.returncode), (0, 0))

    @unittest.skipIf(os.geteuid() == 0, "root can read any folder")
    def test_unreadable_folders_are_passed_over_as_rglob_does(self) -> None:
        self.write(self.source, "agents/open/a")
        self.write(self.source, "agents/shut/b")
        self.write(self.source, "skills/shut/SKILL.md")
        shut = [self.source / "agents" / "shut", self.source / "skills" / "shut"]
        for folder in shut:
            folder.chmod(0)
            self.addCleanup(folder.chmod, 0o700)
        self.assertIn(b'"source": 1', self.assert_same(*self.roots()))

    def test_usage_errors(self) -> None:
        for args in (
            ("--nope",),
            ("extra",),
            ("--repo",),
            ("--repo", "--json"),
            ("--repo", "-x"),
            ("--sour", "x"),
            ("--json=1",),
            ("--json=1", "-h"),
            ("-h=1",),
            ("-h=foo",),
            ("-h=",),
            ("--help=1",),
            ("--",),
            ("--", "x"),
            ("--", "-h"),
            ("--repo", "--"),
            ("--repo", "-h x"),
            ("--repo", "-h=a b"),
            ("--repo", "--json=a b"),
            ("--repo", "--self-test=a b"),
            ("a\x1b[31m",),
        ):
            with self.subTest(args=args):
                self.assert_same(*args)

    def test_arguments_that_argparse_accepts(self) -> None:
        self.assert_same("--repo", "-5")
        self.assert_same("--repo", "-.5")
        self.assert_same("--repo", "-a b")
        self.assert_same("--repo", "--a b")
        self.assert_same("--repo", "--json x")
        self.assert_same("--repo", ".")
        self.assert_same("--repo", "-")

    def test_help_exits_zero(self) -> None:
        # The wording differs; only the exit code has to match.
        for args in (("-h",), ("--help",), ("-hx",), ("--nope", "-h")):
            with self.subTest(args=args):
                where = self.base
                ported = subprocess.run(
                    [str(Path(os.environ["GSD_TOOLS"]).resolve()), "harness-drift", *args],
                    cwd=where,
                    capture_output=True,
                )
                python = subprocess.run(
                    [sys.executable, str(SCRIPTS / "harness_drift.py"), *args], cwd=where, capture_output=True
                )
                self.assertEqual((ported.returncode, python.returncode), (0, 0))


if __name__ == "__main__":
    unittest.main()
