"""Stdlib unittest suite for Core 40 F11 (workbook versioning + canary).

Covers omp-plugin/scripts/workbook_versions.py. Import is by path via importlib,
mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "workbook_versions.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("workbook_versions_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


m = _load()


class TestExercise(unittest.TestCase):
    def test_canary_promote_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = m.exercise(Path(tmp) / "v.json")
            self.assertEqual(report["promoted_stable"], 2)
            self.assertEqual(report["rolled_back_to"], 1)
            events = [e["event"] for e in report["promotion_log"]]
            self.assertEqual(events, ["register", "register", "promote_canary", "promote_stable", "rollback"])
            split = report["canary_split_200_keys"]
            self.assertGreater(split["canary"], 0)
            self.assertGreater(split["stable"], 0)

    def test_refusals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = m.WorkbookVersions(Path(tmp) / "v.json")
            store.register("fix", b"one\n")
            with self.assertRaises(m.VersionError):
                store.register("fix", b"one\n")
            with self.assertRaises(m.VersionError):
                store.rollback("fix")
            with self.assertRaises(m.VersionError):
                store.promote_stable("fix")
            with self.assertRaises(m.VersionError):
                store.register("Bad Name", b"x")

    def test_store_survives_reload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "v.json"
            m.WorkbookVersions(path).register("fix", b"one\n")
            self.assertEqual(m.WorkbookVersions(path).status("fix")["stable"], 1)


class TestReviewRound1(unittest.TestCase):
    def test_interleaved_instances_do_not_lose_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "v.json"
            a = m.WorkbookVersions(path)
            b = m.WorkbookVersions(path)
            a.register("fix", b"one\n")
            b.register("fix", b"two\n")
            a.promote_canary("fix", 2, fraction=0.5)
            status = m.WorkbookVersions(path).status("fix")
            self.assertEqual(sorted(status["versions"]), ["1", "2"])
            self.assertEqual(status["canary"]["version"], 2)
            events = [e["event"] for e in m.WorkbookVersions(path).promotion_log()]
            self.assertEqual(events, ["register", "register", "promote_canary"])

    def test_wrong_typed_store_fields_refused(self) -> None:
        # Round 4: F-31 (workbooks/log must carry their declared types).
        import json as _json

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "versions.json"
            path.write_text(
                _json.dumps({"store_version": 1, "workbooks": [], "log": []}),
                encoding="utf-8",
            )
            with self.assertRaises(m.VersionError):
                m.WorkbookVersions(path)

    def test_inconsistent_store_refused(self) -> None:
        # Round 6: F-43 (stable/history/log must agree with the versions).
        import json as _json

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "versions.json"
            store = m.WorkbookVersions(path)
            store.register("fix", b"# v1\n")
            state = _json.loads(path.read_text(encoding="utf-8"))
            state["workbooks"]["fix"]["stable"] = 99
            path.write_text(_json.dumps(state), encoding="utf-8")
            with self.assertRaises(m.VersionError):
                m.WorkbookVersions(path)

    def test_concurrent_registers_all_land(self) -> None:
        # Round 7: F-47 (mutations serialise on the store lock).
        import threading

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "versions.json"
            errors: list[BaseException] = []

            def worker(i: int) -> None:
                try:
                    m.WorkbookVersions(path).register("fix", f"# v{i}\n".encode())
                except BaseException as exc:  # noqa: BLE001 - collected and asserted below
                    errors.append(exc)

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
            for th in threads:
                th.start()
            for th in threads:
                th.join()
            self.assertEqual(errors, [])
            status = m.WorkbookVersions(path).status("fix")
            self.assertEqual(sorted(status["versions"]), [str(i) for i in range(1, 9)])
            seqs = [e["seq"] for e in m.WorkbookVersions(path).promotion_log()]
            self.assertEqual(seqs, list(range(1, 9)))

    def test_next_counter_and_metadata_validated(self) -> None:
        # Round 8: F-48/F-51 (next, version metadata and canary fraction are load-checked).
        import json as _json

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "versions.json"
            store = m.WorkbookVersions(path)
            store.register("fix", b"# v1\n")
            good = _json.loads(path.read_text(encoding="utf-8"))

            def mutated(kind: str) -> dict[str, Any]:
                state: dict[str, Any] = _json.loads(_json.dumps(good))
                wb = state["workbooks"]["fix"]
                if kind == "next-low":
                    wb["next"] = 1
                elif kind == "next-type":
                    wb["next"] = "x"
                elif kind == "bytes-negative":
                    wb["versions"]["1"]["bytes"] = -1
                elif kind == "fraction-range":
                    wb["canary"] = {"version": 1, "fraction": 7.0}
                return state

            for kind in ("next-low", "next-type", "bytes-negative", "fraction-range"):
                path.write_text(_json.dumps(mutated(kind)), encoding="utf-8")
                with self.assertRaises(m.VersionError):
                    m.WorkbookVersions(path)

    def test_name_with_trailing_newline_refused(self) -> None:
        # Round 9: F-53 (the name pattern is a full match, not a prefix match).
        with tempfile.TemporaryDirectory() as tmp:
            store = m.WorkbookVersions(Path(tmp) / "versions.json")
            with self.assertRaises(m.VersionError):
                store.register("fix\n", b"# v1\n")


if __name__ == "__main__":
    unittest.main()
