# Phase 32 plan

1. Corpus completion: synonym appends, xfail promotions, 71 negatives, 4
   parked ties, first-token cases.
2. Roadmap guard in `roadmap_crud.py` (set-difference, byte-identical refusal).
3. Runner concurrency guards (O_EXCL + flock).
4. New `integration_gate.py` (project / hitl-validate / merge-gate).
5. Evidence: PR #67 `29680ea`, CI guard 29 -> 30, risk fixtures green.
