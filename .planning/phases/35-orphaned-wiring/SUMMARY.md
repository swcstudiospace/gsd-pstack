# Phase 35 — Orphaned-tool wiring — SUMMARY

## What landed

Registry 71 → 77. The six prior-session tools are now registered,
documented, CI-guarded Core tools with corpus positives:

| Tool | Kind | Entry point | Artefact legs |
|---|---|---|---|
| workbook-sync | task | scripts/workbook_sync.py | script + tests/test_workbook_sync.py |
| cursor-brief | task | scripts/cursor_brief.py | script + tests/test_cursor_brief.py |
| lifecycle-next | gsd | scripts/lifecycle_next.py | script + tests/test_lifecycle_next.py |
| poteto-explain | task | scripts/poteto_explain.py | script + tests/test_poteto_explain.py |
| review-gate | task | scripts/review_gate.py | script + tests/test_review_gate.py |
| sync-ledger | task | scripts/sync_ledger.py | script + tests/test_sync_ledger.py |

All six: `suite_entry: null` (v6 precedent — cue-scored, not router
entries; no trio/TS change, twin parity stays 33), code entry points,
artefact legs that resolve, coverage `covered`.

## Changes

- `omp-plugin/registry/tools.json`: six entries appended (indent 2,
  sort_keys, ensure_ascii=False format preserved).
- `tests/test_selection_corpus.py`: six canonical positives
  (SINGLE_TASK_CASES), P35_ORPHAN_TOOLS tuple, positive-coverage +
  margin-≥2 tests, count pins 71 → 77; negatives regenerate per live
  registry (one per tool, registry order).
- `tests/test_tool_registry.py`, `tests/test_catalogue_conformance.py`,
  `tests/test_ralph_milestone_tool.py`: count pins 71 → 77 (+ names).
- `.github/workflows/ci.yml`: Core tools guard py_compile + --self-test
  for all six scripts.
- `omp-plugin/docs/command-suite.md`: six Core tools table rows.
- `tests/test_lifecycle_next.py`: NEW (77 tests) — the one orphaned
  tool without a unittest file; authored by a dispatched worker
  (disjoint write scope), covers observe/select/apply, the 8 states,
  validation, purity, integrity findings, CLI exit codes, --self-test.
- The six scripts + five prior-session test suites land verbatim.

## Verification (join)

- Full suite: **1670 tests OK** (8 skipped, 1 expected failure),
  venv with pinned tornado 6.4.1. Baseline was 1579; +14 corpus
  (6 positives + 6 regenerated negatives + 2 coverage) + 77
  lifecycle_next = 1670.
- `catalog_lint --repo .` exit 0: trio 31, TS parity 33, registry 77
  (33 suite-linked, 31 coupled entries claimed).
- Six `--self-test` exit 0.
- `quality_gate.py links` OK; `run_record.py scan` OK (single writer).
- Canonical positive margins (live scorer): workbook-sync 7,
  cursor-brief 5, lifecycle-next 7 (vs lifecycle 5, margin 2),
  poteto-explain 9, review-gate 9, sync-ledger 7 — all ≥ 2.

## AC mapping

- AC-WIRE-1 ✓ (six entries validate, legs resolve, catalog_lint 0).
- AC-WIRE-2 ✓ (six positives margin ≥ 2; frozen-22 + sole xfail unchanged).
- AC-WIRE-3 ✓ (CI compile + self-test for all six).
- AC-WIRE-4 ✓ (Core tools rows; no trio/TS change).
- AC-WIRE-5 ✓ (full suite green; single-writer scan green).

## Deviations

None. The one gap found at prep (lifecycle_next.py had no unittest
file) was closed by authoring tests/test_lifecycle_next.py (D3).
