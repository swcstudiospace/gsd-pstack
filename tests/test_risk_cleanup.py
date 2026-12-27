"""R-11/R-14 destructive-cleanup fixtures (design-n7 R-11; AC-RISK-11).

Proves the P33 errata mechanism BEFORE P33 touches real files: a narrow
transform over TEMP copies of ROADMAP/STATE-shaped fixtures may change
only the live lines enumerated in design-n5 SS4 ("Stale-line cleanup
scope"), must leave the frozen decision blocks (STATE decisions 25f/26e,
"pending merge at time of writing" was honest when written) byte-identical,
and may only APPEND one dated errata line after each frozen block. Any
proposed diff touching a non-enumerated line, a frozen block, or the
out-of-scope Phase-27 double entry (ROADMAP:322-329 in the real file,
own HITL) is refused by the scope guard.

The enumeration below is encoded as DATA from the design-n5 SS4 table:
ROADMAP phase-20/24 pending parentheticals (+ the v5 closeout-note tail
at ROADMAP:290-291), STATE header lines 3-6, and the STATE:237 dangling
ref. Line identity in fixtures is by exact content marker, not absolute
line number, so temp copies with shifted numbering stay faithful.

Offline/tempfile only; the real .planning/ROADMAP.md and STATE.md are
never read or written here.
Run: python3 -m unittest tests.test_risk_cleanup
"""

import difflib
import tempfile
import unittest
from pathlib import Path

ERRATA_PREFIX = "    Errata (P33, superseding note only):"
ERRATA_LINE = ERRATA_PREFIX + " closeout PR merged; see live header lines. Frozen text above unchanged."

# --- design-n5 SS4 enumeration, encoded as data ---------------------------
# (file, content marker on the defective live line, SS4 fix description)
ENUMERATED_LIVE_LINES = [
    (
        "ROADMAP.md",
        "(pending merge at time of writing; v5 recorded",
        "ROADMAP.md:277 phase 20: drop pending parenthetical; cite merged closeout PR",
    ),
    (
        "ROADMAP.md",
        "The closeout PR is pending",
        "ROADMAP.md:290-291 v5 closeout note: replace pending tail with merged record",
    ),
    (
        "ROADMAP.md",
        "merge at time of writing — not yet merged.",
        "ROADMAP.md:290-291 v5 closeout note (wrapped second line)",
    ),
    (
        "ROADMAP.md",
        "(pending merge at time of writing; v6 recorded",
        "ROADMAP.md:306 phase 24: drop pending parenthetical",
    ),
    ("STATE.md", "this closeout PR pending — see decision 26", "STATE.md:3 v6 clause: pending -> merged (PR #59)"),
    (
        "STATE.md",
        "v6 closeout on `feat/core-v6-closeout`",
        "STATE.md:4 session anchor: update off stale closeout branch",
    ),
    ("STATE.md", "PRs #1–#59 merged", "STATE.md:5 status range: extend through PR #62"),
    (
        "STATE.md",
        "- Branch: `feat/core-v6-closeout` (this closeout PR)",
        "STATE.md:6 branch line: update off stale closeout branch",
    ),
    ("STATE.md", ".planning/phases/08-tests-ts/SUMMARY.md", "STATE.md:237 dangling ref: correct to 08-01-SUMMARY.md"),
]

# Frozen-history blocks (design-n5 SS4): never rewritten; errata appended only.
FROZEN_25F = """    (f) Phase 20 / this PR: this closeout PR records v5
    complete through PR #53 merged; the closeout PR itself is
    pending merge at time of writing (stated honestly — it is
    not yet merged, and no gate result for it is claimed in
    this record)."""

FROZEN_26E = """    (e) Phase 24 / this PR: this closeout PR records v6 complete
    through PR #58 merged; the closeout PR itself is pending
    merge at time of writing (stated honestly — it is not yet
    merged, and no gate result for it is claimed in this record)."""

FROZEN_BLOCKS = (FROZEN_25F, FROZEN_26E)

# --- Temp-copy fixtures, shaped on the real lines (never the real files) --
ROADMAP_FIXTURE = """# ROADMAP — fixture copy

## Milestone v5: Core

Progress:
- [x] Phase 20: Gates / PR / merge / audit closeout — this closeout PR (pending merge at time of writing; v5 recorded complete through PR #53 merged, see STATE decision 25)

v5 closeout note: phases 16-19 landed via PRs #51-#53. The closeout PR is pending
merge at time of writing — not yet merged.

## Milestone v6: Subcommands (phases 21-24)

Progress:
- [x] Phase 21: Milestone v6 specification (PR #56, merged `a0e54be`)
- [x] Phase 24: Gates / PR / merge / audit closeout — this closeout PR (pending merge at time of writing; v6 recorded complete through PR #58 merged, see STATE decision 26)

## Programme: Muse provider (phases 25-28) — IN PROGRESS, BLOCKED

Progress:
- [x] Phase 27 (interim): pre-freeze extension skeleton (PR #61, merged `b7ece4a`)
- [ ] Phase 26: Logged-in capture + protocol freeze — BLOCKED
- [ ] Phase 27 (live): real transport over the phase-26 freeze
"""

