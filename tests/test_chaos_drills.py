"""Stdlib unittest suite for Core 40 F18 (chaos drills).

Covers omp-plugin/scripts/chaos_drills.py. Import is by path via importlib,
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
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "chaos_drills.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("chaos_drills_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


m = _load()


class TestDrillSuite(unittest.TestCase):
    def test_suite_passes_and_files_claims(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = m.run_drills(Path(tmp) / "drills")
            self.assertTrue(report["all_ok"])
            self.assertTrue(m.drills_ok(report))
            self.assertEqual([d["drill"] for d in report["drills"]], ["killed-driver", "wedged-runner", "full-disk"])
            self.assertEqual([c["feature"] for c in report["claims"]], ["F11", "F16", "F17", "F18", "F20", "F36"])

    def test_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(m.run_drills(Path(tmp) / "a"), m.run_drills(Path(tmp) / "b"))


if __name__ == "__main__":
    unittest.main()
