# Phase 76 context: HITL queue persistence (v18)

Closes the v17 closeout gap "HITL queue persistence" (AUDIT row 11).

## Decisions (data shape first)

- Append-only JSONL at `.gsd/_hitl/queue.jsonl`, flock-guarded, records:
  question, answer, pause.
- question: key (sha256[:16] over scope + normalized statement + sorted option
  keys), scope (`phase:<k>` or `milestone:<k>`), statement, context, options
  [{key,label,consequence}], recommended, blocking, created_at.
- answer: key, option, answered_at, source ("human" only - autonomous answers
  refused), immutability: same option idempotent, different option conflict.
- pause: scope, point, pending_keys (sorted open keys), created_at. resume
  returns the latest pause point plus answers once every pending key is
  answered; exit 3 while questions remain open, 0 once resumable.
- Batched dedupe: enqueue_batch validates all first (atomic, nothing appended on
  any finding), dedupes within batch and against existing by key.
- Exit codes: 0 ok, 1 findings, 2 usage/corrupt store, 3 blocked.

## Verification posture

Unit tests for validation, key determinism, dedupe, atomic batch, answer
semantics, pause/resume transitions, persistence and malformed store, CLI exit
codes and --self-test.
