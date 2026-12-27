"""Stdlib unittest suite for omp-plugin/scripts/capture_queue.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
the store path always points inside the temp tree, so no real
.gsd/capture-queue/ is ever written.
Run: python3 -m unittest tests.test_capture_queue
"""

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "capture_queue.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("capture_queue_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


capture_queue = _load()
SCRIPT_PATH = str(SCRIPT)


class CaptureQueueCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.store = self.root / ".gsd" / "capture-queue" / "seeds.jsonl"

    def cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, SCRIPT_PATH, "--file", str(self.store), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def raw_lines(self) -> list[str]:
        return self.store.read_text(encoding="utf-8").splitlines()

    def add_two(self) -> tuple[Any, Any]:
        first = capture_queue.add_record(
            self.store,
            "alpha idea",
            kind="seed",
            created_phase="13",
            dest=".planning/seeds/",
        )
        second = capture_queue.add_record(
            self.store,
            "beta note",
            kind="note",
        )
        return first, second


class TestAdd(CaptureQueueCase):
    def test_add_assigns_sequential_deterministic_ids(self) -> None:
        first, second = self.add_two()
        self.assertEqual((first["id"], second["id"]), ("S-0001", "S-0002"))
        self.assertEqual(first["status"], "open")
        self.assertEqual(first["kind"], "seed")
        self.assertEqual(first["created_phase"], "13")
        self.assertEqual(first["dest"], ".planning/seeds/")
        self.assertNotIn("promoted_ref", first)

    def test_add_defaults_kind_seed_and_empty_phase_dest(self) -> None:
        record = capture_queue.add_record(self.store, "plain")
        self.assertEqual(record["kind"], "seed")
        self.assertEqual(record["created_phase"], "")
        self.assertEqual(record["dest"], "")

    def test_add_creates_parent_dirs_and_one_line_per_record(self) -> None:
        self.add_two()
        self.assertTrue(self.store.is_file())
        self.assertEqual(len(self.raw_lines()), 2)
        for line in self.raw_lines():
            self.assertEqual(json.loads(line)["status"], "open")

    def test_add_empty_text_or_bad_kind_refused_without_file(self) -> None:
        with self.assertRaises(ValueError):
            capture_queue.add_record(self.store, "  ")
        with self.assertRaises(ValueError):
            capture_queue.add_record(self.store, "x", kind="todo")
        self.assertFalse(self.store.exists())

    def test_concurrent_subprocess_adds_get_unique_ids(self) -> None:
        # F-9: read-modify-append is flock-serialized; 8 concurrent
        # subprocess adds must yield 8 unique ids, all records present.
        procs = [
            subprocess.Popen(
                [sys.executable, SCRIPT_PATH, "--file", str(self.store), "add", f"item-{index}"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for index in range(8)
        ]
        outputs = [proc.communicate(timeout=60) for proc in procs]
        for proc, (_out, err) in zip(procs, outputs):
            self.assertEqual(proc.returncode, 0, err)
        payloads = [json.loads(out) for out, _err in outputs]
        self.assertEqual(
            {p["id"] for p in payloads},
            {f"S-{number:04d}" for number in range(1, 9)},
        )
        records = capture_queue.list_records(self.store)
        self.assertEqual(len(records), 8)
        self.assertEqual(
            {r["text"] for r in records},
            {f"item-{index}" for index in range(8)},
        )
        self.assertTrue(Path(str(self.store) + ".lock").is_file())

    def test_ids_never_reused_after_close(self) -> None:
        self.add_two()
        capture_queue.close_record(self.store, "S-0001", "dropped", "no")
        third = capture_queue.add_record(self.store, "gamma", kind="backlog")
        self.assertEqual(third["id"], "S-0003")


class TestList(CaptureQueueCase):
    def test_list_missing_store_is_empty(self) -> None:
        self.assertEqual(capture_queue.list_records(self.store), [])
        proc = self.cli("list")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout), [])

    def test_list_sorted_by_id_with_status_and_kind_filters(self) -> None:
        self.add_two()
        capture_queue.promote_record(self.store, "S-0002", "REQ-7")
        self.assertEqual(
            [r["id"] for r in capture_queue.list_records(self.store)],
            ["S-0001", "S-0002"],
        )
        self.assertEqual(
            [r["id"] for r in capture_queue.list_records(self.store, status="open")],
            ["S-0001"],
        )
        self.assertEqual(
            [r["id"] for r in capture_queue.list_records(self.store, kind="note")],
            ["S-0002"],
        )

    def test_fold_sorts_by_numeric_suffix_beyond_four_digits(self) -> None:
        records = [
            {"id": "S-9999", "text": "a", "status": "open"},
            {"id": "S-10000", "text": "b", "status": "open"},
            {"id": "S-1000", "text": "c", "status": "open"},
            {"id": "S-10000", "text": "b2", "status": "open"},
        ]
        folded = capture_queue.fold(records)
        self.assertEqual([r["id"] for r in folded], ["S-1000", "S-9999", "S-10000"])
        self.assertEqual(folded[-1]["text"], "b2")

    def test_cli_list_emits_json_array(self) -> None:
        self.add_two()
        proc = self.cli("list", "--status", "open")
        self.assertEqual(proc.returncode, 0)
        payload = json.loads(proc.stdout)
        self.assertEqual([r["text"] for r in payload], ["alpha idea", "beta note"])


