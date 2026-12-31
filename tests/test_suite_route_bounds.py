"""Boundary tests for the bounded-span suite cues (PR #331).

PR #29 finding F-3 (minor, correctness) held that the plan-forge cue
\\bforge\\b.*\\bplan\\b and the secure-gate cue
\\b(security|auth)\\b.*\\b(vulnerabilit\\w*|threats?)\\b matched across
unbounded spans. The fix bounds both spans within a single line and
sentence ([^\\n.]{0,60} / [^\\n.]{0,80}) in suite_route.py, its TS twin
and the Rust workbook table. These tests pin the boundary behaviour in
both directions: intended phrasings still fire; cross-sentence,
cross-line and over-span incidental mentions do not.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "suite_route.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("suite_route_bounds_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


suite_route = _load()

FORGE_CUE = r"\bforge\b[^\n.]{0,60}\bplan\b"
SEC_CUE = r"\b(security|auth)\b[^\n.]{0,80}\b(vulnerabilit\w*|threats?)\b"


def _cue_hit(text: str, entry: str, cue: str) -> bool:
    return any(pat.pattern == cue for pat, _w, _m in suite_route.entry_hits(text, entry))


class TestBoundedSpanCues(unittest.TestCase):
    def test_forge_plan_within_span_fires(self) -> None:
        self.assertTrue(_cue_hit(
            "forge a plan for the new feature", "plan-forge", FORGE_CUE))

    def test_forge_plan_across_sentences_does_not_fire(self) -> None:
        self.assertFalse(_cue_hit(
            "the forge is where the smith works. our plan is to ship on friday",
            "plan-forge", FORGE_CUE))

    def test_forge_plan_across_lines_does_not_fire(self) -> None:
        self.assertFalse(_cue_hit(
            "forge the new component\nplan the rollout afterwards",
            "plan-forge", FORGE_CUE))

    def test_forge_plan_beyond_span_does_not_fire(self) -> None:
        text = ("forge ahead with the migration of the legacy billing platform "
                "and every one of its tangled dependencies before we plan the rollout")
        self.assertFalse(_cue_hit(text, "plan-forge", FORGE_CUE))

    def test_security_vulnerabilities_within_span_fires(self) -> None:
        self.assertTrue(_cue_hit(
            "run a security audit of the auth flow, check for vulnerabilities and threats",
            "secure-gate", SEC_CUE))

    def test_security_threats_across_sentences_does_not_fire(self) -> None:
        self.assertFalse(_cue_hit(
            "security is everyones job here. we track threats in the risk register",
            "secure-gate", SEC_CUE))

    def test_security_threats_across_lines_does_not_fire(self) -> None:
        self.assertFalse(_cue_hit(
            "security review notes\nknown threats are listed below",
            "secure-gate", SEC_CUE))

    def test_security_threats_beyond_span_does_not_fire(self) -> None:
        text = ("security posture across the whole estate and all of its services "
                "and data flows and access paths needs work before threats are assessed")
        self.assertFalse(_cue_hit(text, "secure-gate", SEC_CUE))


if __name__ == "__main__":
    unittest.main()