STATE_FIXTURE = (
    """# STATE — fixture copy

- Milestone: v6 "Subcommands" COMPLETE (phases 21-24; PRs #56-#58 merged + this closeout PR pending — see decision 26)
- Session anchor: v6 closeout on `feat/core-v6-closeout` off `main` @ `ad0d00b`
- Status: **v1-v6 COMPLETE — PRs #1–#59 merged**.
- Branch: `feat/core-v6-closeout` (this closeout PR); `main` protected (PR-only, see below)

- [x] Phase 8: TS-twin parity self-test green at join; see `.planning/phases/08-tests-ts/SUMMARY.md`.

## Decision 25 (v5 closeout)

"""
    + FROZEN_25F
    + """

## Decision 26 (v6 closeout)

"""
    + FROZEN_26E
    + "\n"
)

FIXTURES = {"ROADMAP.md": ROADMAP_FIXTURE, "STATE.md": STATE_FIXTURE}

# The narrow P33 transform: exactly the SS4 fixes, nothing else.
LIVE_FIXES = [
    (
        "ROADMAP.md",
        " — this closeout PR (pending merge at time of writing; v5 recorded complete through PR #53 merged, see STATE decision 25)",
        " — merged (v5 closeout PR; v5 recorded complete through PR #53 merged, see STATE decision 25)",
    ),
    (
        "ROADMAP.md",
        "The closeout PR is pending\nmerge at time of writing — not yet merged.",
        "The closeout PR merged (v5 closeout PR).",
    ),
    (
        "ROADMAP.md",
        " — this closeout PR (pending merge at time of writing; v6 recorded complete through PR #58 merged, see STATE decision 26)",
        " — merged (PR #59 `46e176b`; v6 recorded complete through PR #58 merged, see STATE decision 26)",
    ),
    (
        "STATE.md",
        "PRs #56-#58 merged + this closeout PR pending — see decision 26",
        "PRs #56-#58 merged + closeout PR #59 merged `46e176b` — see decision 26",
    ),
    (
        "STATE.md",
        "v6 closeout on `feat/core-v6-closeout` off `main` @ `ad0d00b`",
        "v6 closeout merged on `main` @ `46e176b`",
    ),
    ("STATE.md", "PRs #1–#59 merged", "PRs #1–#62 merged"),
    (
        "STATE.md",
        "- Branch: `feat/core-v6-closeout` (this closeout PR); `main` protected (PR-only, see below)",
        "- Branch: `main` (closeout merged; PR-only, see below)",
    ),
    ("STATE.md", ".planning/phases/08-tests-ts/SUMMARY.md", ".planning/phases/08-tests-ts/08-01-SUMMARY.md"),
]


class ScopeViolation(AssertionError):
    """Proposed cleanup diff escaped the design-n5 SS4 enumeration."""


def narrow_transform(file_label: str, text: str) -> str:
    """Apply only the enumerated SS4 fixes (+ errata appends for STATE)."""
    for label, old, new in LIVE_FIXES:
        if label != file_label:
            continue
        assert old in text, f"fixture drift: SS4 fix target absent in {label}: {old[:40]!r}"
        text = text.replace(old, new, 1)
    if file_label == "STATE.md":
        for block in FROZEN_BLOCKS:
            assert block in text
            text = text.replace(block, block + "\n" + ERRATA_LINE, 1)
    return text


def assert_diff_within_scope(file_label: str, original: str, proposed: str) -> set[str]:
    """Refuse any hunk outside the enumeration; return markers exercised.

    Changed/deleted original lines must carry an enumerated marker for
    this file. Pure insertions are allowed only as errata lines.
    """
    markers = [m for f, m, _ in ENUMERATED_LIVE_LINES if f == file_label]
    orig_lines = original.splitlines()
    new_lines = proposed.splitlines()
    matcher = difflib.SequenceMatcher(a=orig_lines, b=new_lines, autojunk=False)
    exercised, offending = set(), []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        for line in orig_lines[i1:i2]:
            hits = [m for m in markers if m in line]
            if hits:
                exercised.update(hits)
            else:
                offending.append(line)
        if i1 == i2:  # pure insertion: errata appends only
            for line in new_lines[j1:j2]:
                if not line.startswith(ERRATA_PREFIX):
                    offending.append(line)
    if offending:
        named = "; ".join(repr(line) for line in offending)
        raise ScopeViolation(f"{file_label}: cleanup diff escapes design-n5 SS4 enumeration on lines: {named}")
    return exercised


class CleanupCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        for name, text in FIXTURES.items():
            (self.dir / name).write_text(text, encoding="utf-8")
        self.proposed = {
            name: narrow_transform(name, (self.dir / name).read_text(encoding="utf-8")) for name in FIXTURES
        }


class TestNarrowTransformWithinScope(CleanupCase):
    def test_diff_subset_of_enumerated_lines_and_covers_every_row(self) -> None:
        exercised = set()
        for name in FIXTURES:
            exercised |= assert_diff_within_scope(name, FIXTURES[name], self.proposed[name])
        all_markers = {m for _, m, _ in ENUMERATED_LIVE_LINES}
        # Every enumerated defect is actually fixed (completeness), and
        # nothing outside the enumeration changed (scope, via the guard).
        self.assertEqual(exercised, all_markers)

    def test_stale_defects_gone_from_live_lines(self) -> None:
        roadmap = self.proposed["ROADMAP.md"]
        self.assertNotIn("(pending merge", roadmap)
        self.assertNotIn("not yet merged", roadmap)
        self.assertIn("merged (PR #59 `46e176b`", roadmap)
        state = self.proposed["STATE.md"]
        self.assertIn("closeout PR #59 merged `46e176b`", state)
        self.assertIn("PRs #1–#62 merged", state)
        self.assertIn(".planning/phases/08-tests-ts/08-01-SUMMARY.md", state)
        self.assertNotIn("08-tests-ts/SUMMARY.md", state)

    def test_temp_originals_untouched_by_transform(self) -> None:
        for name, text in FIXTURES.items():
            self.assertEqual((self.dir / name).read_text(encoding="utf-8"), text)


class TestFrozenBlocks(CleanupCase):
    def test_frozen_blocks_byte_identical(self) -> None:
        for block in FROZEN_BLOCKS:
            self.assertIn(block, FIXTURES["STATE.md"])
            self.assertIn(block, self.proposed["STATE.md"])
            # Line-for-line identical, not merely substring-present.
            self.assertEqual(
                list(block.splitlines()),
                [line for line in self.proposed["STATE.md"].splitlines() if line in block.splitlines()],
            )

    def test_errata_appended_once_per_frozen_block(self) -> None:
        self.assertEqual(FIXTURES["STATE.md"].count(ERRATA_PREFIX), 0)
        self.assertEqual(self.proposed["STATE.md"].count(ERRATA_PREFIX), 2)
        for block in FROZEN_BLOCKS:
            self.assertIn(block + "\n" + ERRATA_LINE, self.proposed["STATE.md"])


class TestScopeRefusals(CleanupCase):
    def test_variant_editing_frozen_block_refused(self) -> None:
        variant = FIXTURES["STATE.md"].replace(
            "pending merge at time of writing (stated honestly — it is\n"
            "    not yet merged, and no gate result for it is claimed in\n"
            "    this record).",
            "merged (stated honestly — it is\n"
            "    not yet merged, and no gate result for it is claimed in\n"
            "    this record).",
            1,
        )
        self.assertNotIn(FROZEN_25F, variant)  # sanity: variant really edits frozen text
        with self.assertRaises(ScopeViolation) as ctx:
            assert_diff_within_scope("STATE.md", FIXTURES["STATE.md"], variant)
        self.assertIn("stated honestly", str(ctx.exception))

    def test_variant_touching_out_of_scope_phase27_refused(self) -> None:
        variant = FIXTURES["ROADMAP.md"].replace(
            "- [x] Phase 27 (interim): pre-freeze extension skeleton (PR #61, merged `b7ece4a`)",
            "- [ ] Phase 27 (interim): pre-freeze extension skeleton (PR #61, merged `b7ece4a`)",
        )
        with self.assertRaises(ScopeViolation) as ctx:
            assert_diff_within_scope("ROADMAP.md", FIXTURES["ROADMAP.md"], variant)
        self.assertIn("Phase 27 (interim)", str(ctx.exception))

    def test_variant_touching_non_enumerated_live_line_refused(self) -> None:
        variant = FIXTURES["ROADMAP.md"].replace(
            "- [x] Phase 21: Milestone v6 specification (PR #56, merged `a0e54be`)",
            "- [ ] Phase 21: Milestone v6 specification (PR #56, merged `a0e54be`)",
        )
        with self.assertRaises(ScopeViolation) as ctx:
            assert_diff_within_scope("ROADMAP.md", FIXTURES["ROADMAP.md"], variant)
        self.assertIn("Phase 21", str(ctx.exception))

    def test_unapproved_insertion_refused(self) -> None:
        variant = FIXTURES["STATE.md"] + "\nA brand-new closing claim.\n"
        with self.assertRaises(ScopeViolation):
            assert_diff_within_scope("STATE.md", FIXTURES["STATE.md"], variant)


if __name__ == "__main__":
    unittest.main()
