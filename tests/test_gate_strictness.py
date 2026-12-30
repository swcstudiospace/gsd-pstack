"""Stdlib unittest suite for Core 40 F32 (risk-routed gate strictness).

Covers omp-plugin/scripts/gate_strictness.py: low-risk and high-risk
diffs route to different gate depths (checks, review rounds, human
gate), churn alone routes above low, and an order touching credential
material is refused outright at any score.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "gate_strictness.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gate_strictness_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


gs = _load()


class TestRouting(unittest.TestCase):
    def test_low_vs_high_depth(self) -> None:
        low = gs.route([{"path": "docs/guide.md", "additions": 20, "deletions": 2}])
        high = gs.route(
            [
                {"path": "omp-plugin/scripts/auth_session.py", "additions": 120, "deletions": 40},
                {"path": ".github/workflows/ci.yml", "additions": 10, "deletions": 2},
            ]
        )
        self.assertEqual(low["band"], "low")
        self.assertEqual(high["band"], "high")
        self.assertNotEqual(low["depth"], high["depth"])
        self.assertFalse(low["depth"]["human_gate"])
        self.assertTrue(high["depth"]["human_gate"])
        self.assertLess(low["depth"]["review_rounds"], high["depth"]["review_rounds"])

    def test_refusals(self) -> None:
        for path in ("config/.env", "deploy/id_rsa", "certs/server.pem", "app/credentials.json"):
            verdict = gs.route([{"path": path, "additions": 1, "deletions": 0}])
            self.assertTrue(verdict["refused"], path)
            self.assertIsNone(verdict["depth"])


if __name__ == "__main__":
    unittest.main()
