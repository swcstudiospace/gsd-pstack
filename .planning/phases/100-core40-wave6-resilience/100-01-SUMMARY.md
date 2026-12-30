---
phase: "100"
plan: "01"
status: executed in scratch clone /data/administrator/scratch/core40-w6 on Texas (Realm OFF by owner ruling 2026-12-31; canonical tree read-only); merge = this PR (programme P-SPE-33 Core 40, Wave 6)
---

# Phase 100: Core 40 Wave 6 — Resilience & Scale (part 1: F16 + F17) — SUMMARY

## Landed enhancements

- F17 Circuit breakers on tool calls (`omp-plugin/scripts/circuit_breaker.py`):
  closed/open/half-open breaker with an injectable clock and a full cycle
  log. Fault-injection exercise: 3 consecutive failures trip the breaker
  open, calls are refused without reaching the tool, the half-open trial
  fails and re-opens, then succeeds and closes. Cycle:
  closed→open→half-open→open→half-open→closed.
- F16 Backpressure + fair queueing (`omp-plugin/scripts/fair_queue.py`):
  per-programme bounded queues (over-capacity submissions refused with
  BackpressureError, counted; a full queue never blocks a peer) served by
  weighted round robin. Load test: 4 programmes × 200 tasks, bursts over
  capacity refused and retried under the backpressure contract, all tasks
  served, fairness measured — max deviation 0.0 from weighted fair share
  (bound 0.05), Jain index 1.0; weighted window (3:1) serves exactly 30/10.

## Evidence

- Self-tests: circuit_breaker 10/10, fair_queue 11/11 checks OK.
- Unit tests: tests/test_circuit_breaker.py (4) + tests/test_fair_queue.py
  (5) OK; run_record single-writer scan OK; ruff + strict mypy clean on
  the new files.
- Live exercises filed in the wave record
  (~/workspace/programmes/core-40/wave6-resumption-record.md): breaker
  cycle log JSON, load-test fairness report JSON.
