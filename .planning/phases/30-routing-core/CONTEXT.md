# Phase 30 context: routing core (v7)

Goal: solidify autonomous routing — the `watch-pr` suite entry and tool,
first-token explicit parsing, single-+5 scoring, the canonical selection log
and `--dry-run`.

## Evidence
- PR #65, merged `1c222da`; registry 62 -> 63.
- `watch-pr` sole leg `babysit.md`; `ci-ship` trimmed to `shipping.md`.
- `runner.py`: first-token parser, `--tool` precedence, single-+5, `--dry-run`
  zero-mutation including parked, `selection.workbook` sole leg.
- `suite_route.py` canonical 15-key v2 selection log + tolerant reader; TS twin
  `watch-pr` parity.
