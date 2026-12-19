# Phase 74 context: Agentic Verification gate state machine (v18)

Closes the v17 closeout gap "Agentic Verification gate state machine" (AUDIT
row 11). Core purpose: Agentic Verification as a first-class gate, callable
from a single slash command.

## Decisions (data shape first)

- State per phase at `.gsd/_verify/<phase_key>.json` (Core-owned, like
  `_pool`, `_fabric`, `_sync`): schema_version, phase_key, milestone_key,
  executor_identity, status, budget, changed_files, claims, evidence, hitl,
  notes.
- Claims are declarative: claim_id, kind (checks_pass |
  artifacts_exist_and_match | acceptance_criteria_hold), statement, verifier_ref,
  verifier_kind (command | artifact_inspection | skill | workbook | human),
  fatal, expected, optional depends_on/timeout_seconds/independent.
- Evidence is append-only with `evidence_id = VE-<phase>-<claim>-a<attempt>`
  and `phase_digest` over milestone/phase keys, CONTEXT.md digest, sorted PLAN
  digests and claimed changed-file digests; stale evidence cannot satisfy the
  gate after plan/context change.
- State machine: not_started -> in_progress -> verifying -> complete, with
  blocked_hitl and verification_failed side states; resume moves back to
  verifying.
- Independence is a data constraint: verifier_identity must differ from
  executor_identity (worker self-assertion is refused).
- Transient failures retry up to budget (default 3) with bounded backoff;
  deterministic/unverifiable/blocked_on_human/escalation append one batched
  HITL question per phase with failing evidence ids and logical refs.
- Exit codes: 0 ok, 1 findings, 2 usage, 3 blocked on HITL, 5 verification
  failed.

## Verification posture

Stdlib only; unit tests for claim validation, gate gating, digest staleness,
retry budget, escalation, resume, idempotent record, non-fatal partial,
CLI exit codes and --self-test; `code_quality.py` AST gate.
