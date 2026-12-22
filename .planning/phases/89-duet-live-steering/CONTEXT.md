# Phase 89 context: live steering for Duet tasks (v21)

The owner wants Muse and Duet tasks to steer each other across the Substrate
memory fabric. Substrate already has per-session live steering; Duet had no client.

## Decisions

- One live session per Duet task, kept by `duet_steer.py`. Substrate's own CLI does
  the protocol and writes the binding record, so no proof handling is re-implemented.
- Read at phase boundaries. A Duet task has no background process, so it cannot
  long-poll.
- Its own surface, `duet`, so steering authority and history are not shared with
  Claude Code. The bridge never falls back to another surface's token.
- Not live yet: the surface, its token and the server flags are Phase 90.

## Evidence

- `omp-plugin/scripts/duet_steer.py`, `tests/test_duet_steer.py` (stand-in CLI),
  the `Live steering` section of the `gsd-poteto` skill. No live leg is claimed.
