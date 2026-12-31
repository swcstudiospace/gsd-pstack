---
phase: "100"
plan: "03"
status: executed in scratch clone /data/administrator/scratch/core40-w6 on Texas (Realm OFF by owner ruling 2026-12-31; canonical tree read-only); merge = this PR (programme P-SPE-33 Core 40, Wave 6)
---

# Phase 100: Core 40 Wave 6 — Resilience & Scale (part 3: F18) — SUMMARY

## Landed enhancement

- F18 Chaos drills (`omp-plugin/scripts/chaos_drills.py`): three
  deterministic, fixture-only injected-failure drills over the Wave 6
  resilience features —
  `killed-driver` (a running run is rediscovered from disk, recovered
  through the sanctioned transition path, sealed and replayed
  identically at every seam), `wedged-runner` (a timing-out tool is
  driven through the F17 circuit breaker: closed → open → half-open →
  closed, with calls refused while open), and `full-disk` (an F20 backup
  that cannot fit is refused before copying with no partial backup left
  behind; a subsequent backup restores clean against its manifest).
  The suite files a claim register accounting for all six Wave 6
  features (F11, F16, F17, F18, F20, F36) with drill evidence for each.

## Evidence

- Self-test: chaos_drills 5/5 checks OK (all drills pass, drill set and
  claim register complete, report deterministic across runs).
- Unit tests: tests/test_chaos_drills.py (11) OK — including the failure branches: run not rediscovered, backup unexpectedly succeeding, per-drill exception isolation, and the CLI entry points.
- Full drill re-run against the assembled code on main after PR #315
  merged (F11/F20/F36) with F16/F17 from #314: **all_ok = true** —
  killed-driver replay identical (4 seams), wedged-runner breaker cycle
  closed→open→half-open→closed, full-disk backup refused when full and
  restore clean. Report:
  `/data/administrator/scratch/core40-w6-evidence/f18-drill-report-final2.json`.
- ruff check + format clean; strict mypy clean on the new files.
- Review round 1 findings fixed: F-1 (killed-driver early return now carries the full result keys and claims are only 'landed' when their drill passed), F-2 (state moves go through run_record.transition with a verdict_gate verdict), F-3 (per-drill exception isolation in run_drills).
