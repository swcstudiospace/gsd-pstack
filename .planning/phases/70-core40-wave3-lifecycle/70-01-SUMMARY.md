---
phase: "70"
plan: "01"
status: executed in-sandbox (Realm muse-ssh binding PASS, receipt core40-wave3-binding-receipt.json); merge = this PR (Refs SPE-51472, SPE-51473; programme P-SPE-33 Core 40, Wave 3)
---

# Phase 70: Core 40 Wave 3 — Run Lifecycle Integrity (part 1: F22 + F31) — SUMMARY

## Landed enhancements

- F22 FSM-verified lifecycle transitions (`omp-plugin/scripts/lifecycle_fsm.py`,
  SPE-51472): the runner's TRANSITIONS table as a canonical, versioned,
  digest-pinned contract (table v1, sha256 b0b8fa012452e237...). Drift check
  against runner.TRANSITIONS; exercise walks fixture runs through paths
  covering all 15 declared edges and proves 8 illegal transitions refused
  with records byte-identical. Every driven transition carries the pin
  "[lifecycle-table v1 <digest12>]" in the record's transition note.
- F31 Bus-native lifecycle events (`omp-plugin/scripts/lifecycle_events.py`,
  SPE-51473): transitions driven through drive_transition append one
  provenance-bearing event per move to the lifecycle bus
  (.gsd/_lifecycle/events.jsonl) -- hash-chained (digest + prev_digest,
  GENESIS-anchored), carrying the F22 table pin; verify_chain recomputes
  the chain end to end and a tampered bus fails. Checkpoint events
  (run.checkpoint) ride the same bus as the F4 seam.

## Evidence

- In-sandbox: both module self-tests OK; 11 new unittests OK
  (tests/test_lifecycle_fsm.py 7, tests/test_lifecycle_events.py 4);
  run_record single-writer scan OK.
- Live exercises filed at ~/workspace/programmes/core-40/wave3/:
  f22-transition-test-log.json (15/15 edges, 8 refusals, ok=true),
  f31-lifecycle-events.json (4 events captured, chain ok).
- Full record: ~/workspace/programmes/core-40/wave3-report.md.
