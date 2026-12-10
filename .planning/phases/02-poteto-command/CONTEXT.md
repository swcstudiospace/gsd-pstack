# Phase 2: Poteto command — CONTEXT

Goal: Implement the poteto-mode command that picks a playbook per phase
type and dispatches wave units to background workers.
Source: `.planning/ROADMAP.md`, Phase 2.

## Constraints

- Poteto playbook selection: the command picks a playbook per phase type
  (ROADMAP.md, Phase 2 goal).
- Wave dispatch: wave units dispatch as background tasks, with GSD
  ownership of state (ROADMAP.md, Phase 2 success criterion 2).
- One `/gsd-poteto` command; no new user syntax, no new subagents
  (STATE.md Decisions 6 and 15).
- This repo only; `gsd-core/` and `plugins/` are read-only submodules
  (STATE.md Decision 15).
- Evidence: STATE.md PR table, Phases 2–4 row (`ccdb9a1`, PR #1).

## Acceptance

ROADMAP Phase 2 success criteria:

1. Poteto command selects the correct playbook for each phase type.
2. Wave units dispatch as background tasks with GSD ownership of state.
3. Unattended multi-phase run completes without manual orchestration.
