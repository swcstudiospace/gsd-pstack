"""Stdlib unittest suite for diff-risk strictness routing in review_gate (Substrate 40 Phase 6, F33).

Covers omp-plugin/scripts/review_gate.py: fetch_pr_files parsing, and _apply_diff_risk_routing (a strict shape caps an evidence-free 5 at 4; evidence present or a relaxed/degraded advice changes nothing). The substrate_diff_risk module is replaced with a stub; no socket or gh call is opened (fetch parsing stubs the gh boundary).

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"
spec = importlib.util.spec_from_file_location("review_gate", SCRIPTS / "review_gate.py")
assert spec is not None and spec.loader is not None
rg = importlib.util.module_from_spec(spec)
sys.modules["review_gate"] = rg
spec.loader.exec_module(rg)

FILES = [{"path": "src/a.py", "additions": 40, "deletions": 2}]


class StubModule:
    GATE = "phase-audit"

    def __init__(self, advice: dict[str, Any]) -> None:
        self.advice = advice

    def advise(self, client: object, files: list[dict[str, Any]], gate: object = None) -> dict[str, Any]:
        return self.advice


class DummyClient:
    @classmethod
    def from_env(cls, environ: object = None) -> "DummyClient":
        return cls()


def routed(result: dict[str, Any], advice: dict[str, Any], **over: object) -> dict[str, Any]:
    full = {"score": 5, "checks_green": None, "warnings": [], **over}
    full.update(result)
    routed_result: dict[str, Any] = rg._apply_diff_risk_routing(
        full, FILES, client=DummyClient(), module=StubModule(advice)
    )
    return routed_result


class Routing(unittest.TestCase):
    def test_strict_caps_an_evidence_free_five(self) -> None:
        got = routed({}, {"status": "ok", "strictness": "strict", "basis": "exact", "exact": {"samples": 12}})
        self.assertEqual(got["score"], 4)
        self.assertEqual(got["diff_risk_routing"]["strictness"], "strict")
        self.assertTrue(any("strict change shape" in warning for warning in got["warnings"]))

    def test_strict_with_evidence_stays_five(self) -> None:
        got = routed({"checks_green": True}, {"status": "ok", "strictness": "strict", "basis": "exact", "exact": {}})
        self.assertEqual(got["score"], 5)

    def test_strict_never_lifts_a_score_below_five(self) -> None:
        got = routed({"score": 3}, {"status": "ok", "strictness": "strict", "basis": "exact", "exact": {}})
        self.assertEqual(got["score"], 3)

    def test_relaxed_and_degraded_change_nothing(self) -> None:
        for advice in (
            {"status": "ok", "strictness": "relaxed", "basis": "exact", "exact": {}},
            {"status": "ok", "strictness": "normal", "basis": "baseline", "exact": {}},
            {"status": "unavailable", "reason": "tool-disabled"},
        ):
            got = routed({}, advice)
            self.assertEqual(got["score"], 5)
            self.assertEqual(got["diff_risk_routing"]["status"], advice["status"])


class FetchFiles(unittest.TestCase):
    def test_parses_gh_file_entries(self) -> None:
        with mock.patch.object(
            rg,
            "_gh_json",
            lambda args: [
                {"filename": "a.py", "additions": 3, "deletions": 1},
                {"filename": "b.md", "additions": 0, "deletions": 2},
            ],
        ):
            self.assertEqual(
                rg.fetch_pr_files(7, "o/r"),
                [{"path": "a.py", "additions": 3, "deletions": 1}, {"path": "b.md", "additions": 0, "deletions": 2}],
            )

    def test_bad_shapes_raise(self) -> None:
        for raw in (
            {"x": 1},
            [{"filename": "a.py", "additions": "3", "deletions": 1}],
            [{"additions": 1, "deletions": 1}],
        ):
            with mock.patch.object(rg, "_gh_json", return_value=raw), self.assertRaises(RuntimeError):
                rg.fetch_pr_files(7, "o/r")


if __name__ == "__main__":
    unittest.main()
