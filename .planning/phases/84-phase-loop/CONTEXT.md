# Phase 84 context: phase-loop attachment dispatch (v20)

Closes the v17-planner Wave 5 component "phase-loop attachment dispatch +
worker failure classification": attachments at the four invocation points
(`pre-discuss`, `post-plan`, `post-execute`, `phase-audit`) in phase order,
one worker per phase step, and bounded worker-failure routing.

## Decisions (data shape first)

- `dispatch_point(root, point, goal=, phase=, subcommand=, runner=)` returns
  `(exit_code, payload)`; payload has `status`, `attachments` (records with
  subcommand, entry_ids, skills, workbooks, verification_participating,
  failure_policy, run_status, exit_code, status, reason), `skipped` (lower
  precedence entries + reasons).
- No manifest -> `no_manifest` exit 0 (empty-registry regression); no entry at
  the point -> `not_attached` with `reason: no_entry_at_point`.
- Verification-participating failure -> `verification_failed` exit 5 (never
  downgraded); `failure_policy: degrade` non-verification failure -> `degraded`
  reason, `partial` status, exit 0.
- Worker failures: `classify_worker_failure` + `route_worker_failure` via
  core_contract; `run_with_retry` retries transient only, bounded by
  max_attempts 3 and BACKOFF_SECONDS (1, 2, 4).
- Exit codes mirror skill_chains: 0/1/2/3/4/5/6.

## Evidence
- `omp-plugin/scripts/phase_loop.py`, `tests/test_phase_loop.py` (28 tests),
  `docs/core/PHASE-LOOP.md`, CI `--self-test`.
