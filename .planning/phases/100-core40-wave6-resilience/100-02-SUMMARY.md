---
phase: "100"
plan: "02"
status: executed in scratch clone /data/administrator/scratch/core40-w6 on Texas (Realm OFF by owner ruling 2026-12-31; canonical tree read-only); merge = this PR (programme P-SPE-33 Core 40, Wave 6)
---

# Phase 100: Core 40 Wave 6 — Resilience & Scale (part 2: F11 + F20 + F36) — SUMMARY

## Landed enhancements

- F11 Workbook versioning + canary rollout
  (`omp-plugin/scripts/workbook_versions.py`): immutable content-hashed
  versions per workbook, stable/canary channels, deterministic
  hash-bucket canary resolution, promotion log as the canary run record.
  Exercise: register v1/v2, canary v2 at fraction 0.5 (200 routing keys
  split across both channels), promote to stable, roll back to v1.
- F20 Disaster recovery (`omp-plugin/scripts/disaster_recovery.py`):
  backup of a runner-state tree with a sha256 manifest written last
  (free-space pre-check refuses before copying; a failed backup leaves
  nothing behind), verify against the manifest, timed restore into a
  fresh location only, restore diffed against the manifest — clean.
- F36 Deterministic replay (`omp-plugin/scripts/run_replay.py`): a
  completed run is reduced to chained seam digests (creation, each
  transition, terminal incl. verdicts); `seal` files the digests in a
  replay manifest beside the store (run_record stays the single writer
  of records), `replay` recomputes every seam from the record on disk.
  Tampered verdict diverges at the terminal seam; a forged transition
  note diverges at its own seam. Record signing itself is F9 (Wave 5);
  a `signature` field, when present, is folded into the terminal seam.

## Evidence

- Self-tests: workbook_versions 13/13, disaster_recovery 10/10,
  run_replay 8/8 checks OK.
- Unit tests: tests/test_workbook_versions.py (3),
  tests/test_disaster_recovery.py (3), tests/test_run_replay.py (3) OK;
  run_record single-writer scan OK; ruff + strict mypy clean.
- Live exercises filed in the wave record
  (~/workspace/programmes/core-40/wave6-resumption-record.md).
