# Phase 45 — multi-workbook observability

Goal: what phase 44 binds (one subcommand, K workbooks) is visible end to end: events, reducer, run-tree, trace, and the live Omp UI.

## Contract
- `dispatch_events`: envelope gains `workbooks` (ordered list, 1..`MAX_WORKBOOKS`, each validated like `workbook`; an unsafe entry drops the whole event). Reducer units always carry `workbooks` (bound list, else the singular as a one-item list for old logs, else empty).
- `dispatch_runtree.build_tree`: K == 1 keeps `unit:<id>/workbook`; K > 1 yields `unit:<id>/workbook/<i>` (1-based, in order) under the subcommand node.
- `dispatch_trace`: unit view gains `workbooks`; `workbook_verbatim` needs one brief per workbook, each carrying its own workbook verbatim and no other (siblings included); `distinct_workbooks` counts every claimed path; a manifest whose `workbook` and `workbooks` disagree is a problem.
- Single-workbook output unchanged; historical logs and manifests keep working.

## Evidence
- `tests/test_multiwb_observability.py` (10 tests, real dispatcher output, 5x5 case). Five mutants killed.
- Existing key-set/shape pins in `tests/test_dispatch_events.py` updated for the new key.
- Real headless browser against the Tornado `/ui`: 5 units, 16 workbook nodes in order, node selection and detail box correct.

## Not done (recorded)
- No per-workbook step events or per-workbook status: one run and one verdict cover the unit, so workbook nodes carry the unit's status.
