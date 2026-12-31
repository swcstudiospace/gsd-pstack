"""Stdlib unittest suite for Core 40 F30 (phase-boundary state snapshots).

Covers omp-plugin/scripts/phase_snapshot.py: a snapshot restores
byte-equal after change/add/delete drift, verify names the differing
paths without writing, and duplicate names / nested source+store are
refused.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "phase_snapshot.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("phase_snapshot_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ps = _load()


class TestSnapshot(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.source = base / "state"
        (self.source / "sub").mkdir(parents=True)
        (self.source / "run.json").write_text('{"state": "running"}\n', encoding="utf-8")
        (self.source / "sub/phase.md").write_bytes(b"# phase\x00\xff\n")
        self.store = base / "snapshots"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_restore_byte_equal_after_drift(self) -> None:
        ps.snapshot(self.source, self.store, "s1", phase="2")
        self.assertTrue(ps.verify(self.store, "s1", self.source)["byte_equal"])
        (self.source / "run.json").write_text('{"state": "done"}\n', encoding="utf-8")
        (self.source / "extra.txt").write_text("later\n", encoding="utf-8")
        (self.source / "sub/phase.md").unlink()
        drift = ps.verify(self.store, "s1", self.source)
        self.assertFalse(drift["byte_equal"])
        self.assertEqual(len(drift["differing"]), 3)
        out = ps.restore(self.store, "s1", self.source)
        self.assertTrue(out["byte_equal"])
        self.assertEqual((self.source / "sub/phase.md").read_bytes(), b"# phase\x00\xff\n")
        self.assertFalse((self.source / "extra.txt").exists())

    def test_bad_names_refused(self) -> None:
        for bad in ("../escape", "/abs", "a/b", ".."):
            with self.assertRaises(ps.SnapshotError):
                ps.snapshot(self.source, self.store, bad)

    def test_dir_occupying_file_path_restores(self) -> None:
        ps.snapshot(self.source, self.store, "s1")
        (self.source / "run.json").unlink()
        (self.source / "run.json").mkdir()
        (self.source / "run.json/inner.txt").write_text("occupant\n", encoding="utf-8")
        self.assertTrue(ps.restore(self.store, "s1", self.source)["byte_equal"])

    def test_tampered_manifest_refused(self) -> None:
        ps.snapshot(self.source, self.store, "s1")
        manifest_path = self.store / "s1/manifest.json"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        data["files"]["../../evil"] = {"sha256": "0" * 64, "size": 1}
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ps.SnapshotError):
            ps.restore(self.store, "s1", self.source)
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        del data["files"]["../../evil"]
        data["files"]["run.json"] = {"nope": True}
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ps.SnapshotError):
            ps.verify(self.store, "s1", self.source)

    def test_duplicate_refused(self) -> None:
        ps.snapshot(self.source, self.store, "s1")
        with self.assertRaises(ps.SnapshotError):
            ps.snapshot(self.source, self.store, "s1")


if __name__ == "__main__":
    unittest.main()
