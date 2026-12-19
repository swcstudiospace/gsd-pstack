# Phase 32 context: corpus completion, guards and integration gate (v7)

Goal: complete the routing corpus, promote xfails, add a roadmap guard and the
pure `integration_gate.py`, and harden runner concurrency.

## Evidence
- PR #67, merged `29680ea`.
- Corpus: synonym patterns py+ts identical; ship/security/plan xfails promoted
  (programme-brief stays xfail); 71 per-tool negatives, 4 parked ties, 10
  first-token cases.
- `roadmap_crud.py` refuses writes when Progress phases exist outside the
  heading model (list unaffected).
- Runner: same-tool non-terminal refusal, O_EXCL record creation, flock
  active-claim (single winner proven cross-process).
- `integration_gate.py` (new, pure/no-transport): projection reader with
  secret refuse, `hitl-validate`, SHA-bound `merge-gate` (P1-P5, flake
  surfacing); CI guard 29 -> 30.
