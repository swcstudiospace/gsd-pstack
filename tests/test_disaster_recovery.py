"""Stdlib unittest suite for Core 40 F20 (disaster recovery).

Covers omp-plugin/scripts/disaster_recovery.py. Import is by path via importlib,
mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "disaster_recovery.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("disaster_recovery_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


m = _load()


class TestBackupRestore(unittest.TestCase):
    def test_round_trip_diffs_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = m._fixture_tree(base)
            manifest = m.backup(source, base / "backup")
            self.assertEqual(manifest["file_count"], 3)
            self.assertTrue(m.verify_backup(base / "backup")["clean"])
            report = m.restore(base / "backup", base / "restored")
            self.assertTrue(report["clean"])
            self.assertEqual(report["diffs"], [])

    def test_corruption_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = m._fixture_tree(base)
            m.backup(source, base / "backup")
            (base / "backup" / "runner.json").write_text("forged\n", encoding="utf-8")
            self.assertFalse(m.verify_backup(base / "backup")["clean"])
            with self.assertRaises(m.RecoveryError):
                m.restore(base / "backup", base / "restored")

    def test_fresh_locations_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = m._fixture_tree(base)
            m.backup(source, base / "backup")
            with self.assertRaises(m.RecoveryError):
                m.backup(source, base / "backup")


class TestReviewRound1(unittest.TestCase):
    def test_traversing_manifest_key_refused(self) -> None:
        import json as _json

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            evil = base / "evil"
            evil.mkdir()
            (evil / "manifest.json").write_text(
                _json.dumps(
                    {
                        "files": {"../escape.txt": {"sha256": "0" * 64, "bytes": 1}},
                        "file_count": 1,
                        "total_bytes": 1,
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(m.RecoveryError):
                m.restore(evil, base / "out")
            self.assertFalse((base / "escape.txt").exists())

    def test_manifest_named_payload_is_diffed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = m._fixture_tree(base)
            (source / "sub").mkdir()
            (source / "sub" / "manifest.json").write_text("payload\n", encoding="utf-8")
            m.backup(source, base / "backup")
            self.assertTrue(m.verify_backup(base / "backup")["clean"])
            (base / "backup" / "sub" / "manifest.json").write_text("tampered\n", encoding="utf-8")
            self.assertFalse(m.verify_backup(base / "backup")["clean"])

    def test_empty_tree_and_reserved_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            empty = base / "empty"
            empty.mkdir()
            m.backup(empty, base / "b-empty")
            self.assertTrue(m.verify_backup(base / "b-empty")["clean"])
            source = m._fixture_tree(base / "s")
            (source / "manifest.json").write_text("collision\n", encoding="utf-8")
            with self.assertRaises(m.RecoveryError):
                m.backup(source, base / "b-collision")

    def test_restore_overlap_and_symlink_target_refused(self) -> None:
        # Round 3: F-20 (target inside the backup) and F-25 (symlinked target).
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = m._fixture_tree(base / "s")
            backup_dir = base / "backup"
            m.backup(source, backup_dir)
            with self.assertRaises(m.RecoveryError):
                m.restore(backup_dir, backup_dir / "inner")
            elsewhere = base / "elsewhere"
            elsewhere.mkdir()
            link = base / "link-target"
            link.symlink_to(elsewhere, target_is_directory=True)
            with self.assertRaises(m.RecoveryError):
                m.restore(backup_dir, link)
            self.assertEqual(list(elsewhere.iterdir()), [])

    def test_manifest_total_bytes_matches_entries(self) -> None:
        # Round 3: F-17 (total_bytes is the sum of the copied entries).
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = m._fixture_tree(base / "s")
            report = m.backup(source, base / "backup")
            self.assertEqual(
                report["total_bytes"],
                sum(meta["bytes"] for meta in report["files"].values()),
            )
            self.assertTrue(m.verify_backup(base / "backup")["clean"])

    def test_restore_empty_backup_creates_target(self) -> None:
        # Round 4: F-29 (an empty backup still restores its target dir).
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            empty = base / "empty"
            empty.mkdir()
            m.backup(empty, base / "backup")
            target = base / "restored"
            report = m.restore(base / "backup", target)
            self.assertTrue(report["clean"])
            self.assertTrue(target.is_dir())

    def test_symlinked_backup_dir_refused(self) -> None:
        # Round 6: F-41 (backup never writes through a link either).
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = m._fixture_tree(base / "s")
            elsewhere = base / "elsewhere"
            elsewhere.mkdir()
            link = base / "link-backup"
            link.symlink_to(elsewhere, target_is_directory=True)
            with self.assertRaises(m.RecoveryError):
                m.backup(source, link)
            self.assertEqual(list(elsewhere.iterdir()), [])

    def test_symlinked_ancestor_refused(self) -> None:
        # Round 8: F-52 (no fresh-location write routes through a link at any depth).
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = m._fixture_tree(base / "s")
            real = base / "real"
            real.mkdir()
            link_parent = base / "link-parent"
            link_parent.symlink_to(real, target_is_directory=True)
            with self.assertRaises(m.RecoveryError):
                m.backup(source, link_parent / "backup")
            m.backup(source, base / "backup")
            with self.assertRaises(m.RecoveryError):
                m.restore(base / "backup", link_parent / "restored")
            self.assertEqual(list(real.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
