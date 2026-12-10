# Phase 5: Gates + landing — CONTEXT

Goal: Enforce quality gates and land the milestone (merge, close-out,
audit trail).

Source: `.planning/ROADMAP.md` Phase 5.

## Constraints

- Evidence pointers only (commit SHAs, PR numbers, STATE sections); no
  invented facts.
- Required checks on `main`: `foundation` + `Ultrathink Muse Review`
  (STATE.md Branch protection section).
- This repo only; `gsd-core/` and `plugins/` are read-only submodules.

## Acceptance (ROADMAP Phase 5)

1. Required gates run green before landing.
2. Direct initial push strategy lands the milestone branch cleanly.
3. Milestone close-out records evidence for all five phases.
