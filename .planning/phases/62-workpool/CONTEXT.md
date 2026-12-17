# Phases 62-64 context: workpool, memory fabric, session steering (v15)

## Request (verbatim intent)
Core cross-compatibility between Swarm, Core and Substrate; intelligent session
steering when stacking Core subcommands; Swarm subagents deploying pstack
workbooks; Substrate and Core communicating through the memory fabric; a
workpool of ~10 subagents on different subcommands with the same or different
workbooks, selected intelligently and autonomously; round out the Tornado core
files; other Core upgrades.

## Decisions (named by the data shape first)
1. **Pool plan** = ordered units -> waves -> workers. One subcommand per wave
   (the runner's one-live-run-per-tool rule), worker affinity by workbook, Swarm
   roster hint from `swarm-roles.json`. Reuses `fanout_dispatch.resolve_binding`;
   no new selection engine (q3: rule-based, replayable; a ranker stays a
   future HITL seam).
2. **Memory fabric** = scoped append-only JSONL + outbox/ack cursor, flock
   sequenced. Events are the source of truth for handoff/result entries
   (`sync-events`), so `fanout_dispatch.py` is unchanged (deletion before
   addition). Substrate transport stays host-routed; nothing is faked as live.
3. **Session steering** = pure `steer()` over plan + results + breaker +
   overrides; decisions are mirrored into the fabric (`kind: decision`, record
   in `data`). A retry is a fresh worker redoing the SAME unit followed by a
   re-join, because a refused join leaves the run record untouched.
4. q1 (Linear SoT, Notion view) and q2 (capability phases) settled from repo
   precedent and the request itself; q4: small reliability extras tied to the
   named goals are built and listed in the PR; speculative ones are not.

## Verification posture
Each phase: unit + integration tests, mutation checks (restored byte-identical),
`code_quality.py`, `catalog_lint.py`, registry validation, self-tests in CI.
The ten-subagent e2e (`tests/test_workpool_e2e.py`) drives planner -> real
dispatch/join -> fabric -> steering -> memory_bridge with a partial failure, a
same-subcommand conflict and a retry.
