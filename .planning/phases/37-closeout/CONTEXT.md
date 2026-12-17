# Phase 37 — Closeout — CONTEXT

## Goal

Audit every v8 AC to evidence, verify the final head, sync trackers
live, record the milestone complete (STATE decision 31 + CHANGELOG +
ROADMAP closeout).

## Decisions

- **D1 — audit maps all ACs** (AC-CLOSE-1): AUDIT.md tables per AC group
  (COMMISSION/WIRE/FANOUT/TRACK/SHIP/CLOSE), each row evidence + verdict.
- **D2 — final-head verification** (AC-CLOSE-2): full suite green,
  catalog_lint 78, corpus frozen-22 + sole xfail unchanged, plan/dry-run
  drill re-run byte-identical (determinism proof; real-dispatch ids are
  time-minted by design, filed once as evidence).
- **D3 — H-4 live confirmation recorded** (AC-TRACK-3): sync-map.json
  h4_resume set to {recorded_by, recorded_at, note} citing the owner's
  explicit live-write instruction this run (decision 30c); v8 entities
  added with Linear IDs + PR refs. This enables sync_ledger live apply
  (projection stays default; no network code in the ledger).
- **D4 — trackers done**: Linear SPE-49929/49930 Done + parent summary;
  Notion v8 rows done.
- **D5 — merge gate unchanged**: Muse 5/5 incumbent + green foundation;
  one closeout PR; driver auto-merge.

## Constraints

v8 CONTEXT §5. sync-map live fields are parent-authored (orchestrator
acting on the owner's explicit instruction); the ledger itself stays
projection-first with an injected client.
