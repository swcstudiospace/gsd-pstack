# Phase 77 context: PR/merge module + manifest chains (v18)

Closes the v17 closeout gaps "PR/merge module" and "chain supported but empty in
the shipped manifest" (AUDIT row 11 and section C).

## Decisions (data shape first)

- Pure evaluator bound to the exact head SHA: required checks green on head SHA
  (or the Muse check excluded by a valid bypass), Muse 5/5 armed record on the
  same head SHA with no open comments, HITL queue empty, PR mergeable
  (CONFLICTING/DIRTY refused). Every failed rule becomes a named blocker.
- Bypass: `required-check-exclusion` dict (type, check=MUSE_CHECK, scope
  `branch:<head_ref>`, authorised_by, recorded_at, reason). Strict validation;
  absent or mistyped bypass never weakens the gate.
- Branch name deterministic: `feat/<milestone>-<phase>`.
- PR body renders Summary, Linked issues (Fixes <Linear>), Verification
  evidence ids, HITL answers, Review (Muse 5/5 or the recorded bypass), Known
  gaps; token-like strings redacted; deterministic bytes.
- State `.gsd/_pr/<phase>.json`, audit `.gsd/_pr/audit.jsonl`; ensure_pr adopts
  an existing PR by head branch before creating (idempotent resume).
- merge_pr relaxes the Muse required check through the injected guard only for
  the merge window, restores it in `finally`, verifies the snapshot is
  identical (restore_ok), and records bypass + restore in the audit trail.
- Manifest chains: `execute-wave -> plan-forge`, `review-fix ->
  code-review-deep`, `ci-ship -> review-fix` (depth 2 <= max_depth 3).
- Exit codes: 0 ok/eligible, 1 refused/findings, 2 usage.

## Verification posture

Unit tests for branch, evaluate (each blocker), bypass validation, body render
and redaction, ensure_pr idempotency, merge_pr happy/refused/bypass/restore on
exception, CLI and --self-test; real manifest chain expansion test.
