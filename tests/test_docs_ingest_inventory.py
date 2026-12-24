"""Stdlib unittest suite for omp-plugin/scripts/docs_ingest_inventory.py.

Style mirrors tests/test_planning_health.py: the module is loaded
directly for parser-level assertions, and the CLI is driven via
subprocess [sys.executable, script, ...] over tempfile fixtures,
pinning exact exit codes (0 clean / 1 findings / 2 usage) and key
JSON fields.  Deterministic and isolated; no network.
"""

import contextlib
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "docs_ingest_inventory.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "docs_ingest_inventory_under_test", SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


docs_ingest_inventory = _load()

A_MD = (
    "# Alpha\n\nSee [b](b.md), [titled](b.md \"B title\"), "
    "[web](https://example.com/x) and [top](#alpha).\n"
)
B_MD = "## Beta\n\nBack to [a](a.md#alpha).\n"


class DocsIngestInventoryCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.docs = self.tmp / "docs"
        self._write(self.docs, "a.md", A_MD)
        self._write(self.docs, "b.md", B_MD)

    def _write(self, root: Path, rel: str, content: str | bytes) -> Path:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path

    def run_cli(self, *args: str) -> tuple[int, Any, str, str]:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )
        payload = json.loads(proc.stdout) if proc.stdout.strip() else None
        return proc.returncode, payload, proc.stdout, proc.stderr

    def by_name(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return {Path(d["path"]).name: d for d in payload["documents"]}


class TestCleanInventory(DocsIngestInventoryCase):
    def test_clean_tree_exit0_with_exact_document_fields(self) -> None:
        code, payload, _, _ = self.run_cli("--root", str(self.docs))
        self.assertEqual(code, 0)
        self.assertEqual(
            payload["counts"],
            {
                "broken_links": 0,
                "documents": 2,
                "headings": 2,
                "links": 4,
                "total_bytes": len(A_MD.encode()) + len(B_MD.encode()),
                "unreadable": 0,
            },
        )
        docs = self.by_name(payload)
        a_doc = docs["a.md"]
        self.assertEqual(a_doc["bytes"], len(A_MD.encode()))
        self.assertEqual(
            a_doc["sha256"], hashlib.sha256(A_MD.encode()).hexdigest()
        )
        self.assertEqual(a_doc["headings"], ["Alpha"])
        # Sorted unique targets; the titled link dedupes onto b.md.
        self.assertEqual(
            a_doc["links"],
            [
                {"target": "#alpha", "broken": False},
                {"target": "b.md", "broken": False},
                {"target": "https://example.com/x", "broken": False},
            ],
        )
        self.assertEqual(docs["b.md"]["headings"], ["Beta"])
        self.assertEqual(
            docs["b.md"]["links"], [{"target": "a.md#alpha", "broken": False}]
        )

    def test_documents_sorted_by_path(self) -> None:
        _, payload, _, _ = self.run_cli("--root", str(self.docs))
        paths = [d["path"] for d in payload["documents"]]
        self.assertEqual(paths, sorted(paths))


class TestBrokenLinks(DocsIngestInventoryCase):
    def test_missing_relative_target_exit1(self) -> None:
        self._write(self.docs, "c.md", "# C\n\n[gone](nope.md)\n")
        code, payload, _, _ = self.run_cli("--root", str(self.docs))
        self.assertEqual(code, 1)
        self.assertEqual(payload["counts"]["broken_links"], 1)
        self.assertEqual(payload["counts"]["documents"], 3)
        c_doc = self.by_name(payload)["c.md"]
        self.assertEqual(c_doc["links"], [{"target": "nope.md", "broken": True}])

    def test_parent_relative_existing_target_not_broken(self) -> None:
        sub = self.tmp / "sub"
        self._write(sub, "d.md", "# D\n\n[up](../docs/b.md)\n")
        code, payload, _, _ = self.run_cli("--root", str(sub))
        self.assertEqual(code, 0)
        self.assertEqual(payload["counts"]["broken_links"], 0)


class TestUnreadable(DocsIngestInventoryCase):
    def test_invalid_utf8_exit1_with_raw_digest(self) -> None:
        raw = b"\xff\xfe not utf-8"
        self._write(self.docs, "bad.md", raw)
        code, payload, _, _ = self.run_cli("--root", str(self.docs))
        self.assertEqual(code, 1)
        self.assertEqual(payload["counts"]["unreadable"], 1)
        bad = self.by_name(payload)["bad.md"]
        self.assertEqual(bad["bytes"], len(raw))
        self.assertEqual(bad["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(bad["headings"], [])
        self.assertEqual(bad["links"], [])


class TestUsageAndRoots(DocsIngestInventoryCase):
    def test_no_root_arg_exit2(self) -> None:
        code, payload, _, _ = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIsNone(payload)

    def test_missing_root_exit2(self) -> None:
        code, _, _, stderr = self.run_cli("--root", str(self.tmp / "absent"))
        self.assertEqual(code, 2)
        self.assertIn("error", json.loads(stderr))

    def test_empty_root_no_documents_exit2(self) -> None:
        empty = self.tmp / "empty"
        empty.mkdir()
        code, payload, _, _ = self.run_cli("--root", str(empty))
        self.assertEqual(code, 2)
        self.assertIsNone(payload)

    def test_repeatable_roots_and_dedupe(self) -> None:
        other = self.tmp / "other"
        self._write(other, "e.md", "# E\n")
        code, payload, _, _ = self.run_cli(
            "--root", str(other), "--root", str(self.docs), "--root", str(self.docs)
        )
        self.assertEqual(code, 0)
        self.assertEqual(payload["counts"]["documents"], 3)
        self.assertEqual(sorted(self.by_name(payload)), ["a.md", "b.md", "e.md"])

    def test_single_file_root(self) -> None:
        code, payload, _, _ = self.run_cli("--root", str(self.docs / "a.md"))
        self.assertEqual(code, 0)
        self.assertEqual(payload["counts"]["documents"], 1)


class TestReadOnlyAndDeterminism(DocsIngestInventoryCase):
    def test_writes_nothing(self) -> None:
        def snap(root: Path) -> list[str]:
            return sorted(
                p.relative_to(root).as_posix()
                for p in root.rglob("*")
                if p.is_file()
            )

        before = snap(self.tmp)
        self.assertEqual(snap(self.tmp), before)
        code, _, _, _ = self.run_cli("--root", str(self.docs))
        self.assertEqual(code, 0)
        self.assertEqual(snap(self.tmp), before)

    def test_deterministic_output(self) -> None:
        code1, _, out1, _ = self.run_cli("--root", str(self.docs))
        code2, _, out2, _ = self.run_cli("--root", str(self.docs))
        self.assertEqual(code1, code2)
        self.assertEqual(out1, out2)


class TestParsers(DocsIngestInventoryCase):
    def test_extract_headings_atx_and_setext(self) -> None:
        text = "# One\n\nTwo\n=====\n\n### Three ###\n\n- not a heading\n---\n"
        self.assertEqual(
            docs_ingest_inventory.extract_headings(text),
            ["One", "Two", "Three"],
        )

    def test_extract_links_inline_angle_and_reference(self) -> None:
        text = "[a](<b.md>) [c](d.md \"title\")\n\n[ref]: e.md\n"
        self.assertEqual(
            docs_ingest_inventory.extract_links(text),
            ["b.md", "d.md", "e.md"],
        )

    def test_self_test_passes(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(docs_ingest_inventory._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
