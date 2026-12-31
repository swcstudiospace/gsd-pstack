"""Tests for tool_surface_drift (Core 40 F37)."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "tool_surface_drift.py"
spec = importlib.util.spec_from_file_location("tool_surface_drift_ut", SCRIPT)
assert spec is not None and spec.loader is not None
m = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = m
spec.loader.exec_module(m)


class ToolSurfaceDriftTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.fa = self.base / "a.json"
        self.fb = self.base / "b.json"
        self.fa.write_text(json.dumps({"alpha": ["x"], "beta": ["y"]}), encoding="utf-8")
        self.fb.write_text(json.dumps({"alpha": ["x", "w"], "gamma": []}), encoding="utf-8")
        self.snap = self.base / "snap.json"
        m.write_snapshot(m.live_surface(self.fa), self.snap)

    def test_receipt_failure_is_reported_not_raised(self) -> None:
        # F-78: when the receipts append fails, the pin still lands and
        # the result carries receipt_error instead of raising.
        sub = self.base / "sub"
        sub.mkdir()
        (sub / "receipts.jsonl").mkdir()
        snap2 = sub / "snap2.json"
        snap = m.write_snapshot(m.live_surface(self.fa), snap2)
        self.assertTrue(snap2.is_file())
        self.assertIn("receipt_error", snap)

    def test_no_drift_passes(self) -> None:
        code, out = m.check(self.fa, self.snap, self.base)
        self.assertEqual(code, 0)
        self.assertFalse(out["drift"])

    def test_drift_flagged_pre_dispatch(self) -> None:
        code, out = m.check(self.fb, self.snap, self.base, hitl_root=self.base)
        self.assertEqual(code, 1)
        self.assertEqual(out["added"], ["gamma"])
        self.assertEqual(out["removed"], ["beta"])
        self.assertEqual(out["changed_args"], ["alpha"])
        self.assertTrue((self.base / ".gsd" / "_drift" / "flags.jsonl").is_file())
        self.assertTrue(out["hitl"]["key"])

    def test_live_registry_surface_nonempty(self) -> None:
        # live_surface resolves the registry from the CWD, so the skip
        # check must look at that same path (a resolved __file__ path
        # escapes the Bazel runfiles and finds the file in the execroot).
        registry = Path.cwd() / "omp-plugin" / "registry" / "tools.json"
        if not registry.is_file():
            self.skipTest("registry not present in this sandbox (e.g. Bazel runfiles); covered by unittest CI")
        surface = m.live_surface()
        self.assertGreater(len(surface), 10)

    def test_self_test(self) -> None:
        self.assertEqual(m._self_test(), 0)

    def test_missing_snapshot_is_gate_failure_not_usage(self) -> None:
        code, out = m.check(self.fa, self.base / "never-pinned.json", self.base)
        self.assertEqual(code, 1)
        self.assertTrue(out["unpinned"])
        self.assertTrue((self.base / ".gsd" / "_drift" / "flags.jsonl").is_file())

    def test_corrupt_snapshot_held_as_drift(self) -> None:
        bad = self.base / "bad.json"
        bad.write_text("{corrupt", encoding="utf-8")
        code, out = m.check(self.fa, bad, self.base)
        self.assertEqual(code, 1)
        self.assertIn("snapshot_error", out)

    def test_malformed_snapshot_held_as_drift(self) -> None:
        bad = self.base / "bad2.json"
        bad.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")
        code, out = m.check(self.fa, bad, self.base)
        self.assertEqual(code, 1)
        self.assertIn("snapshot_error", out)

    def test_hitl_failure_still_flags_drift(self) -> None:
        real_load = m._load_sibling

        def exploding(name: str) -> object:
            if name == "hitl_queue":
                raise RuntimeError("queue unavailable")
            return real_load(name)

        with unittest.mock.patch.object(m, "_load_sibling", exploding):
            code, out = m.check(self.fb, self.snap, self.base, hitl_root=self.base)
        self.assertEqual(code, 1)
        self.assertIn("error", out["hitl"])
        self.assertTrue((self.base / ".gsd" / "_drift" / "flags.jsonl").is_file())

    def test_duplicate_tool_names_refused(self) -> None:
        dup = self.base / "dup.json"
        dup.write_text(json.dumps({"tools": []}), encoding="utf-8")
        reg = {
            "tools": [
                {"name": "t", "kind": "k", "suite_entry": "s", "entry_point": {"ref": "a.py", "type": "contract"}},
                {"name": "t", "kind": "k", "suite_entry": "s", "entry_point": {"ref": "b.py", "type": "contract"}},
            ]
        }
        reg_path = self.base / "reg.json"
        reg_path.write_text(json.dumps(reg), encoding="utf-8")
        real_load = m._load_sibling

        class FakeRegistry:
            @staticmethod
            def load_registry(path: object) -> dict[str, Any]:
                return reg

            @staticmethod
            def default_registry_path(cwd: object) -> object:
                return reg_path

        with unittest.mock.patch.object(
            m, "_load_sibling", lambda name: FakeRegistry if name == "tool_registry" else real_load(name)
        ):
            with self.assertRaises(ValueError):
                m.live_surface()
        self.assertTrue(dup.is_file())

    def test_code_ref_escaping_root_refused(self) -> None:
        reg = {
            "tools": [
                {
                    "name": "t",
                    "kind": "k",
                    "suite_entry": "s",
                    "entry_point": {"ref": "../../etc/passwd", "type": "code"},
                }
            ]
        }
        reg_path = self.base / "reg2.json"
        reg_path.write_text(json.dumps(reg), encoding="utf-8")
        real_load = m._load_sibling

        class FakeRegistry:
            @staticmethod
            def load_registry(path: object) -> dict[str, Any]:
                return reg

            @staticmethod
            def default_registry_path(cwd: object) -> object:
                return reg_path

        with unittest.mock.patch.object(
            m, "_load_sibling", lambda name: FakeRegistry if name == "tool_registry" else real_load(name)
        ):
            with self.assertRaises(ValueError):
                m.live_surface()

    def test_repin_refusal_and_receipt(self) -> None:
        with self.assertRaises(ValueError):
            m.write_snapshot(m.live_surface(self.fa), self.snap)
        receipts = (self.base / "receipts.jsonl").read_text(encoding="utf-8")
        self.assertIn("snapshot.pinned", receipts)

    @unittest.skipUnless((SCRIPT.parent / "record_signing.py").is_file(), "record_signing.py (F9) not in this tree yet")
    def test_keyed_snapshot_signature_enforced(self) -> None:
        with unittest.mock.patch.dict(os.environ, {"CORE_SIGNING_KEY": "unit-test-key-0123456789abcdef"}):
            key = m._try_key(None)
            self.assertIsNotNone(key)
            signed = self.base / "signed.json"
            m.write_snapshot(m.live_surface(self.fa), signed, key=key)
            code, _ = m.check(self.fa, signed, self.base, key=key)
            self.assertEqual(code, 0)
            code, out = m.check(self.fa, signed, self.base)
            self.assertEqual(code, 1)
            self.assertIn("snapshot_error", out)
            code, out = m.check(self.fa, self.snap, self.base, key=key)
            self.assertEqual(code, 1)
            self.assertIn("snapshot_error", out)

    def test_receipt_failure_reports_pin_landed(self) -> None:
        # F-78 regression: if the receipts append fails after the pin
        # lands, write_snapshot reports receipt_error in the result
        # (and the snapshot file exists) instead of raising.
        sub = self.base / "sub"
        sub.mkdir()
        (sub / "receipts.jsonl").mkdir()
        snap2 = sub / "snap2.json"
        snap = m.write_snapshot(m.live_surface(self.fa), snap2)
        self.assertTrue(snap2.is_file())
        self.assertIn("receipt_error", snap)


if __name__ == "__main__":
    unittest.main()
