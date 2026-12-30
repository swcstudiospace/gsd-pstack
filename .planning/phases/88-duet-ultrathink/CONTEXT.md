# Phase 88 context: Ultrathink on a Duet /gsd-poteto (v21)

Hook hosts already plan `/gsd-poteto` with Ultrathink: `planningTarget` in
claude-ultrathink plans the instruction of any `gsd-*` command. Claude Duet has no
prompt hooks, so its runs were never planned.

## Decisions

- One bridge, the same hook: `duet_ultrathink.py` sends `uplift.ts` the payload a
  hook host would send. No second planner and no change to Ultrathink.
- On by default: the owner asked for Ultrathink to trigger on `/gsd-poteto`.
- Fail open and say so: a failed or degraded plan does not block the run, matching
  the hook's own behaviour, and is never presented as a plan.
- Bounded: the planner and its children are stopped after `ULTRATHINK_MAX_TIME`.
- Tracker rows off: issues sync through the flow's tracker step.

## Superseded in part (2026-12-30)

Where the checkout has `bin/ultrathink-duet`, the bridge plans through that runner
and uses the hook only as a fallback. The time limit then ends the wait, not the
planner. See `docs/core/DUET.md`.

## Evidence

- `omp-plugin/scripts/duet_ultrathink.py`, `tests/test_duet_ultrathink.py`,
  `docs/core/DUET.md`, the `Ultrathink first` section of the `gsd-poteto` skill.
- Live on the dedicated server (2026-12-23): a real plan came back in about four
  minutes with seven graph nodes, four waves and three open questions, after the
  Muse launcher's stale `/root` path was fixed on that host.
