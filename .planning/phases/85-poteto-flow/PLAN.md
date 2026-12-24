# Phase 85 plan: single-entrypoint flow

1. Write `omp-plugin/scripts/poteto_flow.py`: discover_phases, phase_key,
   load/save state (atomic), sync_items, `_run_phase` state machine, `run`,
   `status`, CLI (`status`, `run`, `--self-test`).
2. Write `tests/test_poteto_flow.py`: happy path, double-run idempotency,
   noop, preflight failure, unverified, blocked -> answer -> resume, stays
   blocked, attachment order + invocation, verification-participating block,
   cycle preflight finding, merge refused + retry, worker failure classes
   (transient bounded, deterministic, blocked_on_human), degradation (linear,
   notion, degrade attachment, not_attached), crash/resume (worker crash,
   crash after sync, lost sync state adoption), secret canary, CLI.
3. Run tests, self-test, `code_quality.py`; wire CI.
