# Phase 40 — Closeout: CONTEXT

## Goal
Audit every v9 criterion to evidence, sync the Linear/Notion rows of the
tracking graph, and record milestone v9 "Dispatch visibility" complete.

## Decisions carried (owner HITL, 2026-12-16)
- Fan-out failure is collect-all across units; chains inside a subcommand stay
  fail-fast. Evidence: real drill (one refused unit, two done).
- Merge gate: Muse/ultrathink-ship 5/5 + green `foundation`; driver auto-merge.
- Event transport: local JSONL log at `.gsd/_events/<run_id>.jsonl`.
- Linear is authoritative over Notion for tracker status.

## Facts ledger (verified this phase)
- No Linear parent exists for v9 itself; tracking is the ultrathink graph
  `ut-eb89e1203e-1ead209f` (Linear SPE-50626..50655 + 63 sub-issues, Notion
  Task `438bc1a0c7ae81e8a399f7b483055d45`). No rows or issues were created.
- Local full-suite runs show 2 import errors (`test_core_app`,
  `test_checkpoint_http`: `tornado` not installed in this sandbox); both files
  are untouched by v9 and CI installs requirements.

## Open item carried to the owner (not implemented)
- The v9 decision "silent fallback / prefix matching follows warn-then-error"
  has no implementing phase in the v9 roadmap and no code path: runner
  `_first_token_hit` is exact-name only, and an unknown first token routes
  autonomously by documented design. Recorded as a gap in AUDIT.md.

## Poteto principles applied
- Prove against the real artifact: the audit cites a real 5-unit
  `fanout_dispatch dispatch` + `join` drill (drill/), not fixtures.
- Smallest change: closeout is docs + one test-literal split; no behaviour
  change.
