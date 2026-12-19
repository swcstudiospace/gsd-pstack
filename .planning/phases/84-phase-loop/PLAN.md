# Phase 84 plan: phase-loop attachment dispatch

1. Write `omp-plugin/scripts/phase_loop.py`: `dispatch_point`, `dispatch_phase`,
   `step_report` (one worker per step), `classify_worker_failure`,
   `route_worker_failure`, `run_with_retry`, CLI (`points`, `dispatch`,
   `dispatch-phase`, `classify`, `--self-test`).
2. Write `tests/test_phase_loop.py`: invoke/not_attached/skipped/no_manifest/
   invalid manifest, verification-participating gate failure, degrade partial,
   skill failure, usage; phase aggregation, worst code propagation; failure
   classification routing; retry bounds/backoff/no retry for deterministic and
   config; CLI.
3. Run `--self-test`, tests, `code_quality.py`; wire CI py_compile + self-test.
