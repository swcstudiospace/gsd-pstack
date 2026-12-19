# Phase 86 context: cross-cutting matrix tests (v20)

Closes the v17-planner Wave 7/8 test expectations for the v20 flow: empty
registry regression, the add-a-skill worked example (AC2), and a canary sweep
over every artifact the flow writes.

## Decisions

- `tests/test_v20_matrix.py`: empty manifest (`entries: []`) keeps the flow
  behaviour; a manifest entry alone invokes the new skill (no control-flow
  edit); `GSD_CANARY` absent from every `.gsd/` file and from sync payloads
  after blocked and happy runs; step order pinned.
- Crash/resume + double-run idempotency + degradation matrix live in
  `tests/test_poteto_flow.py` (CrashResumeTests, DegradationTests, FlowTests).
