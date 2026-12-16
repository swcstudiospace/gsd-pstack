# Phase 39 — Event envelope + Omp run-tree UI: CONTEXT

## Goal
A versioned, failure-isolated event envelope for the fan-out dispatch chain
and read-only run-tree views (TUI + HTML) over it, so an operator can see
which subagent (unit) was bound to which subcommand and workbook, and what
state each is in.

## Decisions
- Transport (owner HITL, 2026-12-16): local append-only JSONL log, one file per
  run at `.gsd/_events/<run_id>.jsonl`. No server, socket, or new dependency.
- Envelope is versioned (`schema_version: 1`) and additive-only: readers ignore
  unknown fields; a newer major version is flagged, never guessed at.
- Emission is best-effort. `emit` never raises and never changes a caller's
  result or exit code (graceful degradation, v9 decision).
- Ordering is by `seq` (per-run, assigned by the emitter under an exclusive
  file lock), not arrival order or wall clock. Last event by `seq` wins per
  unit; duplicates (same `event_id`) are dropped.
- Failure semantics are unchanged: collect-all across units, fail-fast inside
  a workbook chain (v9 decision). Events report them; they do not alter them.
- Omp UI = the existing Omp surfaces in this repo (terminal + a self-contained
  HTML file), not a web framework: none exists under `omp-plugin/` (NOT FOUND,
  v9 facts ledger). Components are pure renderers over the reducer model.

## Poteto principles applied
- Data shape first: the envelope and reducer model are fixed in PLAN.md before
  any code; both lanes build against that contract.
- Smallest change: no new dependency, no registry entry (read-only viewer, like
  `dispatch_trace.py`), no change to run states or verdicts. `fanout_dispatch`
  gains one failure-isolated `_emit` helper and call sites only.
- Deletion before addition: stale/heartbeat tracking and websocket/SSE were
  dropped; the reducer is pure and clockless.
- Prove against the real artifact: an end-to-end drill runs a real
  `fanout_dispatch dispatch` + `join` and reads the produced log.

## Assumptions (unverified; defaults)
- Linear is authoritative over Notion for tracker status.
- A single writer process per run at a time is typical, but dispatch and join
  are separate processes, so seq assignment is flock-protected.
- Log growth: one line per event, bounded by units x 4; no rotation needed.

## Out of scope
- Live push transport; Omp web framework; changes to `runner.py` states.
