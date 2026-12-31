"""Boundary tests for the bounded-span suite cues (PR #331).

PR #29 finding F-3 (minor, correctness) held that the plan-forge cue
\\bforge\\b.*\\bplan\\b and the secure-gate cue
\\b(security|auth)\\b.*\\b(vulnerabilit\\w*|threats?)\\b matched across
unbounded spans, firing on incidental cross-sentence mentions. The fix
bounds both spans to a single line and sentence ([^\\n.!?;:]*) in
suite_route.py, its TS twin and the Rust workbook table — with no
length cap, so a long same-sentence phrasing keeps its cue (PR #331
round-2 F-1/F-2: the cap dropped previously-matching prompts), and
stops at every sentence terminator (PR #331 round-7 F-4).

These tests pin the boundary behaviour in both directions: intended
phrasings fire at any same-sentence length; cross-sentence and
cross-line incidental mentions do not. The three implementations'
pattern text is asserted identical, and when GSD_RUST is set the Rust
engine's --explain output is compared byte-for-byte with the Python
router's on every boundary text (the convention tests.test_rust_parity
uses).

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "suite_route.py"
TS_TABLE = REPO_ROOT / "omp-plugin" / "scripts" / "suite_route.ts"
RS_TABLE = REPO_ROOT / "rust" / "gsd" / "src" / "workbook_table.rs"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("suite_route_bounds_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


suite_route = _load()

FORGE_CUE = r"\bforge\b[^\n.!?;:]*\bplan\b"
SEC_CUE = r"\b(security|auth)\b[^\n.!?;:]*\b(vulnerabilit\w*|threats?)\b"

BOUNDARY_TEXTS = (
    "forge a plan for the new feature",
    "the forge is where the smith works. our plan is to ship on friday",
    "forge the new component\nplan the rollout afterwards",
    (
        "forge ahead with the migration of the legacy billing platform "
        "and every one of its tangled dependencies before we plan the rollout"
    ),
    "run a security audit of the auth flow, check for vulnerabilities and threats",
    "security is everyones job here. we track threats in the risk register",
    "security review notes\nknown threats are listed below",
    (
        "security posture across the whole estate and all of its services "
        "and data flows and access paths needs work before threats are assessed"
    ),
    "is the forge hot? plan the rollout for tomorrow",
    "the forge is lit! plan the next phase now",
    "security done? threats remain on the register",
    "auth shipped! vulnerabilities are tracked elsewhere",
    "forge the component; plan the rollout",
    "security review: threats below",
)


def _cue_hit(text: str, entry: str, cue: str) -> bool:
    return any(pat.pattern == cue for pat, _w, _m in suite_route.entry_hits(text, entry))


class TestBoundedSpanCues(unittest.TestCase):
    def test_forge_plan_within_span_fires(self) -> None:
        self.assertTrue(_cue_hit(BOUNDARY_TEXTS[0], "plan-forge", FORGE_CUE))

    def test_forge_plan_across_sentences_does_not_fire(self) -> None:
        self.assertFalse(_cue_hit(BOUNDARY_TEXTS[1], "plan-forge", FORGE_CUE))

    def test_forge_plan_across_lines_does_not_fire(self) -> None:
        self.assertFalse(_cue_hit(BOUNDARY_TEXTS[2], "plan-forge", FORGE_CUE))

    def test_forge_plan_long_same_sentence_still_fires(self) -> None:
        self.assertTrue(_cue_hit(BOUNDARY_TEXTS[3], "plan-forge", FORGE_CUE))

    def test_security_vulnerabilities_within_span_fires(self) -> None:
        self.assertTrue(_cue_hit(BOUNDARY_TEXTS[4], "secure-gate", SEC_CUE))

    def test_security_threats_across_sentences_does_not_fire(self) -> None:
        self.assertFalse(_cue_hit(BOUNDARY_TEXTS[5], "secure-gate", SEC_CUE))

    def test_security_threats_across_lines_does_not_fire(self) -> None:
        self.assertFalse(_cue_hit(BOUNDARY_TEXTS[6], "secure-gate", SEC_CUE))

    def test_security_threats_long_same_sentence_still_fires(self) -> None:
        self.assertTrue(_cue_hit(BOUNDARY_TEXTS[7], "secure-gate", SEC_CUE))

    def test_forge_plan_across_question_mark_does_not_fire(self) -> None:
        self.assertFalse(_cue_hit(BOUNDARY_TEXTS[8], "plan-forge", FORGE_CUE))

    def test_forge_plan_across_exclamation_does_not_fire(self) -> None:
        self.assertFalse(_cue_hit(BOUNDARY_TEXTS[9], "plan-forge", FORGE_CUE))

    def test_security_threats_across_question_mark_does_not_fire(self) -> None:
        self.assertFalse(_cue_hit(BOUNDARY_TEXTS[10], "secure-gate", SEC_CUE))

    def test_security_vulnerabilities_across_exclamation_does_not_fire(self) -> None:
        self.assertFalse(_cue_hit(BOUNDARY_TEXTS[11], "secure-gate", SEC_CUE))

    def test_forge_plan_across_semicolon_does_not_fire(self) -> None:
        self.assertFalse(_cue_hit(BOUNDARY_TEXTS[12], "plan-forge", FORGE_CUE))

    def test_security_threats_across_colon_does_not_fire(self) -> None:
        self.assertFalse(_cue_hit(BOUNDARY_TEXTS[13], "secure-gate", SEC_CUE))


class TestCueParityAcrossImplementations(unittest.TestCase):
    """The two bounded cues must carry identical pattern text in the
    Python, TypeScript and Rust tables (source-level parity; the
    behavioural parity of the Rust engine is exercised below and by
    tests.test_rust_parity, and catalog_lint enforces the full
    Python/TS table parity in CI)."""

    def _unescape(self, text: str) -> str:
        return text.replace("\\\\", "\\")

    def test_cue_text_identical_in_all_three_tables(self) -> None:
        py = SCRIPT.read_text(encoding="utf-8")
        ts = self._unescape(TS_TABLE.read_text(encoding="utf-8"))
        rs = self._unescape(RS_TABLE.read_text(encoding="utf-8"))
        for cue in (FORGE_CUE, SEC_CUE):
            with self.subTest(cue=cue):
                self.assertIn(cue, py)
                self.assertIn(cue, ts)
                self.assertIn(cue, rs)


def _ts_runtime() -> list[str] | None:
    """A command that can execute suite_route.ts, or None.

    Bun runs the twin natively; Node needs type-stripping, which some
    builds lack — probe with --help before trusting it.
    """
    bun = shutil.which("bun")
    if bun:
        return [bun]
    node = shutil.which("node")
    if node:
        probe = subprocess.run(
            [node, "--experimental-strip-types", str(TS_TABLE), "--help"],
            capture_output=True,
        )
        if probe.returncode == 0:
            return [node, "--experimental-strip-types"]
    return None


@unittest.skipUnless(_ts_runtime(), "no TypeScript runtime (bun or node type-stripping) available")
class TestBoundedSpanTsParity(unittest.TestCase):
    """The TypeScript twin must route every boundary text exactly as
    the Python router does (entry and winning score)."""

    def test_boundary_texts_match_python(self) -> None:
        runtime = _ts_runtime()
        assert runtime is not None
        for text in BOUNDARY_TEXTS:
            with self.subTest(text=text):
                record = suite_route.route_with_selection(text)
                run = subprocess.run(
                    [*runtime, str(TS_TABLE), text, "--json"],
                    capture_output=True,
                    text=True,
                )
                payload = json.loads(run.stdout)
                self.assertEqual(payload["entry"], record["entry"])
                self.assertEqual(
                    payload["score"],
                    record["scores"][0]["score"] if record["scores"] else 0,
                )


@unittest.skipUnless(os.environ.get("GSD_RUST"), "GSD_RUST is not set")
class TestBoundedSpanRustParity(unittest.TestCase):
    """The Rust engine must route every boundary text exactly as the
    Python router does (same comparison as WorkbookSelectParity)."""

    def test_boundary_texts_match_python(self) -> None:
        binary = str(Path(os.environ["GSD_RUST"]).resolve())
        for text in BOUNDARY_TEXTS:
            with self.subTest(text=text):
                record = suite_route.route_with_selection(text)
                run = subprocess.run(
                    [binary, "workbook-select", "--explain", text],
                    capture_output=True,
                )
                self.assertEqual(
                    run.stdout.decode(),
                    json.dumps(record, ensure_ascii=False) + "\n",
                )
                self.assertEqual(
                    run.returncode,
                    0 if record["entry"] not in (None, "fallback") else 1,
                )


if __name__ == "__main__":
    unittest.main()
