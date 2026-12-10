# Phase 4: Trackers Linear + Notion + HITL — CONTEXT

Goal: Wire Linear and Notion trackers plus human-in-the-loop gates into the
poteto workflow.

Source: `.planning/ROADMAP.md` Phase 4.

## Constraints

- Evidence pointers only (commit SHAs, PR numbers, STATE sections); no
  invented facts.
- Linear-wins (q3): live Linear/Notion writes are the tracking source of
  truth (STATE.md Decisions log, item 8).
- This repo only; `gsd-core/` and `plugins/` are read-only submodules.

## Acceptance (ROADMAP Phase 4)

1. New Linear project is created and linked to milestone execution.
2. Notion pages reflect phase status through the run.
3. HITL checkpoints pause execution and resume on approval.
