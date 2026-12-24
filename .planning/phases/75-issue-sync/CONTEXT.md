# Phase 75 context: Linear -> Notion issue sync engine (v18)

Closes the v17 closeout gap "Linear->Notion sync engine" (AUDIT row 11).

## Decisions (data shape first)

- Injected clients only (no network code, no transport import): linear and
  notion clients expose lookup(key), create(key, payload), update(remote_id,
  payload), read(remote_id).
- State at `.gsd/_issuesync/state.json`: milestone and phase ids, correlation
  tokens, pending sync queue, divergences log.
- Correlation token `gsd-poteto:<milestone>` / `gsd-poteto:<milestone>:<phase>`
  is written into a managed field; lookup by token adopts an orphaned remote
  record before create (idempotent resume). Notion key is the Linear identifier.
- Managed-field allowlist is deny-by-default: LINEAR_MANAGED_FIELDS /
  NOTION_MANAGED_FIELDS; validate_managed refuses unknown keys. Human-authored
  fields, comments and attachments are never written.
- Status mapping: not_started -> not-started, in_progress/verifying ->
  in-progress, blocked_hitl -> blocked, verification_failed ->
  verification-failed, complete -> complete; blocked and verification-failed
  carry blocked_reason.
- Linear is the source of truth: a Notion Status divergence is logged and then
  overwritten with the Linear value.
- Degradation: RateLimited/Unavailable retried (max_tries, injected sleep
  backoff 0.5*2^n capped 8s) then queued in state.pending; phase work continues.
  Notion outage queues a pending mirror and logs a divergence; exit 3 (degraded).
- Exit codes: 0 ok, 1 findings, 2 usage, 3 degraded.

## Verification posture

Unit tests with fake clients: validation, status mapping, create-then-rerun
zero creates, adopt orphan, 429 retry/pending, Notion outage, human fields
preserved, conflict resolution, blocking reasons, CLI dry-run/status and
--self-test.