class TestPromoteClose(CaptureQueueCase):
    def test_promote_appends_new_version_never_rewrites(self) -> None:
        self.add_two()
        before = self.raw_lines()
        promoted = capture_queue.promote_record(self.store, "S-0001", "REQ-42")
        self.assertEqual(promoted["status"], "promoted")
        self.assertEqual(promoted["promoted_ref"], "REQ-42")
        self.assertEqual(promoted["text"], "alpha idea")
        after = self.raw_lines()
        self.assertEqual(len(after), 3)
        self.assertEqual(after[:2], before)
        self.assertEqual(json.loads(after[0])["status"], "open")
        folded = capture_queue.list_records(self.store)
        self.assertEqual(folded[0]["status"], "promoted")

    def test_close_built_and_dropped_outcomes_round_trip(self) -> None:
        self.add_two()
        built = capture_queue.close_record(self.store, "S-0001", "built", "14")
        dropped = capture_queue.close_record(self.store, "S-0002", "dropped", "superseded")
        self.assertEqual((built["status"], built["built_phase"]), ("built", "14"))
        self.assertEqual(dropped["status"], "dropped")
        self.assertEqual(dropped["dropped_reason"], "superseded")
        by_id = {r["id"]: r for r in capture_queue.list_records(self.store)}
        self.assertEqual(by_id["S-0001"]["built_phase"], "14")
        self.assertEqual(by_id["S-0002"]["dropped_reason"], "superseded")

    def test_cli_add_promote_close_round_trip(self) -> None:
        added = self.cli("add", "cli idea", "--kind", "backlog", "--created-phase", "13")
        self.assertEqual(added.returncode, 0)
        self.assertEqual(json.loads(added.stdout)["id"], "S-0001")
        promoted = self.cli("promote", "S-0001", "REQ-9")
        self.assertEqual(promoted.returncode, 0)
        self.assertEqual(json.loads(promoted.stdout)["promoted_ref"], "REQ-9")
        self.cli("add", "second")
        closed = self.cli("close", "S-0002", "--dropped", "never mind")
        self.assertEqual(closed.returncode, 0)
        self.assertEqual(json.loads(closed.stdout)["status"], "dropped")
        listed = json.loads(self.cli("list").stdout)
        self.assertEqual([r["status"] for r in listed], ["promoted", "dropped"])

    def test_cli_close_promoted_flag(self) -> None:
        self.cli("add", "idea")
        closed = self.cli("close", "S-0001", "--promoted", "REQ-3")
        self.assertEqual(closed.returncode, 0)
        payload = json.loads(closed.stdout)
        self.assertEqual(payload["status"], "promoted")
        self.assertEqual(payload["promoted_ref"], "REQ-3")


class TestRefusals(CaptureQueueCase):
    def test_unknown_id_close_refused_exit_2_file_unchanged(self) -> None:
        self.add_two()
        before = self.store.read_bytes()
        proc = self.cli("close", "S-9999", "--promoted", "REQ-1")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("S-9999", proc.stderr)
        self.assertEqual(self.store.read_bytes(), before)

    def test_unknown_id_promote_and_api_refused(self) -> None:
        self.add_two()
        before = self.store.read_bytes()
        proc = self.cli("promote", "S-9999", "REQ-1")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(self.store.read_bytes(), before)
        with self.assertRaises(KeyError):
            capture_queue.promote_record(self.store, "nope", "REQ-1")
        with self.assertRaises(KeyError):
            capture_queue.close_record(self.store, "S-0042", "built", "9")
        self.assertEqual(self.store.read_bytes(), before)

    def test_already_closed_refused_exit_2(self) -> None:
        self.add_two()
        capture_queue.promote_record(self.store, "S-0001", "REQ-1")
        before = self.store.read_bytes()
        proc = self.cli("close", "S-0001", "--built", "14")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(self.store.read_bytes(), before)
        with self.assertRaises(ValueError):
            capture_queue.promote_record(self.store, "S-0001", "REQ-2")

    def test_close_without_outcome_flag_refused(self) -> None:
        self.add_two()
        proc = self.cli("close", "S-0001")
        self.assertEqual(proc.returncode, 2)


class TestPathsAndSelfTest(CaptureQueueCase):
    def test_default_store_path_is_gsd_capture_queue_seeds(self) -> None:
        resolved = capture_queue.resolve_store(self.root, None)
        self.assertEqual(resolved, self.root / ".gsd" / "capture-queue" / "seeds.jsonl")

    def test_relative_file_override_resolves_against_repo(self) -> None:
        resolved = capture_queue.resolve_store(self.root, "custom/seeds.jsonl")
        self.assertEqual(resolved, self.root / "custom" / "seeds.jsonl")

    def test_corrupt_line_is_an_error_not_silently_dropped(self) -> None:
        self.store.parent.mkdir(parents=True)
        self.store.write_text('{"id": "S-0001", "status": "open"}\nnot json\n', encoding="utf-8")
        proc = self.cli("list")
        self.assertEqual(proc.returncode, 2)

    def test_self_test_returns_0(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(capture_queue._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
