# Phase 52 — join evidence: workbooks + per-workbook steps through events, run-tree, trace

Motivation: v10 audit gap 2 (workbook nodes show the unit status only) and a live defect
found while scoping: `fanout_dispatch.join` emits `unit.*` events with `workbook` only, so
for K>1 units `workbooks` is null in join events (the reducer only knows the list because
`unit.bound` carried it). This phase carries the multi-workbook list and the per-workbook
verification results through the event log so the run-tree shows which workbook failed.

Contract:
- Envelope gains an optional `steps` key, present only when non-null: a list of
  `{"workbook": <repo-relative path>, "ok": <bool>}` in workbook order, 1..MAX_WORKBOOKS.
  The emitter validates it strictly (invalid drops the event); the reader degrades an
  invalid steps list to None; the reducer stores `"steps"` on the unit (`None` or list).
  Events without steps stay byte-identical to today (so K==1 is unchanged).
- `join` passes `workbooks` (only when K>1) in the event identity and passes `steps`
  (workbook+ok only) on `unit.succeeded` / `unit.failed` emitted after verification for
  K>1 units (not on `unit.started` or pre-verification refusals).
- `dispatch_runtree` workbook node status: when the unit's steps align with the workbook
  list (same length, same workbook strings, bool ok), node status = succeeded|failed by
  ok; otherwise fall back to unit status. K==1 node id/status unchanged.
- `dispatch_trace` gains invariant `steps_consistent`: when a bound unit has steps in the
  reduced event model, they must align with the manifest workbooks (length, order, paths),
  never appear on K==1 units, and agree with the reduced unit status (succeeded => all ok,
  failed => at least one not ok). Absent steps (old logs, pre-verification refusals) pass.
