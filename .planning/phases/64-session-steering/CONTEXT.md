# Phase 64 context: session steering (v15)

Goal: pure per-unit steering decisions over workpool plan + results + breaker
+ overrides — `omp-plugin/scripts/session_steer.py`: accept, retry on a fresh
worker, escalate to HITL, proceed, hold, skip, repin; failure-ratio and open
breaker halts; human overrides win over scoring but never over an open
breaker.

## Evidence
- PR #97; module `session_steer.py` (`steer`, `from-stack`, `explain`),
  decisions mirrored into the fabric (`--record`); tests + mutants.
