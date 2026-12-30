"""Tests for tool_surface_drift (Core 40 F37)."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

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
        surface = m.live_surface()
        self.assertGreater(len(surface), 10)

    def test_self_test(self) -> None:
        self.assertEqual(m._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
