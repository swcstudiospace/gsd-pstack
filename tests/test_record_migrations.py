"""Stdlib unittest suite for Core 40 F12 run-record schema migrations.

Covers omp-plugin/scripts/record_migrations.py: the v1 -> v2 up step and
its exact v2 -> v1 inverse, pure migrate_record walks (and the ValueError
naming the gap for an unknown target), store counts, and migrate_store
receipts -- an up migration on a fixture store reconciles and stamps
every record v2, the down migration restores the originals exactly, the
source store is untouched, and an existing destination is refused.
Import is by path via importlib, mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "record_migrations.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("record_migrations_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


migrations = _load()


def _fixture_store(root: Path) -> dict[str, Any]:
    originals = {
        "a.json": {
            "run_id": "run-a",
            "tool": "ci-ship",
            "status": "done",
            "prompt": "ship it",
            "selection": {"mode": "autonomous"},
            "verdict": "pass",
            "transitions": [{"seq": 1, "to": "selected"}, {"seq": 2, "to": "done"}],
        },
        "nested/b.json": {
            "run_id": "run-b",
            "tool": "workbook-select",
            "status": "blocked",
            "prompt": "pick one",
            "selection": {"mode": "autonomous"},
            "verdict": None,
            "transitions": [{"seq": 1, "to": "selected"}],
        },
        "c.json": {
            "run_id": "run-c",
            "tool": "ci-ship",
            "status": "done",
            "prompt": "already migrated",
            "selection": {"mode": "autonomous"},
            "verdict": "pass",
            "schema_version": 2,
            "migrated_from": 1,
            "transitions": [
                {"seq": 1, "to": "selected"},
                {"seq": 2, "to": "running"},
                {"seq": 3, "to": "done"},
            ],
        },
    }
    for rel, record in originals.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    (root / "notes.json").write_text("{not a json object\n", encoding="utf-8")
    return originals


def _digest(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.json")):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


class TestRecordVersion(unittest.TestCase):
    def test_unstamped_record_is_v1(self) -> None:
        self.assertEqual(migrations.record_version({"run_id": "r"}), 1)

    def test_stamped_record_reads_its_version(self) -> None:
        self.assertEqual(migrations.record_version({"schema_version": 2}), 2)


class TestMigrateRecord(unittest.TestCase):
    def test_up_stamps_version_and_origin(self) -> None:
        up = migrations.migrate_record({"run_id": "r"}, 2)
        self.assertEqual(up["schema_version"], 2)
        self.assertEqual(up["migrated_from"], 1)

    def test_down_is_exact_inverse_of_up(self) -> None:
        original = {"run_id": "r", "transitions": [{"seq": 1, "to": "done"}]}
        self.assertEqual(
            migrations.migrate_record(migrations.migrate_record(original, 2), 1),
            original,
        )

    def test_up_is_exact_inverse_of_down(self) -> None:
        stamped = migrations.migrate_record({"run_id": "r"}, 2)
        self.assertEqual(
            migrations.migrate_record(migrations.migrate_record(stamped, 1), 2),
            stamped,
        )

    def test_input_is_never_mutated(self) -> None:
        original = {"run_id": "r"}
        migrations.migrate_record(original, 2)
        self.assertEqual(original, {"run_id": "r"})

    def test_same_version_is_identity_copy(self) -> None:
        original = {"run_id": "r", "schema_version": 2, "migrated_from": 1}
        result = migrations.migrate_record(original, 2)
        self.assertEqual(result, original)
        self.assertIsNot(result, original)

    def test_unknown_target_raises_naming_the_gap(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            migrations.migrate_record({"run_id": "r"}, 99)
        self.assertIn("99", str(ctx.exception))


class TestStoreCounts(unittest.TestCase):
    def test_counts_records_transitions_and_versions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "store"
            store.mkdir()
            _fixture_store(store)
            self.assertEqual(
                migrations.store_counts(store),
                {"records": 3, "transitions": 6, "by_version": {"1": 2, "2": 1}},
            )


class TestMigrateStore(unittest.TestCase):
    def test_up_then_down_roundtrip_restores_originals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "store-v1"
            src.mkdir()
            originals = _fixture_store(src)
            source_digest = _digest(src)

            up_store = base / "store-v2"
            receipt_up = migrations.migrate_store(src, up_store, 2, base / "receipt-up.json")
            self.assertTrue(receipt_up["reconciled"])
            self.assertEqual(receipt_up["direction"], "up")
            self.assertEqual(receipt_up["from_version"], "mixed")
            self.assertEqual(receipt_up["to_version"], 2)
            self.assertEqual(receipt_up["records"], 3)
            self.assertEqual(receipt_up["transitions_before"], 6)
            self.assertEqual(receipt_up["transitions_after"], 6)
            self.assertEqual(receipt_up["verbatim"], ["notes.json"])
            self.assertEqual(
                json.loads((base / "receipt-up.json").read_text(encoding="utf-8")),
                receipt_up,
            )
            for rel in originals:
                migrated = json.loads((up_store / rel).read_text(encoding="utf-8"))
                self.assertEqual(migrations.record_version(migrated), 2)
            self.assertEqual(
                (up_store / "notes.json").read_bytes(),
                (src / "notes.json").read_bytes(),
            )

            down_store = base / "store-v1-roundtrip"
            receipt_down = migrations.migrate_store(up_store, down_store, 1, base / "receipt-down.json")
            self.assertTrue(receipt_down["reconciled"])
            self.assertEqual(receipt_down["direction"], "down")
            self.assertEqual(receipt_down["from_version"], 2)
            for rel, original in originals.items():
                restored = json.loads((down_store / rel).read_text(encoding="utf-8"))
                # The two v1 originals restore exactly; the already-v2
                # original restores to its unstamped v1 form.
                expected = (
                    {k: v for k, v in original.items() if k not in ("schema_version", "migrated_from")}
                    if "schema_version" in original
                    else original
                )
                self.assertEqual(restored, expected)

            self.assertEqual(_digest(src), source_digest)

    def test_existing_destination_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "store"
            src.mkdir()
            _fixture_store(src)
            dst = base / "taken"
            dst.mkdir()
            with self.assertRaises(ValueError):
                migrations.migrate_store(src, dst, 2, base / "receipt.json")

    def test_destination_inside_source_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "store"
            src.mkdir()
            _fixture_store(src)
            with self.assertRaises(ValueError):
                migrations.migrate_store(src, src / "inside", 2, base / "receipt.json")

    def test_destination_equal_to_source_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "store"
            src.mkdir()
            _fixture_store(src)
            with self.assertRaises(ValueError):
                migrations.migrate_store(src, src, 2, base / "receipt.json")


if __name__ == "__main__":
    unittest.main()
