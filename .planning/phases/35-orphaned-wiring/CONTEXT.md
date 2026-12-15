# Phase 35 — Orphaned-tool wiring — CONTEXT

## Goal

The six prior-session tools (built 2026-12-15, tests green in the
1579-test baseline, unregistered) become registered, documented,
CI-guarded Core tools with corpus positives. Registry 71 → 77.

## Decisions (grey areas auto-resolved per v8 commissioning)

- **D1 — land as-is, no rewrite** (v8 D2, Poteto smallest change):
  the tools pass their own tests; the wiring adds registry entries,
  doc rows, CI guards, corpus cases — not behavior changes.
- **D2 — `suite_entry: null` for all six** (v6 precedent): they are
  script-backed tools scored by registry cues, not router entries.
  No trio/TS change; twin parity stays 33.
- **D3 — one missing test suite authored**: `lifecycle_next.py` had
  no unittest file (5 test files for 6 scripts). Phase 35 authors
  `tests/test_lifecycle_next.py` (dispatched worker, disjoint write
  scope) so every artefact leg resolves. The other five suites land
  verbatim from the prior session.
- **D4 — count pins follow the registry in the same PR** (corpus
  contract): 71 → 77 in test_selection_corpus, test_tool_registry,
  test_catalogue_conformance, test_ralph_milestone_tool; the
  negative set regenerates from the live registry (one per tool,
  registry order).
- **D5 — canonical positives with margin ≥ 2** (v8 AC-WIRE-2):
  phrases verified against the live scorer before landing
  (workbook-sync 7, cursor-brief 5, lifecycle-next 7 vs lifecycle 5,
  poteto-explain 9, review-gate 9, sync-ledger 7).

## Constraints

v8 CONTEXT §5 (this repo only; submodules read-only; stdlib
canonical; no new user syntax; deterministic isolated tests).
