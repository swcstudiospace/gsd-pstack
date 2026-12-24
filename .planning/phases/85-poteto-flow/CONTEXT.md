# Phase 85 context: /gsd-poteto single-entrypoint flow (v20)

The v17-planner U9 remainder: one entrypoint that walks the outstanding
ROADMAP phases through preflight -> attachments -> worker -> verification gate
-> issue sync -> PR ensure + merge, with resumable state.

## Decisions (data shape first)

- Outstanding phases = unchecked `- [ ] Phase N` lines of ROADMAP.md, in
  roadmap order; `phase_key = N-slug` from the title.
- State: `.gsd/_flow/run.json` (atomic), schema 1, a record per phase with
  `status` (not_started|in_progress|blocked_hitl|verification_failed|
  worker_failed|complete), `points`, `worker`, `verification`, `sync`, `pr`,
  `merge`, `hitl_answers`, `blocked_reason`.
- Worker is a caller hook `work(phase) -> (exit_code, payload)`; all external
  clients are injected (no network code in the flow).
- Preflight fail-closed first (no mutation); no outstanding phase -> clean
  noop (exit 0, no state).
- Complete only on a passing verification gate for the current digest; no
  verify state -> verification_failed exit 5.
- blocked_hitl: enqueue + pause via hitl_queue; next run resumes via
  hitl_queue.resume + agentic_verify.resume and re-runs the worker.
- Merge refused -> retried next run (`_merge_pending`); ensure_pr adopts.
- Linear/Notion outage -> degraded (pending), work continues.
- `GSD_CANARY` env value scrubbed from persisted reasons/questions/PR body/goal.

## Evidence
- `omp-plugin/scripts/poteto_flow.py`, `tests/test_poteto_flow.py` (27 tests),
  `tests/test_v20_matrix.py` (7 tests), `docs/core/POTETO-FLOW.md`, CI.
