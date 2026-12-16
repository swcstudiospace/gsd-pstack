# Phase 40 — PLAN

1. Re-verify the merged head (`f537bd4`): targeted tests, all self-tests,
   catalog_lint, single-writer scan, quality gates.
2. AUDIT.md: map every v9 criterion and owner decision to evidence; list gaps.
3. Tracker sync (existing rows only): Linear node issues + Notion Task row from
   the audit; statuses move only for work that merged.
4. STATE decision 32 + Tracking (v9) + landing record; ROADMAP v9 checked;
   CHANGELOG v9 closeout line.
5. One PR; Muse 5/5 + green `foundation`; driver auto-merge.

## Verification (phase exit)
- `python3 -m unittest tests.test_dispatch_events tests.test_dispatch_runtree tests.test_dispatch_trace tests.test_fanout_dispatch`
- `--self-test` of the four dispatch scripts; `catalog_lint.py --repo .`;
  `run_record.py scan`; `quality_gate.py secrets|links|yaml` (run AFTER commit:
  the secrets gate scans tracked files).
