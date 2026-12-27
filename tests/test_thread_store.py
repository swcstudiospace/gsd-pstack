"""Stdlib unittest suite for omp-plugin/scripts/thread_store.py.

Mirrors tests/test_planning_health.py style: subprocess
([sys.executable, script, ...]) over tempfile trees, pinning exact
exit codes (0 clean / 1 findings / 2 usage) and key JSON fields.
Deterministic and isolated -- no network, no repo-state mutation.
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "thread_store.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("thread_store_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import thread_store
else:
    thread_store = _load()


def _record(
    slug: str, title: str = "A title", status: str = "open", updated: str = "2026-04-09", body: str = "Notes.\n"
) -> str:
    return (
        f"---\nslug: {slug}\ntitle: {title}\nstatus: {status}\n"
        f"created: 2026-04-08\nupdated: {updated}\n---\n\n# Thread: {title}\n\n{body}"
    )


class ThreadStoreCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = self.tmp / "repo"
        (self.repo / ".planning" / "threads").mkdir(parents=True)

    def write(self, name: str, text: str) -> Path:
        path = self.repo / ".planning" / "threads" / name
        path.write_text(text, encoding="utf-8")
        return path

    def cli(self, *args: str) -> "subprocess.CompletedProcess[str]":
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def scan_cli(self, *extra: str) -> "tuple[subprocess.CompletedProcess[str], dict[str, Any]]":
        proc = self.cli("--root", str(self.repo), *extra)
        payload = json.loads(proc.stdout) if proc.stdout else {}
        return proc, payload

    def assertPathsExist(self, result: dict[str, Any]) -> None:
        for finding in result["findings"]:
            self.assertTrue((self.repo / finding["path"]).exists(), finding)


class TestCleanTree(ThreadStoreCase):
    def test_clean_tree_counts_and_sorted_threads(self) -> None:
        self.write("auth-decision.md", _record("auth-decision", "OAuth vs Session tokens", "open"))
        self.write("db-schema-v2.md", _record("db-schema-v2", "Connection pool sizing", "in_progress", "2026-04-07"))
        self.write(
            "frontend-build-tools.md", _record("frontend-build-tools", "Vite vs webpack", "resolved", "2026-04-01")
        )

        proc, payload = self.scan_cli()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(payload["findings"], [])
        self.assertEqual(payload["counts"], {"open": 2, "resolved": 1})
        self.assertEqual(
            payload["threads"],
            [
                {
                    "slug": "auth-decision",
                    "title": "OAuth vs Session tokens",
                    "status": "open",
                    "updated": "2026-04-09",
                },
                {
                    "slug": "db-schema-v2",
                    "title": "Connection pool sizing",
                    "status": "in_progress",
                    "updated": "2026-04-07",
                },
                {
                    "slug": "frontend-build-tools",
                    "title": "Vite vs webpack",
                    "status": "resolved",
                    "updated": "2026-04-01",
                },
            ],
        )

    def test_empty_threads_dir_is_clean(self) -> None:
        proc, payload = self.scan_cli()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(payload, {"threads": [], "counts": {"open": 0, "resolved": 0}, "findings": []})

    def test_non_markdown_files_ignored(self) -> None:
        self.write("notes.txt", "not a record\n")
        self.write("x.md", _record("x"))
        proc, payload = self.scan_cli()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual([t["slug"] for t in payload["threads"]], ["x"])

    def test_quoted_frontmatter_values_unquoted(self) -> None:
        self.write("x.md", "---\nslug: \"x\"\ntitle: 'Quoted'\nstatus: open\nupdated: 2026-01-01\n---\n")
        proc, payload = self.scan_cli()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(payload["threads"][0]["title"], "Quoted")
        self.assertEqual(payload["threads"][0]["slug"], "x")

    def test_deterministic_output(self) -> None:
        self.write("b.md", _record("b", status="resolved"))
        self.write("a.md", _record("a"))
        first = self.cli("--root", str(self.repo))
        second = self.cli("--root", str(self.repo))
        self.assertEqual(first.stdout, second.stdout)
        self.assertEqual(first.returncode, 0)

    def test_missing_title_and_updated_default_empty(self) -> None:
        self.write("x.md", "---\nslug: x\nstatus: open\n---\nbody\n")
        proc, payload = self.scan_cli()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(payload["threads"], [{"slug": "x", "title": "", "status": "open", "updated": ""}])


class TestBrokenRecords(ThreadStoreCase):
    def run_broken(self, name: str, text: str, code: str) -> dict[str, Any]:
        self.write(name, text)
        proc, payload = self.scan_cli()
        self.assertEqual(proc.returncode, 1, proc.stdout)
        codes = {f["code"] for f in payload["findings"]}
        self.assertIn(code, codes, payload)
        self.assertEqual(payload["threads"], [])
        self.assertEqual(payload["counts"], {"open": 0, "resolved": 0})
        self.assertPathsExist(payload)
        return payload

    def test_no_frontmatter(self) -> None:
        self.run_broken("x.md", "# Thread: x\n", "bad_frontmatter")

    def test_unterminated_frontmatter(self) -> None:
        self.run_broken("x.md", "---\nslug: x\nstatus: open\n\n# Thread: x\n", "bad_frontmatter")

    def test_malformed_frontmatter_line(self) -> None:
        self.run_broken("x.md", "---\nslug x\nstatus: open\n---\n", "bad_frontmatter")

    def test_duplicate_frontmatter_key(self) -> None:
        self.run_broken("x.md", "---\nslug: x\nslug: x\nstatus: open\n---\n", "bad_frontmatter")

    def test_missing_slug(self) -> None:
        payload = self.run_broken("x.md", "---\ntitle: X\nstatus: open\n---\n", "missing_field")
        self.assertIn("slug", payload["findings"][0]["detail"])

    def test_missing_status(self) -> None:
        payload = self.run_broken("x.md", "---\nslug: x\ntitle: X\n---\n", "missing_field")
        self.assertIn("status", payload["findings"][0]["detail"])

    def test_invalid_status(self) -> None:
        self.run_broken("x.md", _record("x", status="paused"), "invalid_status")

    def test_slug_mismatch(self) -> None:
        self.run_broken("x.md", _record("y"), "slug_mismatch")

    def test_dangling_thread_ref(self) -> None:
        self.run_broken(
            "x.md",
            _record("x", body="See `.planning/threads/ghost.md`.\n"),
            "dangling_ref",
        )

    def test_existing_thread_ref_is_not_dangling(self) -> None:
        self.write("x.md", _record("x", body="See `.planning/threads/y.md`.\n"))
        self.write("y.md", _record("y", status="resolved"))
        proc, payload = self.scan_cli()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(payload["findings"], [])

    def test_broken_record_excluded_valid_kept_and_counted(self) -> None:
        self.write("good.md", _record("good"))
        self.write("bad.md", _record("other"))
        proc, payload = self.scan_cli()
        self.assertEqual(proc.returncode, 1)
        self.assertEqual([t["slug"] for t in payload["threads"]], ["good"])
        self.assertEqual(payload["counts"], {"open": 1, "resolved": 0})


class TestUsage(ThreadStoreCase):
    def test_missing_threads_dir_exits_2(self) -> None:
        bare = self.tmp / "bare"
        bare.mkdir()
        proc = self.cli("--root", str(bare))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_missing_root_exits_2(self) -> None:
        proc = self.cli("--root", str(self.tmp / "absent"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_conflicting_roots_are_an_error(self) -> None:
        repo = str(self.repo)
        for args in ((repo, "--root", repo), (repo, "--repo", repo), ("--root", repo, "--repo", repo)):
            with self.subTest(args=args[::2]):
                proc = self.cli(*args)
                self.assertEqual(proc.returncode, 2, proc.stdout)
                self.assertIn("not allowed with", proc.stderr)

    def test_help_exits_0(self) -> None:
        proc = self.cli("--help")
        self.assertEqual(proc.returncode, 0)


class TestParsersAndSelfTest(ThreadStoreCase):
    def test_parse_frontmatter_ok(self) -> None:
        fields, error, body = thread_store.parse_frontmatter(_record("x", body="hello\n"))
        self.assertEqual(error, "")
        assert fields is not None
        self.assertEqual(fields["slug"], "x")
        self.assertIn("hello", body)

    def test_parse_frontmatter_bad(self) -> None:
        fields, error, _body = thread_store.parse_frontmatter("plain\n")
        self.assertIsNone(fields)
        self.assertTrue(error)

    def test_self_test_exits_0(self) -> None:
        self.assertEqual(thread_store._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
